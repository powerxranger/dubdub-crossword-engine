"""The creator agent: news -> candidates -> exact layout -> polished clues -> puzzle."""
from __future__ import annotations

import hashlib
import math
import re
import time
from typing import Any

from .candidates import extract_beat_candidates, extract_candidates
from .config import BEATS, TOPIC_LABELS, TOTAL_WORDS
from .layout import LayoutError, build_puzzle, solve_layout
from .validation import assert_valid_puzzle, clue_contains_answer, dummy_plays, validate_core

POLISH_SYSTEM = """You are the head crossword editor at a news publication.
You polish clue drafts so they are crisp, fair, specific and enjoyable. You return strict JSON only."""

POLISH_PROMPT = """Date: {date}
Here are the 8 answers chosen for today's 9x9 news crossword. For each answer you get:
- its beat, whether the clue must be HEADLINE-based or BODY-based, and the draft clue
- the source headline, plus a body excerpt only for BODY-based clues

Editor's guidance for this beat (new rules from earlier rounds are included):
{guidance}

THE CLUES
{items}

Rewrite each clue once. Your job is to tighten wording and fix grammar, NOT to replace the fact or change what the clue points to. If a draft is already clear, accurate and fair, keep it verbatim.
Rules:
- HEADLINE basis: a reader who has only seen the headline must be able to answer it. Use facts stated in the headline.
- BODY basis: the clue must depend on a concrete fact from the article body that is NOT in the headline. It should still be fair to someone who read the article.
- The answer must be the thing the clue describes, and the clue must ask for it in a way that makes the answer the natural fill. A clue for a word meaning "gore" must describe gore, not the director of the film. If the answer is a common noun such as SINGER, do not write a clue that points to one famous vocalist's name.
- Keep the draft's wording and key content words as far as possible; only edit what needs improving.
- 5 to 16 words. Newspaper crossword style: present tense, specific, a little playful, never vague.
- NEVER include the answer, its plural, or the answer hidden inside another word (e.g. ART inside START; ALBUM inside ALBUMS).
- Do not use "this article", "the article", the source's name, or the date as a crutch.
- Do not write cryptic definitions or clues that hinge on a pun that does not land. One clear reading.
- The clue must be truthful to the supporting quote above. Never introduce a fact that is not in the article.

Return JSON exactly:
{{"clues": [{{"answer": "<ANSWER>", "clue": "<final clue>"}}]}}"""


def _beat_guidance(playbook: dict, beat: str) -> str:
    lines = [f"- {beat}: familiarity target {playbook['familiarity_target'].get(beat, 3)}/5; body clue share {playbook['body_share'].get(beat, 0.25):.2f}."]
    for rule in playbook.get("clue_guidance", []):
        lines.append(f"- {rule}")
    return "\n".join(lines)


def build_priorities(candidates: list[dict], playbook: dict) -> dict[str, float]:
    """Preference score per answer: clue quality, familiarity closeness, and crossability."""
    common = set("AEIORSTNL")
    prio: dict[str, float] = {}
    for c in candidates:
        beat = c["topic"]
        target = float(playbook["familiarity_target"].get(beat, 3))
        q = float(c.get("quality", 3))
        fam_gap = abs(float(c.get("familiarity", 3)) - target)
        ans = c["answer"]
        letter_bonus = sum(1 for ch in ans if ch in common) / max(1, len(ans))  # 0..1
        length_bonus = 1.0 if 4 <= len(ans) <= 7 else 0.0
        prio[ans] = 2.0 * q + 1.2 * letter_bonus + 0.5 * length_bonus - 1.3 * fam_gap
    return prio


def body_targets(playbook: dict) -> dict[str, int]:
    """How many selected words in each beat must be body-only (answer absent from headline).

    Rounded half up (0.25/0.5/0.75 of 3 -> 1/2/2), so the 0.75 step does not jump straight
    to an all-body grid for a three-word beat; 1.0 remains available as the hardest step.
    """
    targets: dict[str, int] = {}
    for beat in BEATS:
        quota = int(playbook["topic_quota"].get(beat, 0))
        share = float(playbook["body_share"].get(beat, 0.0))
        count = min(quota, max(0, math.floor(share * quota + 0.5)))
        targets[beat] = count
    return targets


def assign_depths(placements: list[dict], playbook: dict) -> dict[str, str]:
    """Depth follows the candidate's class: body-only answers get body clues, headline words get headline clues."""
    depths: dict[str, str] = {}
    for p in placements:
        cand = p.get("candidate", {})
        if "in_headline" in cand:
            depths[p["answer"]] = "headline" if cand["in_headline"] else "body"
    if len(depths) == len(placements):
        return depths
    # Fallback for layouts built without class metadata (kept for tests/back-compat).
    version = playbook.get("version", 0)
    for beat in BEATS:
        words = sorted(
            [p for p in placements if p["topic"] == beat and p["answer"] not in depths],
            key=lambda p: hashlib.sha1(f"{p['answer']}|{version}".encode()).hexdigest(),
        )
        share = float(playbook["body_share"].get(beat, 0.0))
        count = 0 if share <= 0 else min(len(words), math.ceil(share * len(words) - 1e-9))
        for i, p in enumerate(words):
            depths[p["answer"]] = "body" if i < count else "headline"
    return depths


