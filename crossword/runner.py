"""High-level run loops: 5-round demo, final run, and baseline evaluation."""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import (
    BEATS,
    FINAL_DATES,
    OUTPUT_DIR,
    PERSONAS,
    RUNS_DIR,
    TARGET_MAX,
    TARGET_MIN,
    TRAIN_DATES,
    coach_model,
    creator_model,
    player_model,
)
from .creator import create_puzzle
from .feedback import initial_playbook, render_improvement_log, update_playbook
from .llm import GeminiClient
from .news import load_news
from .player import play_puzzle
from .validation import starter_check


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _clients():
    creator = GeminiClient(creator_model(), max_output_tokens=8192)
    coach = GeminiClient(coach_model(), max_output_tokens=1600)
    player = GeminiClient(player_model(), max_output_tokens=800)
    return creator, coach, player


def _stats(creator, coach, player) -> dict:
    def snap(c):
        return dict(c.stats)

    return {"creator": snap(creator), "coach": snap(coach), "player": snap(player)}


def _scores(in_target: dict[str, bool], solved: dict[str, int]) -> dict:
    return {
        "solved": solved,
        "in_target": in_target,
        "total_solved": sum(solved.values()),
        "all_in_target": all(in_target.values()),
        "in_target_count": sum(1 for v in in_target.values() if v),
    }


def run_demo(
    dates: list[str] | None = None,
    out_dir: Path | None = None,
    *,
    verbose: bool = True,
) -> dict:
    """Run the 5-round self-improvement loop. One command, no hand edits between rounds."""
    dates = list(dates or TRAIN_DATES)
    out = Path(out_dir) if out_dir else RUNS_DIR / "demo"
    rounds_dir, pb_dir, meta_dir = out / "rounds", out / "playbooks", out / "meta"
    for d in (rounds_dir, pb_dir, meta_dir):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True, exist_ok=True)
    log_path = out / "improvement_log.md"
    if log_path.exists():
        log_path.unlink()

    creator, coach, player = _clients()
    playbook = initial_playbook()
    write_json(pb_dir / "playbook.v0.json", playbook)
    entries: list[dict] = []
    round_summaries: list[dict] = []

    for idx, date_str in enumerate(dates, 1):
        round_id = f"round-{idx}"
        if verbose:
            print(f"\n=== Round {idx}/{len(dates)} | {date_str} | playbook v{playbook['version']} ===", flush=True)
        news = load_news(date_str)
        puzzle, meta = create_puzzle(news, playbook, round_id, creator, verbose=verbose)
        plays, traces = play_puzzle(puzzle, news, player, verbose=verbose)
        puzzle["plays"] = plays

        errs = starter_check(puzzle)
        if errs:
            raise RuntimeError(f"{round_id} failed the starter checker: {errs}")

        write_json(rounds_dir / f"{round_id}.json", puzzle)
        write_json(meta_dir / f"{round_id}.meta.json", {"meta": meta, "traces": traces})

        new_playbook, entry = update_playbook(playbook, puzzle, plays, traces, meta["depths"], coach)
        entry["round"] = idx
        entries.append(entry)
        write_json(pb_dir / f"playbook.v{new_playbook['version']}.json", new_playbook)
        write_json(meta_dir / f"{round_id}.feedback.json", {k: v for k, v in entry.items() if k != "play_rows"})

        log_meta = {
            "creator_model": creator_model(),
            "coach_model": coach_model(),
            "player_model": player_model(),
        }
        log_path.write_text(render_improvement_log(entries, meta=log_meta), encoding="utf-8")

        round_summaries.append(
            {
                "round": idx,
                "date": date_str,
                "puzzle_id": round_id,
                "playbook_before": entry["playbook_before"],
                "playbook_after": entry["playbook_after"],
                "scores": entry["scores"],
                "in_target": entry["in_target"],
                "numeric_changes": [c["detail"] for c in entry["numeric_changes"]],
                "guidance_added": entry["guidance_changes"]["added"],
            }
        )
        playbook = new_playbook
        if verbose:
            print(
                f"  round {idx} scores: {entry['scores']} | changes: "
                f"{[c['detail'] for c in entry['numeric_changes']] or 'none'}"
                f"{' | guidance +' + str(len(entry['guidance_changes']['added'])) if entry['guidance_changes']['added'] else ''}",
                flush=True,
            )

    write_json(pb_dir / "playbook.final.json", playbook)
    summary = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "dates": dates,
        "creator_model": creator_model(),
        "coach_model": coach_model(),
        "player_model": player_model(),
        "rounds": round_summaries,
        "final_playbook": playbook,
        "llm_stats": _stats(creator, coach, player),
    }
    write_json(out / "summary.json", summary)
    if verbose:
        print(f"\nImprovement log: {log_path}", flush=True)
    return summary


