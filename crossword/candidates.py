"""Turn a day's articles into grounded crossword-answer candidates.

One LLM call per beat extracts single-word answers plus two clue variants:
  * headline_clue: answerable from the article headline alone
  * body_clue: requires a specific fact from the article body
Candidates are validated programmatically before they can reach the layout solver.
"""
from __future__ import annotations

import re

from .config import BEATS, TOPIC_LABELS
from .validation import validate_candidate

MAX_ARTICLES_PER_CALL = 10
ARTICLE_CHARS_FOR_PROMPT = 2600

EXTRACT_SYSTEM = """You are the research desk of a news crossword creator.
You read one day's news articles and nominate single-word crossword answers that are
tightly grounded in those articles. You return strict JSON only. Never invent facts."""

EXTRACT_TEMPLATE = """Day: {date}
Beat: {beat} ({label})
Editor's guidance for this beat:
{guidance}

Here are {n} news articles from today. Each is numbered.

{articles}

Nominate 14 to 18 crossword answers grounded in these articles.

Hard rules for answers:
- One word, 3 to 9 letters, capital letters A-Z only. No spaces, hyphens, digits or punctuation.
- The word must appear verbatim (as a whole word, not inside a longer word) in that article's headline or text.
- Concrete and specific: names, events, objects, places, roles, actions tied to the story.
  Good: WICKET, MERGER, TRAILER, BUDGET, SINGER, STADIUM, TARIFF, ALBUM.
  Bad: NEWS, TODAY, YEAR, WORLD, SAID, WILL, MORE, THING, TIME, PEOPLE, INDIA (unless the story is specifically about the name), generic filler.
- Avoid words that are only in a photo caption or a boilerplate disclaimer.
- Avoid answers that appear only as a fragment of a longer name, brand or compound (bad: HYNIX from "SK Hynix"; bad: a first name never used alone). A standalone surname is fine if the clue makes clear it is the surname.
- Prefer words that share common letters (A, E, I, O, R, S, T, N, L) so they can cross other answers.
- Vary initial letters and topics; no duplicate answers.
- Spread candidates across different articles; at most 2 per article.
- Mix two kinds of answers, roughly half and half:
  (a) HEADLINE words: the word itself appears in the article's headline.
  (b) BODY-ONLY words: the word is in the article body but does NOT appear anywhere in the headline.
  Body-only words are essential: they are the ones headline-only readers cannot simply match. Choose body-only words that are concrete, fair and clued by a clear fact in the body (not obscure jargon).

Clues (both variants are required for every candidate):
- headline_clue: must be answerable from the article's headline ALONE, without reading the body. 5 to 15 words. Specific and fair. Normally the headline names the answer.
- body_clue: must rely on a concrete fact that appears in the article body but NOT in the headline. 6 to 16 words. Specific and fair. For body-only words this is the clue a headline-only reader cannot crack; for headline words it is a second, deeper clue.
- Neither clue may contain the answer or any string containing it, even inside another word (e.g. ALBUM cannot appear in "albums"; ART cannot appear in "start"). Check spellings carefully.
- No cryptic wordplay, no "...", no "this article", no direct dictionary definitions like "a word meaning".
- Clues should sound like a real newspaper crossword: crisp, factual, a little playful but unambiguous.
- The clue's wording must make the answer the natural fill. If the answer is a common noun (e.g. SINGER, DIRECTOR, FILM), do NOT clue it by describing one specific person or title, because the reader will answer with that proper name instead. Make the clue clearly ask for the common noun itself.
- Do not mention the source's name in the clue.

Ratings:
- familiarity: integer 1-5. 5 = almost everyone knows it, 3 = an informed news reader knows it, 1 = niche name or jargon.
- quality: integer 1-5. How fair, specific and enjoyable the clue pair is.

Return JSON exactly in this shape:
{{
  "candidates": [
    {{
      "answer": "WICKET",
      "article": 2,
      "familiarity": 4,
      "quality": 4,
      "headline_clue": "...",
      "body_clue": "...",
      "evidence_headline": "short quote from the headline",
      "evidence_body": "short quote from the body"
    }}
  ]
}}"""


def _article_blocks(articles: list[dict]) -> str:
    blocks = []
    for i, a in enumerate(articles, 1):
        text = re.sub(r"\s+", " ", a.get("text", "")).strip()[:ARTICLE_CHARS_FOR_PROMPT]
        blocks.append(
            f"[{i}] {a['source']} | {a['title']}\n"
            f"URL: {a['url']}\n"
            f"Headline: {a['title']}\n"
            f"Body: {text}"
        )
    return "\n\n".join(blocks)


def _guidance_text(playbook: dict, beat: str) -> str:
    lines = []
    target = playbook.get("familiarity_target", {}).get(beat, 3)
    lines.append(f"- Aim for answers with familiarity near {target} (1 niche .. 5 household).")
    for rule in playbook.get("clue_guidance", []):
        lines.append(f"- {rule}")
    if len(lines) == 1:
        lines.append("- No extra rules yet; follow the hard rules above.")
    return "\n".join(lines)


