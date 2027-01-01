"""Fetch one day's news from Google News RSS, decode publisher links and extract article text."""
from __future__ import annotations

import hashlib
import html
import json
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import requests
import trafilatura

from .config import ARTICLES_PER_BEAT, BEATS, NEWS_DIR, NEWS_QUERIES

IST = ZoneInfo("Asia/Kolkata")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
RSS_URL = "https://news.google.com/rss/search"

# Headlines that are almost never useful for a news crossword.
JUNK_TITLE = re.compile(
    r"horoscope|zodiac|numerolog|wordle|connections:|crossword|quiz|"
    r"stock (?:pick|recommendation|to buy)|target price|buy or sell|"
    r"market (?:wrap|outlook)|sensex|nifty (?:prediction|outlook)|"
    r"gold (?:price|rate)|silver (?:price|rate)|petrol|diesel price|"
    r"weather|rainfall|temperature|"
    r"top \d+ (?:deals|gifts|offers)|best (?:deals|offers|discount)|"
    r"amazon|flipkart|myntra|sale (?:live|today)|"
    r"photos?:|in pictures|pictures?:|watch:|video:|"
    r"live (?:updates|blog|score)|as it happened|newsletter|"
    r"results? (?:today|out)|winning numbers|lottery|"
    r"weight loss|hair fall|skin care|relationship tips|"
    r"april fools|sponsored|press release|pib\.gov",
    re.I,
)

# Pages that return a block/consent screen instead of the article.
ERROR_TEXT = re.compile(
    r"access denied|enable javascript and cookies|just a moment\.\.\.|"
    r"403 forbidden|page not found|subscribe to continue|"
    r"create a free account to continue|verify you are human|"
    r"you don't have permission to access",
    re.I,
)

DECODE_PER_BEAT = 26
MIN_ARTICLE_CHARS = 600
MAX_ARTICLE_CHARS = 9000


class NewsError(RuntimeError):
    pass


def _clean_title(title: str, source: str = "") -> str:
    t = html.unescape(title or "").strip()
    if source:
        suffix = f" - {source}"
        if t.endswith(suffix):
            t = t[: -len(suffix)].strip()
    # Google News sometimes appends " - Publisher" with a different suffix; strip last " - X" only if it repeats source.
    return re.sub(r"\s+", " ", t)


def _is_junk(title: str) -> bool:
    return bool(JUNK_TITLE.search(title or ""))


def _parse_rss(xml_text: str, target: date) -> list[dict]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise NewsError(f"Google News returned invalid RSS: {exc}") from exc
    out: list[dict] = []
    for item in root.iter("item"):
        title_raw = item.findtext("title") or ""
        link = item.findtext("link") or ""
        pub = item.findtext("pubDate") or ""
        src_el = item.find("source")
        source = src_el.text if src_el is not None and src_el.text else ""
        try:
            dt = parsedate_to_datetime(pub)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            dt_ist = dt.astimezone(IST)
        except Exception:  # noqa: BLE001
            continue
        if dt_ist.date() != target:
            continue
        title = _clean_title(title_raw, source)
        if not title or _is_junk(title):
            continue
        out.append(
            {
                "title": title,
                "title_raw": title_raw,
                "rss_link": link,
                "source": source,
                "published_at": dt_ist.astimezone(timezone.utc).isoformat(),
                "published_date": dt_ist.date().isoformat(),
            }
        )
    return out


def _select_for_decode(items: list[dict], limit: int) -> list[dict]:
    """Pick a source-diverse shortlist from the RSS results, keeping relevance order."""
    chosen: list[dict] = []
    seen_titles: set[str] = set()
    per_source: dict[str, int] = {}
    for it in items:
        key = re.sub(r"[^a-z0-9]+", " ", it["title"].lower()).strip()[:80]
        if key in seen_titles:
            continue
        src = (it["source"] or "").lower()
        # Allow at most 2 from one outlet so the day isn't dominated by a single publisher.
        if src and per_source.get(src, 0) >= 2:
            continue
        seen_titles.add(key)
        per_source[src] = per_source.get(src, 0) + 1
        chosen.append(it)
        if len(chosen) >= limit:
            break
    return chosen


def _decode_link(rss_link: str) -> str | None:
    try:
        from googlenewsdecoder import gnewsdecoder

        res = gnewsdecoder(rss_link, interval=0)
        if isinstance(res, dict) and res.get("success") and res.get("decoded_url"):
            return res["decoded_url"]
    except Exception:  # noqa: BLE001
        return None
    return None