def run_final(
    dates: list[str] | None = None,
    playbook_path: Path | None = None,
    out_dir: Path | None = None,
    *,
    verbose: bool = True,
) -> dict:
    """Freeze the learned creator and produce the 3 submission puzzles on unseen days."""
    dates = list(dates or FINAL_DATES)
    out = Path(out_dir) if out_dir else OUTPUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    pb_path = Path(playbook_path) if playbook_path else RUNS_DIR / "demo" / "playbooks" / "playbook.final.json"
    if not pb_path.exists():
        raise FileNotFoundError(f"final playbook not found: {pb_path}")
    playbook = json.loads(pb_path.read_text(encoding="utf-8"))
    final_meta_dir = RUNS_DIR / "final"
    final_meta_dir.mkdir(parents=True, exist_ok=True)

    creator, coach, player = _clients()
    rounds: list[dict] = []
    for idx, date_str in enumerate(dates, 1):
        puzzle_id = f"final-{idx}"
        if verbose:
            print(f"\n=== Final {idx}/{len(dates)} | {date_str} | playbook v{playbook['version']} ===", flush=True)
        news = load_news(date_str)
        puzzle, meta = create_puzzle(news, playbook, puzzle_id, creator, verbose=verbose)
        plays, traces = play_puzzle(puzzle, news, player, verbose=verbose)
        puzzle["plays"] = plays
        errs = starter_check(puzzle)
        if errs:
            raise RuntimeError(f"{puzzle_id} failed the starter checker: {errs}")
        write_json(out / f"{puzzle_id}.json", puzzle)
        write_json(final_meta_dir / f"{puzzle_id}.meta.json", {"meta": meta, "traces": traces})
        scores = {p["persona"]: p["words_solved"] for p in plays}
        in_target = {p: TARGET_MIN <= scores[p] <= TARGET_MAX for p in PERSONAS}
        rounds.append(
            {
                "puzzle_id": puzzle_id,
                "news_date": date_str,
                "scores": scores,
                "gave_up": {p["persona"]: p["gave_up"] for p in plays},
                "in_target": in_target,
                "in_target_count": sum(in_target.values()),
                "playbook_version": playbook["version"],
            }
        )
        if verbose:
            print(f"  final-{idx} scores: {scores} | in target: {sum(in_target.values())}/3", flush=True)

    # Keep the submission folder self-contained: the improvement log comes from the demo run.
    demo_log = pb_path.parent.parent / "improvement_log.md"
    if demo_log.exists():
        shutil.copyfile(demo_log, out / "improvement_log.md")

    summary = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "dates": dates,
        "playbook_path": str(pb_path),
        "playbook_version": playbook["version"],
        "creator_model": creator_model(),
        "coach_model": coach_model(),
        "player_model": player_model(),
        "rounds": rounds,
        "all_personas_in_target": all(r["in_target_count"] == 3 for r in rounds),
        "llm_stats": _stats(creator, coach, player),
    }
    write_json(final_meta_dir / "summary.json", summary)
    return summary