def _word_in_text(answer: str, article: dict) -> bool:
    text = f"{article.get('title', '')} {article.get('text', '')}"
    return bool(re.search(rf"(?<![A-Za-z]){re.escape(answer)}(?![A-Za-z])", text, re.I))


def _normalize_response(raw) -> list[dict]:
    if isinstance(raw, dict):
        items = raw.get("candidates")
        if items is None:
            # Sometimes the model wraps it under another key.
            for v in raw.values():
                if isinstance(v, list):
                    items = v
                    break
        return [x for x in (items or []) if isinstance(x, dict)]
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict)]
    return []


def _clean_candidate(raw: dict, article: dict, beat: str) -> dict | None:
    ans = str(raw.get("answer", "")).strip().upper()
    try:
        familiarity = max(1, min(5, int(raw.get("familiarity", 3))))
    except Exception:  # noqa: BLE001
        familiarity = 3
    try:
        quality = max(1, min(5, int(raw.get("quality", 3))))
    except Exception:  # noqa: BLE001
        quality = 3
    cand = {
        "answer": ans,
        "topic": beat,
        "familiarity": familiarity,
        "quality": quality,
        "headline_clue": re.sub(r"\s+", " ", str(raw.get("headline_clue", "")).strip()).strip('"'),
        "body_clue": re.sub(r"\s+", " ", str(raw.get("body_clue", "")).strip()).strip('"'),
        "evidence_headline": str(raw.get("evidence_headline", "")).strip()[:300],
        "evidence_body": str(raw.get("evidence_body", "")).strip()[:300],
        "source": {
            "title": article["title"],
            "url": article["url"],
            "published_date": article["published_date"],
        },
        "article_id": article["id"],
    }
    if not _word_in_text(ans, article):
        return None
    if validate_candidate(cand, article):
        return None
    if cand["headline_clue"].lower() == cand["body_clue"].lower():
        return None
    cand["in_headline"] = bool(
        re.search(rf"(?<![A-Za-z]){re.escape(ans)}(?![A-Za-z])", str(article.get("title", "")), re.I)
    )
    return cand


def extract_beat_candidates(beat: str, articles: list[dict], date_str: str, playbook: dict, llm) -> list[dict]:
    articles = articles[:MAX_ARTICLES_PER_CALL]
    if not articles:
        return []
    prompt = EXTRACT_TEMPLATE.format(
        date=date_str,
        beat=beat,
        label=TOPIC_LABELS.get(beat, beat),
        guidance=_guidance_text(playbook, beat),
        n=len(articles),
        articles=_article_blocks(articles),
    )
    raw = llm.generate_json(
        prompt,
        system=EXTRACT_SYSTEM,
        max_output_tokens=8192,
        temperature=0.0,
        label=f"extract:{date_str}:{beat}",
    )
    out: list[dict] = []
    seen: set[str] = set()
    for item in _normalize_response(raw):
        try:
            idx = int(item.get("article", item.get("article_index", 0)))
        except Exception:  # noqa: BLE001
            continue
        if not 1 <= idx <= len(articles):
            continue
        cand = _clean_candidate(item, articles[idx - 1], beat)
        if cand and cand["answer"] not in seen:
            seen.add(cand["answer"])
            out.append(cand)
    return out


def extract_candidates(news_day: dict, playbook: dict, llm, *, verbose: bool = False) -> list[dict]:
    """Extract, validate and dedupe candidates for every beat of a day."""
    date_str = news_day["date"]
    all_candidates: list[dict] = []
    seen_answers: dict[str, dict] = {}
    for beat in BEATS:
        beat_articles = [a for a in news_day["articles"] if a["beat"] == beat]
        got = extract_beat_candidates(beat, beat_articles, date_str, playbook, llm)
        # Fallback if validation was harsh: one retry on the first six articles asking for more.
        if len(got) < 5 and len(beat_articles) > 3:
            retry_playbook = dict(playbook)
            retry_playbook["clue_guidance"] = list(playbook.get("clue_guidance", [])) + [
                "Return more candidates; keep answers short, concrete and everyday where the article supports it."
            ]
            more = extract_beat_candidates(beat, beat_articles[:6], date_str, retry_playbook, llm)
            have = {c["answer"] for c in got}
            got.extend(c for c in more if c["answer"] not in have)
        if verbose:
            print(f"  candidates: {beat}: {len(got)}", flush=True)
        for c in got:
            prev = seen_answers.get(c["answer"])
            if prev is None or c["quality"] > prev["quality"]:
                seen_answers[c["answer"]] = c
    all_candidates = list(seen_answers.values())
    all_candidates.sort(key=lambda c: (-c["quality"], -c["familiarity"], c["topic"], c["answer"]))
    return all_candidates