def _fetch_article(url: str, target: date) -> dict | None:
    try:
        resp = requests.get(
            url,
            timeout=18,
            headers={"User-Agent": USER_AGENT, "Accept-Language": "en-IN,en;q=0.9"},
            allow_redirects=True,
        )
    except requests.RequestException:
        return None
    if resp.status_code != 200 or len(resp.text) < 2500:
        return None
    html_text = resp.text
    try:
        meta = trafilatura.extract_metadata(html_text)
        text = trafilatura.extract(
            html_text,
            include_comments=False,
            include_tables=False,
            include_images=False,
            favor_precision=True,
        )
    except Exception:  # noqa: BLE001
        return None
    text = re.sub(r"\n{3,}", "\n\n", (text or "").strip())
    if len(text) < MIN_ARTICLE_CHARS:
        return None
    if ERROR_TEXT.search(text[:1200]):
        return None
    # Guard against search/listing pages that aren't the article.
    if meta and meta.date:
        try:
            meta_day = date.fromisoformat(str(meta.date)[:10])
            if abs((meta_day - target).days) > 1:
                return None
        except ValueError:
            pass
    title = (getattr(meta, "title", None) or "").strip() if meta else ""
    final_url = resp.url or url
    return {
        "final_url": final_url,
        "text": text[:MAX_ARTICLE_CHARS],
        "meta_title": title,
    }


def _fetch_one_beat(beat: str, target: date, query: str) -> list[dict]:
    window = f"{query} after:{(target - timedelta(days=1)).isoformat()} before:{(target + timedelta(days=1)).isoformat()}"
    resp = None
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            resp = requests.get(
                RSS_URL,
                params={"q": window, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"},
                timeout=30,
                headers={"User-Agent": USER_AGENT},
            )
            if resp.status_code == 200:
                break
            last_exc = NewsError(f"HTTP {resp.status_code}")
            resp = None
        except requests.RequestException as exc:
            last_exc = exc
            resp = None
        if attempt < 2:
            time.sleep(5 * (attempt + 1))
    if resp is None:
        raise NewsError(f"RSS fetch failed for {target} {beat}: {last_exc}")
    items = _parse_rss(resp.text, target)
    shortlist = _select_for_decode(items, DECODE_PER_BEAT)

    # Decode Google News redirect links (network bound, parallel).
    decoded: dict[str, str | None] = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {pool.submit(_decode_link, it["rss_link"]): it["rss_link"] for it in shortlist}
        for fut in as_completed(futs):
            decoded[futs[fut]] = fut.result()

    # Fetch/extract articles in parallel.
    candidates: list[tuple[dict, str]] = []
    for it in shortlist:
        url = decoded.get(it["rss_link"])
        if url:
            candidates.append((it, url))

    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {pool.submit(_fetch_article, url, target): (it, url) for it, url in candidates}
        for fut in as_completed(futs):
            it, url = futs[fut]
            art = fut.result()
            if not art:
                continue
            title = art["meta_title"] if len(art["meta_title"]) >= 12 else it["title"]
            if _is_junk(title):
                continue
            results.append(
                {
                    "beat": beat,
                    "title": title,
                    "rss_title": it["title"],
                    "url": art["final_url"],
                    "source": it["source"],
                    "published_at": it["published_at"],
                    "published_date": target.isoformat(),
                    "text": art["text"],
                    "_order": shortlist.index(it),
                }
            )

    # Keep relevance order, limit count, ensure unique URLs.
    results.sort(key=lambda a: a["_order"])
    kept: list[dict] = []
    seen_urls: set[str] = set()
    for art in results:
        if art["url"] in seen_urls:
            continue
        seen_urls.add(art["url"])
        kept.append(art)
        if len(kept) >= ARTICLES_PER_BEAT:
            break
    for art in kept:
        art["id"] = hashlib.sha1(f"{art['url']}|{art['title']}".encode()).hexdigest()[:10]
        art.pop("_order", None)
    return kept


def fetch_news(date_str: str, *, force: bool = False, verbose: bool = False) -> dict:
    """Return (and cache) the day's corpus: up to ARTICLES_PER_BEAT articles per beat."""
    target = date.fromisoformat(date_str)
    NEWS_DIR.mkdir(parents=True, exist_ok=True)
    path = NEWS_DIR / f"{date_str}.json"
    if path.exists() and not force:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("articles"):
            return data

    articles: list[dict] = []
    seen_urls: set[str] = set()
    for beat in BEATS:
        if verbose:
            print(f"  news: fetching {date_str} / {beat} ...", flush=True)
        beat_articles = _fetch_one_beat(beat, target, NEWS_QUERIES[beat])
        new_count = 0
        for art in beat_articles:
            if art["url"] in seen_urls:
                continue
            seen_urls.add(art["url"])
            articles.append(art)
            new_count += 1
        if verbose:
            print(f"  news: kept {new_count} {beat} articles", flush=True)

    if not articles:
        raise NewsError(f"no usable articles found for {date_str}")
    data = {
        "date": date_str,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "timezone": "Asia/Kolkata",
        "articles": articles,
    }
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)
    return data


def load_news(date_str: str) -> dict:
    """Load cached news; fetch if missing."""
    path = NEWS_DIR / f"{date_str}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return fetch_news(date_str)