def _clue_items(placements: list[dict], depths: dict[str, str]) -> tuple[str, dict[str, str]]:
    drafts: dict[str, str] = {}
    blocks: list[str] = []
    for i, p in enumerate(placements, 1):
        cand = p["candidate"]
        ans = p["answer"]
        depth = depths[ans]
        draft = cand["body_clue"] if depth == "body" else cand["headline_clue"]
        drafts[ans] = draft
        src = cand["source"]
        lines = [
            f"[{i}] ANSWER: {ans} | beat: {TOPIC_LABELS.get(p['topic'], p['topic'])} | basis: {depth.upper()}",
            f"    Headline: {src['title']}",
        ]
        if depth == "body":
            art = cand.get("article_excerpt") or ""
            if art:
                lines.append(f"    Body excerpt: {art[:1000]}")
        support = cand.get("evidence_body") if depth == "body" else cand.get("evidence_headline")
        if support:
            lines.append(f"    Supporting quote: {support[:300]}")
        lines.append(f"    Draft clue: {draft}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks), drafts


_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "over", "after", "before", "who",
    "whose", "which", "what", "when", "where", "why", "how", "his", "her", "its", "their", "has",
    "have", "had", "was", "were", "are", "is", "been", "being", "not", "but", "out", "off", "one",
    "two", "new", "used", "using", "about", "against", "during", "while", "under", "than", "then",
    "they", "them", "she", "him", "you", "your", "our", "will", "would", "can", "could", "may",
    "might", "did", "does", "done", "made", "make", "makes", "more", "most", "some", "any", "all",
}


def _content_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in _STOPWORDS}


def _polish_preserves_draft(draft: str, polished: str) -> bool:
    """Reject rewrites that drop the draft's core meaning (guards against hallucinated clues)."""
    d = _content_words(draft)
    if not d:
        return False
    p = _content_words(polished)
    return len(d & p) / len(d) >= 0.7


def polish_clues(placements: list[dict], depths: dict[str, str], playbook: dict, date_str: str, llm) -> dict[str, str]:
    items, drafts = _clue_items(placements, depths)
    # Guidance for every beat involved (playbook guidance is global, so include once per beat present).
    beats_present = []
    for p in placements:
        if p["topic"] not in beats_present:
            beats_present.append(p["topic"])
    guidance = "\n".join(_beat_guidance(playbook, b) for b in beats_present)
    prompt = POLISH_PROMPT.format(date=date_str, guidance=guidance, items=items)
    try:
        raw = llm.generate_json(
            prompt,
            system=POLISH_SYSTEM,
            temperature=0.0,
            max_output_tokens=2500,
            label=f"polish:{date_str}",
        )
    except Exception:  # noqa: BLE001
        return drafts
    clues: dict[str, str] = {}
    if isinstance(raw, dict):
        entries = raw.get("clues") or raw.get("items") or []
    elif isinstance(raw, list):
        entries = raw
    else:
        entries = []
    for item in entries:
        if not isinstance(item, dict):
            continue
        ans = str(item.get("answer", "")).strip().upper()
        text = " ".join(str(item.get("clue", "")).split()).strip().strip('"')
        if ans in drafts and text:
            clues[ans] = text
    # Validate each polished clue; fall back to the validated draft when anything is off.
    final: dict[str, str] = {}
    for ans, draft in drafts.items():
        text = clues.get(ans, draft)
        if (
            clue_contains_answer(text, ans)
            or not (3 <= len(text.split()) <= 20)
            or len(text) > 165
            or not _polish_preserves_draft(draft, text)
        ):
            text = draft
        final[ans] = text
    return final


def _dedupe_candidates(cands: list[dict]) -> list[dict]:
    out: dict[str, dict] = {}
    for c in cands:
        cur = out.get(c["answer"])
        if cur is None or (c.get("quality", 0), c.get("familiarity", 0)) > (cur.get("quality", 0), cur.get("familiarity", 0)):
            out[c["answer"]] = c
    return list(out.values())


def _expand_candidates(news_day: dict, playbook: dict, existing: list[dict], llm, verbose: bool = False) -> list[dict]:
    """Second-chance extraction when the first pool cannot form a layout."""
    extra_pb = dict(playbook)
    extra_pb["clue_guidance"] = list(playbook.get("clue_guidance", [])) + [
        "This is a second pass: favour short (3-6 letter), common, concrete words with easy crossing letters over long names. "
        "You need a mix of headline words and body-only words (absent from the headline)."
    ]
    extra: list[dict] = []
    for beat in BEATS:
        arts = [a for a in news_day["articles"] if a["beat"] == beat]
        # Use articles further down the list plus the top ones so the pool changes.
        rotated = arts[4:] + arts[:4] if len(arts) > 6 else arts
        by_id = {a["id"]: a for a in news_day["articles"]}
        items = extract_beat_candidates(beat, rotated[:8], news_day["date"], extra_pb, llm)
        snippet_by_id = {}
        for a in rotated[:8]:
            snippet_by_id[a["id"]] = a.get("text", "")[:900]
        for c in items:
            c["article_excerpt"] = snippet_by_id.get(c.get("article_id", ""), "")
            extra.append(c)
    combined = _dedupe_candidates(existing + extra)
    if verbose:
        print(f"  creator: expanded candidate pool to {len(combined)}", flush=True)
    return combined