def run_baseline(
    dates: list[str] | None = None,
    out_dir: Path | None = None,
    *,
    verbose: bool = True,
) -> dict:
    """Read-only diagnostic: the untrained creator (playbook v0) on the same final days.

    Does not update anything and does not feed back into the final creator. Used only to
    test whether the learned playbook beats the generic starting point on unseen days.
    """
    dates = list(dates or FINAL_DATES)
    out = Path(out_dir) if out_dir else RUNS_DIR / "baseline"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)
    playbook = initial_playbook()
    creator, coach, player = _clients()
    rounds: list[dict] = []
    for idx, date_str in enumerate(dates, 1):
        puzzle_id = f"baseline-{idx}"
        if verbose:
            print(f"\n=== Baseline {idx}/{len(dates)} | {date_str} | playbook v0 ===", flush=True)
        news = load_news(date_str)
        puzzle, meta = create_puzzle(news, playbook, puzzle_id, creator, verbose=verbose)
        plays, traces = play_puzzle(puzzle, news, player, verbose=verbose)
        puzzle["plays"] = plays
        errs = starter_check(puzzle)
        if errs:
            raise RuntimeError(f"{puzzle_id} failed the starter checker: {errs}")
        write_json(out / f"{puzzle_id}.json", puzzle)
        write_json(out / f"{puzzle_id}.meta.json", {"meta": meta, "traces": traces})
        scores = {p["persona"]: p["words_solved"] for p in plays}
        in_target = {p: TARGET_MIN <= scores[p] <= TARGET_MAX for p in PERSONAS}
        rounds.append(
            {
                "puzzle_id": puzzle_id,
                "news_date": date_str,
                "scores": scores,
                "in_target": in_target,
                "in_target_count": sum(in_target.values()),
            }
        )
        if verbose:
            print(f"  baseline-{idx} scores: {scores} | in target: {sum(in_target.values())}/3", flush=True)
    summary = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "dates": dates,
        "playbook_version": 0,
        "rounds": rounds,
        "all_personas_in_target": all(r["in_target_count"] == 3 for r in rounds),
        "llm_stats": _stats(creator, coach, player),
    }
    write_json(out / "summary.json", summary)
    return summary


def compare_summaries(final_summary: dict, baseline_summary: dict) -> dict:
    """Pair the frozen final run with the untrained v0 baseline on the same news days."""
    base_by_date = {r["news_date"]: r for r in baseline_summary.get("rounds", [])}
    rows = []
    for fr in final_summary.get("rounds", []):
        br = base_by_date.get(fr["news_date"], {})
        rows.append(
            {
                "news_date": fr["news_date"],
                "final": fr["scores"],
                "baseline": br.get("scores", {}),
                "final_in_target": fr.get("in_target_count", 0),
                "baseline_in_target": br.get("in_target_count", 0),
            }
        )

    def total(summary: dict, persona: str) -> int:
        return sum(int(r["scores"].get(persona, 0)) for r in summary.get("rounds", []))

    personas = list(PERSONAS)
    out = {
        "dates": final_summary.get("dates", []),
        "baseline_playbook_version": baseline_summary.get("playbook_version", 0),
        "final_playbook_version": final_summary.get("playbook_version"),
        "rows": rows,
        "baseline_in_target": sum(int(r.get("in_target_count", 0)) for r in baseline_summary.get("rounds", [])),
        "final_in_target": sum(int(r.get("in_target_count", 0)) for r in final_summary.get("rounds", [])),
        "baseline_totals": {p: total(baseline_summary, p) for p in personas},
        "final_totals": {p: total(final_summary, p) for p in personas},
        "baseline_mean": {
            p: round(total(baseline_summary, p) / max(1, len(baseline_summary.get("rounds", []))), 2) for p in personas
        },
        "final_mean": {
            p: round(total(final_summary, p) / max(1, len(final_summary.get("rounds", []))), 2) for p in personas
        },
    }
    return out


def render_comparison_table(cmp: dict) -> str:
    lines = [
        "| News date | Final creator (learned) | Untrained v0 baseline |",
        "|---|---|---|",
    ]
    for r in cmp["rows"]:
        f = r["final"]
        b = r["baseline"]
        lines.append(
            f"| {r['news_date']} | S {f.get('sports_fan', '?')} / E {f.get('entertainment_fan', '?')} / "
            f"C {f.get('current_affairs_fan', '?')} ({r['final_in_target']}/3 in target) | "
            f"S {b.get('sports_fan', '?')} / E {b.get('entertainment_fan', '?')} / "
            f"C {b.get('current_affairs_fan', '?')} ({r['baseline_in_target']}/3 in target) |"
        )
    lines.append("")
    lines.append(
        f"Persona-days inside the 5-6 target band: final **{cmp['final_in_target']}/9** vs untrained baseline **{cmp['baseline_in_target']}/9**."
    )
    return "\n".join(lines)
