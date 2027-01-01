"""Validation helpers.

The authoritative format check is the starter `check_puzzle.py`; we import it directly
rather than copying its rules, and wrap it plus a few pre-play checks the creator needs.
"""
from __future__ import annotations

import importlib.util
import re
from datetime import date
from pathlib import Path

from .config import BEATS, GRID_SIZE, PERSONAS, ROOT, TOTAL_WORDS

TOPICS = set(BEATS) | {"other"}


def _load_starter():
    path = ROOT / "check_puzzle.py"
    spec = importlib.util.spec_from_file_location("starter_check_puzzle", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


_STARTER = _load_starter()


def starter_check(puzzle: dict) -> list[str]:
    """Run the exact checker supplied with the assignment."""
    return list(_STARTER.check(puzzle))


def clip_letters(text: str) -> str:
    return re.sub(r"[^a-z]", "", (text or "").lower())


def clue_contains_answer(clue: str, answer: str) -> bool:
    return answer.lower() in clip_letters(clue)


def validate_answer(answer: str) -> list[str]:
    errs: list[str] = []
    if not isinstance(answer, str) or not re.fullmatch(r"[A-Z]{3,9}", answer or ""):
        errs.append("answer must be 3-9 capital letters A-Z")
    return errs


def validate_candidate(cand: dict, article: dict) -> list[str]:
    """Pre-play checks for an extracted candidate answer/clue pair."""
    errs: list[str] = []
    ans = cand.get("answer", "")
    errs += validate_answer(ans)
    if cand.get("topic") not in TOPICS:
        errs.append("unknown topic")
    if article.get("beat") != cand.get("topic"):
        errs.append("topic does not match source beat")
    haystack = (article.get("title", "") + "\n" + article.get("text", "")).lower()
    if ans and ans.lower() not in haystack:
        errs.append("answer not in article")
    hc = (cand.get("headline_clue") or "").strip()
    bc = (cand.get("body_clue") or "").strip()
    if len(hc.split()) < 3:
        errs.append("headline clue too short")
    if len(bc.split()) < 3:
        errs.append("body clue too short")
    if clue_contains_answer(hc, ans):
        errs.append("headline clue contains answer")
    if clue_contains_answer(bc, ans):
        errs.append("body clue contains answer")
    if len(hc) > 140:
        errs.append("headline clue too long")
    if len(bc) > 160:
        errs.append("body clue too long")
    return errs


def validate_core(puzzle: dict) -> list[str]:
    """All structural/word checks from the starter, before plays are attached.

    Mirrors the starter's logic so the creator can reject a bad draft early; the final
    files are still verified with the real starter checker.
    """
    errs: list[str] = []
    g = puzzle.get("grid")
    if not isinstance(g, list) or len(g) != GRID_SIZE or any(
        not isinstance(row, str) or len(row) != GRID_SIZE or not re.fullmatch(r"[A-Z#]+", row) for row in g
    ):
        return ["grid must be 9 strings of 9 characters, A-Z or #"]

    def at(r: int, c: int) -> str:
        return g[r][c] if 0 <= r < GRID_SIZE and 0 <= c < GRID_SIZE else "#"

    runs: dict[str, tuple] = {}
    n = 0
    for r in range(GRID_SIZE):
        for c in range(GRID_SIZE):
            if at(r, c) == "#":
                continue
            starts = []
            for d, dr, dc in (("across", 0, 1), ("down", 1, 0)):
                if at(r - dr, c - dc) == "#" and at(r + dr, c + dc) != "#":
                    w, y, x = "", r, c
                    while at(y, x) != "#":
                        w += at(y, x)
                        y += dr
                        x += dc
                    starts.append((d, w))
            if starts:
                n += 1
                for d, w in starts:
                    runs[f"{n}{d[0].upper()}"] = (d, r + 1, c + 1, w)

    words_list = puzzle.get("words") or []
    words = {w.get("id"): w for w in words_list}
    if len(words_list) != TOTAL_WORDS or len(words) != TOTAL_WORDS:
        errs.append(f"need exactly {TOTAL_WORDS} words with unique ids")
    if len({w.get("answer") for w in words_list}) != len(words_list):
        errs.append("duplicate answer")
    listed = {k: (w.get("direction"), w.get("row"), w.get("col"), w.get("answer")) for k, w in words.items()}
    for k in runs.keys() | listed.keys():
        if runs.get(k) != listed.get(k):
            errs.append(f"{k}: grid has {runs.get(k)}, words has {listed.get(k)}")
    cells = {(r, c) for r in range(GRID_SIZE) for c in range(GRID_SIZE) if g[r][c] != "#"}
    seen: set[tuple[int, int]] = set()
    todo = list(cells)[:1]
    while todo:
        r, c = todo.pop()
        if (r, c) in seen or (r, c) not in cells:
            continue
        seen.add((r, c))
        todo += [(r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)]
    if seen != cells:
        errs.append("words are not all connected")
    try:
        date.fromisoformat(puzzle.get("news_date", ""))
    except Exception:  # noqa: BLE001
        errs.append("bad news_date")
    if not puzzle.get("puzzle_id"):
        errs.append("puzzle_id is empty")
    n_date = puzzle.get("news_date")
    for k, w in words.items():
        ans = w.get("answer", "")
        if not isinstance(ans, str) or len(ans) < 3:
            errs.append(f"{k}: answer shorter than 3 letters")
        if w.get("topic") not in TOPICS:
            errs.append(f"{k}: unknown topic")
        if clue_contains_answer(w.get("clue", ""), ans):
            errs.append(f"{k}: clue contains the answer")
        s = w.get("source") or {}
        if not str(s.get("url", "")).startswith("http"):
            errs.append(f"{k}: bad source url")
        if s.get("published_date") != n_date:
            errs.append(f"{k}: source is not from news_date")
        if not s.get("title"):
            errs.append(f"{k}: missing source title")
    return errs


def dummy_plays(puzzle: dict) -> list[dict]:
    """A valid all-correct play set, useful for testing pre-play puzzle checks."""
    plays = []
    for persona, meta in PERSONAS.items():
        attempts = [{"word": w["id"], "guess": w["answer"]} for w in puzzle["words"]]
        plays.append(
            {
                "persona": persona,
                "attempts": attempts,
                "gave_up": False,
                "words_solved": len(attempts),
            }
        )
    return plays


def assert_valid_puzzle(puzzle: dict) -> None:
    errs = starter_check(puzzle)
    if errs:
        raise ValueError("starter checker rejected puzzle:\n- " + "\n- ".join(errs))


def check_file(path: str | Path) -> list[str]:
    import json

    p = Path(path)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return [f"bad JSON: {exc}"]
    return starter_check(data)
