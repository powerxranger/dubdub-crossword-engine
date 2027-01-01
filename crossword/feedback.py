"""Self-improvement: read how the three personas played, then update the creator's playbook.

Two cooperating parts, both driven only by the play logs:

1. Deterministic controller
   Moves three creator knobs toward the 5-6/8 target band:
     * topic_quota[b]        - how many of the 8 words come from beat b
     * body_share[b]         - share of beat-b answers clued from the article body
                               (harder for non-experts, still fair to beat-b readers)
     * familiarity_target[b] - how everyday beat-b answers should be
   Its rules are unit-tested; it never sees the news or the answers' difficulty.

2. LLM coach
   Reads the same attempts (including wrong guesses and player reasons), writes a short
   diagnosis, and may add/remove clue-writing guidance rules (bounded to 8 short rules).
   The coach cannot touch numbers or code.
"""
from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

from .config import BEATS, PERSONA_BY_BEAT, PERSONAS, TARGET_MAX, TARGET_MIN, TARGET_MID

SHARE_STEPS = [0.0, 0.25, 0.5, 0.75, 1.0]
QUOTA_MIN = 1
QUOTA_MAX = 4


def initial_playbook() -> dict:
    """The creator's starting point before it has seen any plays."""
    return {
        "version": 0,
        "topic_quota": {"sports": 3, "entertainment": 3, "current_affairs": 2},
        "body_share": {"sports": 0.25, "entertainment": 0.25, "current_affairs": 0.25},
        "familiarity_target": {"sports": 3, "entertainment": 3, "current_affairs": 3},
        "clue_guidance": [],
    }


def _beat_of(persona: str) -> str:
    return PERSONAS[persona]["beat"]


def _step_share(value: float, delta: int) -> float:
    # snap to the nearest step then move by delta steps
    idx = min(range(len(SHARE_STEPS)), key=lambda i: abs(SHARE_STEPS[i] - value))
    idx = max(0, min(len(SHARE_STEPS) - 1, idx + delta))
    return SHARE_STEPS[idx]


