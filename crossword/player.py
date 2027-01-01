"""The fixed player agent.

The player is intentionally frozen: same code, same model, same wording in every round
and in the final run. It gets no state from previous puzzles and never sees answers.
Each persona reads full articles only for its own beat and headlines for everything else.
"""
from __future__ import annotations

import re

from .config import GRID_SIZE, PERSONAS
from .llm import GeminiClient

PLAYER_SYSTEM = """You are a real person playing a 9x9 news crossword in a research experiment.
You stay strictly in character as the persona described below. You never invent facts about today's
news beyond the news package you are given. You answer with strict JSON only."""

PLAYER_PROMPT = """WHO YOU ARE
{persona_block}

HOW YOU KNOW TODAY'S NEWS
{news_block}

THE CROSSWORD
Grid (9x9; # = black square, . = empty square, letters = already revealed by words you solved):
{grid_block}

Words still open (id, direction, length, clue):
{clues_block}

YOUR ATTEMPTS SO FAR
{history_block}
Consecutive misses: {streak}. You give up immediately when you reach {limit} consecutive misses.

RULES FOR THIS TURN
- Choose ONE open word you have not attempted yet.
- Give your best single-word guess in CAPITAL LETTERS (A-Z only, matching the length shown), or "" if you cannot produce a plausible guess.
- A wrong guess and an empty guess both count as a miss. A correct guess reveals that word's letters in the grid and resets your miss streak to 0.
- You want to solve as many words as you can before giving up. Start with words you are most likely to know; do not waste guesses on words you have no idea about.
- Use the grid's revealed letters and the news package. General knowledge is allowed. Stay in character: you read the full articles for your own beat, but only headlines for the other stories.
- Never mention or guess more than one word. Never attempt a word you already tried.

Return JSON exactly:
{{"word": "<word id, e.g. 3A>", "guess": "<SINGLEWORD or empty string>", "confidence": 0-100, "reason": "one short sentence"}}"""

PERSONA_BLOCKS = {
    "sports_fan": (
        "You are a SPORTS FAN. You follow cricket, football and other sports closely and you have "
        "read the FULL articles for every sports story in today's package. For entertainment and "
        "current affairs you have only seen the headlines. You give up after 3 misses in a row."
    ),
    "entertainment_fan": (
        "You are an ENTERTAINMENT FAN. You follow films, music and celebrities closely and you have "
        "read the FULL articles for every entertainment story in today's package. For sports and "
        "current affairs you have only seen the headlines. You give up after 4 misses in a row."
    ),
    "current_affairs_fan": (
        "You are a CURRENT AFFAIRS FAN. You follow politics, business and technology closely and you "
        "have read the FULL articles for every politics/business/tech story in today's package. For "
        "sports and entertainment you have only seen the headlines. You give up after 6 misses in a row."
    ),
}

MAX_FULL_ARTICLE_CHARS = 3200


def _persona_beat(persona: str) -> str:
    return PERSONAS[persona]["beat"]


def _news_context(puzzle: dict, news_day: dict, persona: str) -> str:
    """Build the persona's view of today's news: full text only for its own beat."""
    by_url = {a["url"]: a for a in news_day.get("articles", [])}
    beat = _persona_beat(persona)
    lines: list[str] = []
    seen: set[str] = set()
    for w in puzzle["words"]:
        src = w["source"]
        url = src["url"]
        if url in seen:
            continue
        seen.add(url)
        art = by_url.get(url)
        art_beat = art["beat"] if art else w["topic"]
        title = src["title"]
        if art_beat == beat:
            text = re.sub(r"\s+", " ", art["text"]).strip() if art else ""
            if len(text) > MAX_FULL_ARTICLE_CHARS:
                text = text[:MAX_FULL_ARTICLE_CHARS].rsplit(" ", 1)[0] + " ..."
            lines.append(f"[{len(seen)}] {title}\nFULL ARTICLE (you read this):\n{text}")
        else:
            lines.append(f"[{len(seen)}] {title}\n(headline only for you)")
    return "\n\n".join(lines)


def _grid_block(puzzle: dict, solved: set[str]) -> str:
    grid = [[None] * GRID_SIZE for _ in range(GRID_SIZE)]
    # Start with black squares; white squares are '.' until revealed.
    for r in range(GRID_SIZE):
        for c in range(GRID_SIZE):
            grid[r][c] = None if puzzle["grid"][r][c] == "#" else "."
    for w in puzzle["words"]:
        if w["answer"] in solved:
            r0, c0 = w["row"] - 1, w["col"] - 1
            dr, dc = (0, 1) if w["direction"] == "across" else (1, 0)
            for i, ch in enumerate(w["answer"]):
                grid[r0 + dr * i][c0 + dc * i] = ch
    rows = []
    for r in range(GRID_SIZE):
        rows.append("".join("#" if grid[r][c] is None else grid[r][c] for c in range(GRID_SIZE)))
    return "\n".join(rows)