def create_puzzle(
    news_day: dict,
    playbook: dict,
    puzzle_id: str,
    llm,
    *,
    verbose: bool = False,
    candidate_cache: list[dict] | None = None,
) -> tuple[dict, dict]:
    """Create one validated puzzle (without plays) and return (puzzle, internal_meta)."""
    t0 = time.time()
    if candidate_cache is None:
        candidates = extract_candidates(news_day, playbook, llm, verbose=verbose)
    else:
        candidates = list(candidate_cache)
    if not candidates:
        raise RuntimeError(f"no candidates for {news_day['date']}")

    # Attach short article excerpts for clue polishing / debugging.
    by_id = {a["id"]: a for a in news_day["articles"]}
    for c in candidates:
        if "article_excerpt" not in c:
            art = by_id.get(c.get("article_id", ""))
            if art:
                c["article_excerpt"] = art.get("text", "")[:900]

    quota = dict(playbook["topic_quota"])
    if sum(quota.values()) != TOTAL_WORDS:
        raise ValueError(f"topic_quota must sum to {TOTAL_WORDS}: {quota}")

    layout: dict | None = None
    last_err: Exception | None = None
    prio = build_priorities(candidates, playbook)
    targets = body_targets(playbook)
    # The layout must contain exactly the requested mix of headline words and body-only words.
    # Normalise candidate classes so the solver sees them even if a test omitted the flag.
    for c in candidates:
        c.setdefault("in_headline", False)
    # (seed, node_limit, time_limit, relaxed_classes). The first two attempts use the
    # first extraction pool; if both fail we expand the pool once and search harder, with
    # a relaxed final attempt that treats body-only counts as a minimum rather than exact.
    attempts = [
        (0, 36000, 20.0, False),
        (1, 36000, 20.0, False),
        (2, 80000, 30.0, False),
        (3, 80000, 30.0, False),
        (5, 120000, 45.0, True),
    ]
    pool_for_search = candidates
    expanded = False
    for seed, node_limit, time_limit, relaxed in attempts:
        try:
            layout = solve_layout(
                pool_for_search,
                quota,
                prio,
                body_targets=targets,
                relaxed_classes=relaxed,
                seed=seed,
                max_solutions=6,
                node_limit=node_limit,
                time_limit=time_limit,
            )
            break
        except LayoutError as exc:
            last_err = exc
            if verbose:
                print(f"  creator: layout attempt seed={seed} relaxed={relaxed} failed ({exc})", flush=True)
            if not expanded and seed >= 1:
                try:
                    pool_for_search = _expand_candidates(news_day, playbook, candidates, llm, verbose=verbose)
                except Exception as exp_exc:  # noqa: BLE001
                    if verbose:
                        print(f"  creator: candidate expansion failed ({type(exp_exc).__name__})", flush=True)
                    pool_for_search = candidates
                for c in pool_for_search:
                    c.setdefault("in_headline", False)
                expanded = True
                prio = build_priorities(pool_for_search, playbook)
    if layout is None:
        raise LayoutError(f"could not build a layout for {news_day['date']}: {last_err}")

    placements = layout["placements"]
    depths = assign_depths(placements, playbook)
    clues = polish_clues(placements, depths, playbook, news_day["date"], llm)
    puzzle = build_puzzle(layout, clues, puzzle_id=puzzle_id, news_date=news_day["date"])

    core_errs = validate_core(puzzle)
    if core_errs:
        raise ValueError("creator produced an invalid puzzle core:\n- " + "\n- ".join(core_errs))
    # Pre-flight against the real checker using placeholder valid plays.
    preflight = {**puzzle, "plays": dummy_plays(puzzle)}
    assert_valid_puzzle(preflight)

    meta: dict[str, Any] = {
        "puzzle_id": puzzle_id,
        "news_date": news_day["date"],
        "playbook_version": playbook.get("version", 0),
        "candidate_count": len(pool_for_search),
        "layout_nodes": layout["nodes"],
        "solutions_found": layout["solutions_found"],
        "layout_score": layout["score"],
        "depths": depths,
        "created_seconds": round(time.time() - t0, 1),
        "placed": [
            {
                "id": w["id"],
                "answer": w["answer"],
                "topic": w["topic"],
                "clue": w["clue"],
                "depth": depths.get(w["answer"], "headline"),
            }
            for w in puzzle["words"]
        ],
    }
    if verbose:
        print(
            f"  creator: {puzzle_id} built in {meta['created_seconds']}s "
            f"({meta['candidate_count']} candidates, {layout['solutions_found']} layouts, {layout['nodes']} nodes)",
            flush=True,
        )
    return puzzle, meta