def controller_update(playbook: dict, plays: list[dict]) -> tuple[dict, list[dict], dict]:
    """Score-feedback controller. Returns (updated_playbook_copy, changes, diagnostics)."""
    pb = deepcopy(playbook)
    solved = {p["persona"]: int(p["words_solved"]) for p in plays}
    errors = {p: TARGET_MID - solved[p] for p in PERSONAS}
    changes: list[dict] = []
    transferred: set[str] = set()

    quota = pb["topic_quota"]
    # 1) Quota transfer: take one word slot from an over-target persona's beat and give it
    #    to an under-target persona's beat. This makes the puzzle easier for the low scorer
    #    (more own-beat words) and harder for the high scorer (fewer own-beat words).
    lows = sorted([p for p in PERSONAS if solved[p] < TARGET_MIN], key=lambda p: (-errors[p], p))
    highs = sorted([p for p in PERSONAS if solved[p] > TARGET_MAX], key=lambda p: (errors[p], p))
    for low in lows:
        for high in highs:
            b_from, b_to = _beat_of(high), _beat_of(low)
            if b_from == b_to:
                continue
            if quota[b_from] > QUOTA_MIN and quota[b_to] < QUOTA_MAX:
                old_from, old_to = quota[b_from], quota[b_to]
                quota[b_from] -= 1
                quota[b_to] += 1
                transferred.add(low)
                transferred.add(high)
                changes.append(
                    {
                        "knob": "topic_quota",
                        "detail": f"{b_from} {old_from}->{quota[b_from]}, {b_to} {old_to}->{quota[b_to]}",
                        "before": {"from": b_from, "from_value": old_from, "to": b_to, "to_value": old_to},
                        "after": {b_from: quota[b_from], b_to: quota[b_to]},
                        "reason": (
                            f"{high} solved {solved[high]}/8 (over target {TARGET_MIN}-{TARGET_MAX}) and "
                            f"{low} solved {solved[low]}/8 (under target): moved one word slot from "
                            f"{b_from} to {b_to}."
                        ),
                    }
                )
                break

    # 2) Body-clue share per beat: body clues are fair for readers of that beat but harder
    #    for everyone else. Only non-experts who are actually outside the target band move
    #    this knob; if both non-experts are inside the band, leave the beat alone.
    for beat in BEATS:
        outsiders = [p for p in PERSONAS if PERSONAS[p]["beat"] != beat and not (TARGET_MIN <= solved[p] <= TARGET_MAX)]
        old = pb["body_share"][beat]
        new = old
        why = ""
        if outsiders:
            mean_err = sum(errors[p] for p in outsiders) / len(outsiders)
            if mean_err > 0.25:
                new = _step_share(old, -1)
                why = f"out-of-band non-{beat} fans averaged {TARGET_MID - mean_err:.1f}/8 (need easier)"
            elif mean_err < -0.25:
                new = _step_share(old, +1)
                why = f"out-of-band non-{beat} fans averaged {TARGET_MID - mean_err:.1f}/8 (need harder)"
        if new != old:
            pb["body_share"][beat] = new
            changes.append(
                {
                    "knob": "body_share",
                    "detail": f"{beat} {old:.2f}->{new:.2f}",
                    "before": old,
                    "after": new,
                    "reason": f"{why}; body clues are the fair way to adjust difficulty for non-experts.",
                }
            )

    # 3) Own-beat answer familiarity: only for personas that were not already part of a
    #    quota transfer, and only when outside the band. More familiar answers = easier.
    for p in sorted(PERSONAS):
        beat = _beat_of(p)
        old = pb["familiarity_target"][beat]
        if p in transferred:
            continue
        if solved[p] < TARGET_MIN:
            new = min(5, old + 1)
            why = f"{p} solved {solved[p]}/8 (under target): asked for more everyday {beat} answers"
        elif solved[p] > TARGET_MAX:
            new = max(1, old - 1)
            why = f"{p} solved {solved[p]}/8 (over target): asked for more niche {beat} answers"
        else:
            new = old
        if new != old:
            pb["familiarity_target"][beat] = new
            changes.append(
                {
                    "knob": "familiarity_target",
                    "detail": f"{beat} {old}->{new}",
                    "before": old,
                    "after": new,
                    "reason": why,
                }
            )

    diagnostics = {
        "solved": solved,
        "errors_vs_mid": {p: round(errors[p], 2) for p in PERSONAS},
        "in_target": {p: TARGET_MIN <= solved[p] <= TARGET_MAX for p in PERSONAS},
        "quota_total": sum(quota.values()),
    }
    return pb, changes, diagnostics


# --------------------------------------------------------------------------- coach
COACH_SYSTEM = """You are the coach inside a news-crossword creator. Your only job is to read how
three fixed player personas played the last puzzle and turn that evidence into a few short,
general clue-writing rules for the next puzzle. You do not change numbers, code, the player, or
the news source. You return strict JSON only."""

COACH_PROMPT = """PLAYBOOK IN FORCE DURING THE LAST PUZZLE
{playbook_block}

HOW EACH PERSONA PLAYED
{plays_block}

PER-WORD OUTCOMES (answer is known to you; players never saw it)
{word_table}

DIAGNOSE, THEN WRITE AT MOST 2 NEW GUIDANCE RULES.
Guidance rules are injected into future candidate-extraction and clue-polishing prompts, so they
must be general, checkable and actionable, e.g.:
- "For entertainment clues, make sure the clue points to the film or person by name when the headline does."
- "Avoid clues whose only support is a number buried in the body when the answer belongs to a non-fan beat."
Do not write rules about specific answers, sources, dates, or these players' names.
Do not tell the creator to make clues ambiguous, misleading, or to include the answer.
If a previous rule clearly backfired, ask to drop it by quoting it exactly.
If nothing general can be learned this round, return empty lists.
Each rule must be one complete sentence of at most 170 characters.

Return JSON exactly:
{{
  "summary": "2-4 sentence reading of what happened and why",
  "persona_notes": {{"sports_fan": "one sentence", "entertainment_fan": "one sentence", "current_affairs_fan": "one sentence"}},
  "guidance_add": ["rule", "..."],
  "guidance_drop": ["exact existing rule", "..."]
}}"""