def _clues_block(puzzle: dict, attempted: set[str], solved_answers: set[str]) -> str:
    lines = []
    for w in puzzle["words"]:
        if w["answer"] in solved_answers or w["id"] in attempted:
            continue
        lines.append(f"{w['id']} ({w['direction']}, {len(w['answer'])} letters): {w['clue']}")
    return "\n".join(lines) if lines else "(none)"


def _history_block(trace: list[dict]) -> str:
    if not trace:
        return "(no attempts yet)\n"
    lines = []
    for i, t in enumerate(trace, 1):
        verdict = "correct" if t["correct"] else ("blank" if not t["guess"] else "wrong")
        lines.append(f"{i}. {t['word']} -> {t['guess'] or '(blank)'} ({verdict})")
    return "\n".join(lines) + "\n"


def _clean_guess(raw) -> str:
    if raw is None:
        return ""
    s = str(raw).strip().upper()
    s = re.sub(r"[^A-Z]", "", s)
    return s


def _valid_response(resp, remaining_ids: set[str]) -> tuple[bool, str]:
    if not isinstance(resp, dict):
        return False, "response was not a JSON object"
    wid = str(resp.get("word", "")).strip().upper()
    if wid not in remaining_ids:
        return False, f"word id {wid!r} is not one of the open, unattempted ids {sorted(remaining_ids)}"
    guess = _clean_guess(resp.get("guess", ""))
    if len(guess) > 12:
        return False, "guess must be a single short word or empty"
    return True, ""


def _play_one(puzzle: dict, news_day: dict, persona: str, llm: GeminiClient) -> tuple[dict, list[dict]]:
    meta = PERSONAS[persona]
    limit = meta["miss_limit"]
    words = puzzle["words"]
    answers = {w["id"]: w["answer"] for w in words}
    id_by_answer = {w["answer"]: w["id"] for w in words}
    attempted: set[str] = set()
    solved_answers: set[str] = set()
    streak = 0
    gave_up = False
    trace: list[dict] = []

    while len(trace) < len(words):
        remaining = {w["id"] for w in words if w["id"] not in attempted and w["answer"] not in solved_answers}
        if not remaining:
            break
        prompt = PLAYER_PROMPT.format(
            persona_block=PERSONA_BLOCKS[persona],
            news_block=_news_context(puzzle, news_day, persona),
            grid_block=_grid_block(puzzle, solved_answers),
            clues_block=_clues_block(puzzle, attempted, solved_answers),
            history_block=_history_block(trace),
            streak=streak,
            limit=limit,
        )
        resp = None
        valid = False
        err = ""
        for repair_try in range(2):
            this_prompt = prompt
            if repair_try:
                this_prompt += (
                    f"\n\nYour previous response was invalid ({err}). Pick one word id from the open list "
                    f"({', '.join(sorted(remaining))}) and return JSON only."
                )
            raw = llm.generate_json(
                this_prompt,
                system=PLAYER_SYSTEM,
                temperature=0.0,
                max_output_tokens=700,
                label=f"play:{puzzle['puzzle_id']}:{persona}",
            )
            valid, err = _valid_response(raw, remaining)
            if valid:
                resp = raw
                break
        if not valid or resp is None:
            # Deterministic fallback so a malformed model reply cannot stall the game.
            wid = sorted(remaining)[0]
            resp = {"word": wid, "guess": "", "confidence": 0, "reason": "model reply invalid; forced blank"}

        wid = str(resp["word"]).strip().upper()
        guess = _clean_guess(resp.get("guess", ""))
        correct = bool(guess) and guess == answers[wid]
        attempted.add(wid)
        if correct:
            solved_answers.add(answers[wid])
            streak = 0
        else:
            streak += 1
        trace.append(
            {
                "word": wid,
                "guess": guess,
                "correct": correct,
                "blank": not bool(guess),
                "streak_after": streak,
                "confidence": resp.get("confidence"),
                "reason": str(resp.get("reason", ""))[:300],
            }
        )
        if streak >= limit:
            gave_up = True
            break

    attempts = []
    for t in trace:
        attempts.append({"word": t["word"], "guess": t["guess"]})
    play = {
        "persona": persona,
        "attempts": attempts,
        "gave_up": gave_up,
        "words_solved": len(solved_answers),
    }
    return play, trace


def play_puzzle(puzzle: dict, news_day: dict, llm: GeminiClient, *, verbose: bool = False) -> tuple[list[dict], dict]:
    """Play one puzzle with all three personas. Returns (plays, trace_by_persona)."""
    plays: list[dict] = []
    traces: dict[str, list[dict]] = {}
    for persona in PERSONAS:
        play, trace = _play_one(puzzle, news_day, persona, llm)
        plays.append(play)
        traces[persona] = trace
        if verbose:
            mark = "OK" if 5 <= play["words_solved"] <= 6 else "off-target"
            print(
                f"  play: {persona}: {play['words_solved']}/8 "
                f"(gave_up={play['gave_up']}, attempts={len(play['attempts'])}) [{mark}]",
                flush=True,
            )
    return plays, traces