def _guard_guidance(rule: str, limit: int = 240) -> str:
    """Normalise a coach rule without cutting it mid-word or mid-sentence."""
    rule = " ".join(str(rule).split()).strip().strip('"')
    if len(rule) <= limit:
        return rule
    # Prefer keeping whole sentences; otherwise cut at a word boundary.
    sentences = re.split(r"(?<=[.!?])\s+", rule)
    out = ""
    for sentence in sentences:
        candidate = (out + " " + sentence).strip()
        if len(candidate) <= limit:
            out = candidate
        else:
            break
    if out:
        return out
    cut = rule[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-'\"")
    if not cut.endswith((".", "!", "?")):
        cut += "."
    return cut


def _play_details(puzzle: dict, plays: list[dict], traces: dict[str, list[dict]], depth_by_answer: dict[str, str]) -> dict:
    """Organise attempts per persona with attempt order, outcome and clue metadata."""
    words = {w["id"]: w for w in puzzle["words"]}
    out: dict[str, list[dict]] = {}
    for play in plays:
        persona = play["persona"]
        tr = {t["word"]: t for t in traces.get(persona, [])}
        rows = []
        for i, att in enumerate(play["attempts"], 1):
            w = words[att["word"]]
            t = tr.get(att["word"], {})
            correct = att["guess"] == w["answer"]
            outcome = "correct" if correct else ("blank" if not att["guess"] else "wrong")
            rows.append(
                {
                    "order": i,
                    "word_id": w["id"],
                    "answer": w["answer"],
                    "topic": w["topic"],
                    "depth": depth_by_answer.get(w["answer"], "headline"),
                    "clue": w["clue"],
                    "guess": att["guess"],
                    "outcome": outcome,
                    "confidence": t.get("confidence"),
                    "reason": t.get("reason", ""),
                }
            )
        # Words never reached because the player gave up.
        attempted_ids = {a["word"] for a in play["attempts"]}
        for w in puzzle["words"]:
            if w["id"] not in attempted_ids:
                rows.append(
                    {
                        "order": None,
                        "word_id": w["id"],
                        "answer": w["answer"],
                        "topic": w["topic"],
                        "depth": depth_by_answer.get(w["answer"], "headline"),
                        "clue": w["clue"],
                        "guess": "",
                        "outcome": "not_attempted",
                        "confidence": None,
                        "reason": "gave up before reaching this word",
                    }
                )
        out[persona] = rows
    return out


def _plays_block(play_rows: dict, plays: list[dict]) -> str:
    lines = []
    for play in plays:
        p = play["persona"]
        rows = play_rows[p]
        lines.append(
            f"## {p} (gives up after {PERSONAS[p]['miss_limit']} misses in a row) - solved {play['words_solved']}/8, gave_up={play['gave_up']}"
        )
        for r in rows:
            if r["outcome"] == "not_attempted":
                continue
            guess = r["guess"] if r["guess"] else "(blank)"
            line = f"  {r['order']}. {r['word_id']} -> {guess} [{r['outcome']}] | {r['topic']} / {r['depth']} clue: {r['clue']} (answer: {r['answer']})"
            if r.get("reason"):
                line += f" | player reason: {r['reason'][:160]}"
            lines.append(line)
    return "\n".join(lines)


def _coach_update(playbook: dict, puzzle: dict, plays: list[dict], play_rows: dict, llm) -> dict:
    playbook_block = "\n".join(
        [
            f"- topic_quota: {playbook['topic_quota']}",
            f"- body_share: {playbook['body_share']}",
            f"- familiarity_target: {playbook['familiarity_target']}",
            "- clue_guidance:",
        ]
        + ([f"    * {g}" for g in playbook.get("clue_guidance", [])] or ["    * (none)"])
    )
    table_lines = []
    for p, rows in play_rows.items():
        solved = [r for r in rows if r["outcome"] == "correct"]
        wrong = [r for r in rows if r["outcome"] in ("wrong", "blank")]
        table_lines.append(
            f"{p}: solved {len(solved)}/8; wrong/blank {len(wrong)}; "
            f"not attempted {sum(1 for r in rows if r['outcome']=='not_attempted')}"
        )
    prompt = COACH_PROMPT.format(
        playbook_block=playbook_block,
        plays_block=_plays_block(play_rows, plays),
        word_table="\n".join(table_lines),
    )
    try:
        raw = llm.generate_json(prompt, system=COACH_SYSTEM, temperature=0.0, max_output_tokens=1400, label="coach")
        if not isinstance(raw, dict):
            raise ValueError("coach returned non-object")
    except Exception as exc:  # noqa: BLE001
        return {
            "summary": f"Coach unavailable ({type(exc).__name__}); numeric controller only.",
            "persona_notes": {},
            "guidance_add": [],
            "guidance_drop": [],
        }
    adds = raw.get("guidance_add") or []
    drops = raw.get("guidance_drop") or []
    if not isinstance(adds, list):
        adds = [adds]
    if not isinstance(drops, list):
        drops = [drops]
    notes = raw.get("persona_notes") if isinstance(raw.get("persona_notes"), dict) else {}
    return {
        "summary": str(raw.get("summary", "")).strip()[:700],
        "persona_notes": {str(k): str(v).strip()[:300] for k, v in notes.items() if k in PERSONAS},
        "guidance_add": [_guard_guidance(x) for x in adds if str(x).strip()][:2],
        "guidance_drop": [_guard_guidance(x) for x in drops if str(x).strip()][:4],
    }


def _merge_guidance(existing: list[str], add: list[str], drop: list[str]) -> tuple[list[str], list[str], list[str]]:
    """Remove exact drops, append new rules (deduped, max 8 total). Returns (new_list, added, removed)."""
    removed = [g for g in existing if g in drop]
    kept = [g for g in existing if g not in drop]
    added: list[str] = []
    for rule in add:
        if rule and rule not in kept and rule not in added:
            added.append(rule)
    new_list = kept + added
    # Cap at 8 rules: drop the oldest non-new rules first.
    if len(new_list) > 8:
        overflow = len(new_list) - 8
        removable = [g for g in kept]
        new_list = kept[overflow:] + added
        removed.extend(removable[:overflow])
    return new_list, added, removed


def update_playbook(
    playbook: dict,
    puzzle: dict,
    plays: list[dict],
    traces: dict[str, list[dict]],
    depth_by_answer: dict[str, str],
    coach_llm,
) -> tuple[dict, dict]:
    """One full self-improvement step. Returns (new_playbook, log_entry)."""
    old = deepcopy(playbook)
    new, numeric_changes, diagnostics = controller_update(old, plays)

    play_rows = _play_details(puzzle, plays, traces, depth_by_answer)
    coach = _coach_update(old, puzzle, plays, play_rows, coach_llm)
    new_guidance, added, removed = _merge_guidance(
        list(old.get("clue_guidance", [])),
        coach.get("guidance_add", []),
        coach.get("guidance_drop", []),
    )
    new["clue_guidance"] = new_guidance
    new["version"] = int(old.get("version", 0)) + 1

    entry = {
        "round": old.get("version", 0) + 1,
        "date": puzzle["news_date"],
        "puzzle_id": puzzle["puzzle_id"],
        "playbook_before": old.get("version", 0),
        "playbook_after": new["version"],
        "scores": {p["persona"]: p["words_solved"] for p in plays},
        "gave_up": {p["persona"]: p["gave_up"] for p in plays},
        "in_target": diagnostics["in_target"],
        "diagnostics": diagnostics,
        "numeric_changes": numeric_changes,
        "guidance_changes": {"added": added, "removed": removed},
        "coach": coach,
        "plays": plays,
        "play_rows": play_rows,
        "playbook_before_snapshot": old,
        "playbook_after_snapshot": new,
    }
    return new, entry


# --------------------------------------------------------------------- log rendering
def _score_cell(play: dict) -> str:
    n = play["words_solved"]
    mark = "in target" if TARGET_MIN <= n <= TARGET_MAX else ("too easy" if n > TARGET_MAX else "too hard")
    gu = ", gave up" if play["gave_up"] else ""
    return f"{n}/8 ({mark}{gu})"


def render_improvement_log(entries: list[dict], *, meta: dict | None = None) -> str:
    """Render the auto-written improvement log (one entry per training round)."""
    meta = meta or {}
    lines: list[str] = []
    lines.append("# Improvement log")
    lines.append("")
    lines.append("_Written automatically by `python -m crossword demo`; one entry per training round._")
    lines.append("")
    if meta:
        lines.append(f"- Creator model: `{meta.get('creator_model', '')}`; Coach model: `{meta.get('coach_model', '')}`; Player model: `{meta.get('player_model', '')}`")
        lines.append(f"- Target: each persona solves {TARGET_MIN} or {TARGET_MAX} of the 8 words.")
        lines.append("- Only the player's attempts are used: scores drive the numeric controller; wrong guesses, blanks and player reasons drive the LLM coach's clue-writing guidance.")
        lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append("| Round | News date | Sports fan | Entertainment fan | Current affairs fan | Creator changes |")
    lines.append("|---|---|---|---|---|---|")
    for e in entries:
        scores = e["scores"]
        changed = len(e["numeric_changes"]) + len(e["guidance_changes"]["added"]) + len(e["guidance_changes"]["removed"])
        change_txt = "none" if changed == 0 else ", ".join(
            [c["knob"] for c in e["numeric_changes"]] + (["guidance"] if (e["guidance_changes"]["added"] or e["guidance_changes"]["removed"]) else [])
        )
        lines.append(
            f"| {e['round']} | {e['date']} | {scores['sports_fan']}/8 | {scores['entertainment_fan']}/8 | "
            f"{scores['current_affairs_fan']}/8 | {change_txt} |"
        )
    lines.append("")
    for e in entries:
        lines.append(f"## Round {e['round']} - {e['date']} ({e['puzzle_id']})")
        lines.append("")
        lines.append(f"Playbook v{e['playbook_before']} -> v{e['playbook_after']}")
        lines.append("")
        lines.append("### How each persona played")
        lines.append("")
        for persona in PERSONAS:
            rows = e["play_rows"][persona]
            solved_rows = [r for r in rows if r["outcome"] == "correct"]
            gu = next((p for p in e.get("plays", []) if p["persona"] == persona), None)
            note = e["coach"].get("persona_notes", {}).get(persona, "")
            summary = f"- **{persona}: {len(solved_rows)}/8 solved**"
            if gu is not None and gu.get("gave_up"):
                summary += ", gave up"
            if note:
                summary += f" - {note}"
            lines.append(summary)
            seq = []
            for r in rows:
                if r["outcome"] == "not_attempted":
                    continue
                icon = {"correct": "yes", "wrong": "no", "blank": "blank"}[r["outcome"]]
                g = f"`{r['guess']}`" if r["guess"] else "blank"
                seq.append(f"{r['word_id']} ({r['topic']}, {r['depth']}): {g} [{icon}]")
            lines.append(f"  - Attempts: {'; '.join(seq) if seq else 'none'}")
            skipped = [r for r in rows if r["outcome"] == "not_attempted"]
            if skipped:
                lines.append(f"  - Never reached: {', '.join(r['word_id'] for r in skipped)}")
        lines.append("")
        lines.append("### What the creator changed")
        lines.append("")
        if not e["numeric_changes"] and not e["guidance_changes"]["added"] and not e["guidance_changes"]["removed"]:
            lines.append("- No parameter changes: every persona finished inside the 5-6 target band.")
        for c in e["numeric_changes"]:
            lines.append(f"- `{c['knob']}`: {c['detail']} - {c['reason']}")
        for g in e["guidance_changes"]["removed"]:
            lines.append(f"- guidance removed: \"{g}\"")
        for g in e["guidance_changes"]["added"]:
            lines.append(f"- guidance added: \"{g}\"")
        if e["coach"].get("summary"):
            lines.append("")
            lines.append(f"**Coach's reading:** {e['coach']['summary']}")
        if e["guidance_changes"]["added"] or e["guidance_changes"]["removed"]:
            current = e["playbook_after_snapshot"].get("clue_guidance", [])
            lines.append("")
            lines.append("**Guidance now in force:**")
            for g in current:
                lines.append(f"- {g}")
            if not current:
                lines.append("- (none)")
        lines.append("")
        pb = e["playbook_after_snapshot"]
        lines.append(
            f"_Playbook after round {e['round']}: quota={pb['topic_quota']}, body_share={pb['body_share']}, "
            f"familiarity_target={pb['familiarity_target']}._"
        )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
