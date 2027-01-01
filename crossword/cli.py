"""Command line entry point: python -m crossword <demo|final|baseline|show|verify|news>."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import FINAL_DATES, TRAIN_DATES
from .validation import starter_check


def cmd_demo(args) -> int:
    from .runner import run_demo

    dates = [d.strip() for d in args.dates.split(",") if d.strip()] if args.dates else TRAIN_DATES
    summary = run_demo(dates, Path(args.out) if args.out else None, verbose=not args.quiet)
    print("\nTraining summary:")
    for r in summary["rounds"]:
        print(f"  round {r['round']} ({r['date']}): {r['scores']} -> {r['numeric_changes'] or 'no numeric change'}")
    return 0


def cmd_final(args) -> int:
    from .runner import run_final

    dates = [d.strip() for d in args.dates.split(",") if d.strip()] if args.dates else FINAL_DATES
    summary = run_final(
        dates,
        Path(args.playbook) if args.playbook else None,
        Path(args.out) if args.out else None,
        verbose=not args.quiet,
    )
    print("\nFinal run summary:")
    for r in summary["rounds"]:
        print(f"  {r['puzzle_id']} ({r['news_date']}): {r['scores']} in_target={r['in_target_count']}/3")
    return 0


def cmd_baseline(args) -> int:
    from .runner import run_baseline

    dates = [d.strip() for d in args.dates.split(",") if d.strip()] if args.dates else FINAL_DATES
    summary = run_baseline(dates, Path(args.out) if args.out else None, verbose=not args.quiet)
    print("\nBaseline summary:")
    for r in summary["rounds"]:
        print(f"  {r['puzzle_id']} ({r['news_date']}): {r['scores']} in_target={r['in_target_count']}/3")
    return 0


def cmd_verify(args) -> int:
    bad = False
    for f in args.files:
        try:
            data = json.loads(Path(f).read_text(encoding="utf-8"))
            errs = starter_check(data)
        except Exception as exc:  # noqa: BLE001
            errs = [f"bad format: {type(exc).__name__}: {exc}"]
        bad |= bool(errs)
        print(f"{'FAIL' if errs else 'PASS'} {f}")
        for m in errs:
            print(f"  - {m}")
    return 1 if bad else 0


def cmd_show(args) -> int:
    for f in args.files:
        p = json.loads(Path(f).read_text(encoding="utf-8"))
        print(f"\n=== {p['puzzle_id']} | {p['news_date']} ===")
        for row in p["grid"]:
            print("  " + " ".join("■" if ch == "#" else ch for ch in row))
        print("\nClues:")
        for w in p["words"]:
            print(f"  {w['id']:>3}  [{w['topic']}]  {w['clue']}  ({len(w['answer'])})")
        print("\nAnswers:")
        print("  " + ", ".join(f"{w['id']}={w['answer']}" for w in p["words"]))
        print("\nPlays:")
        by_id = {w["id"]: w for w in p["words"]}
        for play in p["plays"]:
            print(f"  {play['persona']}: {play['words_solved']}/8 solved, gave_up={play['gave_up']}")
            for a in play["attempts"]:
                w = by_id[a["word"]]
                mark = "✓" if a["guess"] == w["answer"] else ("·" if not a["guess"] else "✗")
                print(f"      {mark} {a['word']} -> {a['guess'] or '(blank)'}")
    return 0


def cmd_compare(args) -> int:
    from .runner import compare_summaries, render_comparison_table, write_json

    final_path = Path(args.final)
    baseline_path = Path(args.baseline)
    if not final_path.exists() or not baseline_path.exists():
        print("missing summary file; run `python -m crossword final ...` and `python -m crossword baseline ...` first")
        return 1
    final_summary = json.loads(final_path.read_text(encoding="utf-8"))
    baseline_summary = json.loads(baseline_path.read_text(encoding="utf-8"))
    cmp = compare_summaries(final_summary, baseline_summary)
    write_json(final_path.parent / "baseline_comparison.json", cmp)
    print(render_comparison_table(cmp))
    return 0


def cmd_news(args) -> int:
    from .news import fetch_news

    data = fetch_news(args.date, force=args.force, verbose=True)
    print(f"{data['date']}: {len(data['articles'])} articles")
    for a in data["articles"]:
        print(f"  {a['beat'][:4]} | {a['source'][:18]:<18} | {a['title'][:90]}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m crossword", description="Self-improving news crossword engine")
    sub = p.add_subparsers(dest="command", required=True)

    d = sub.add_parser("demo", help="run the 5-round self-improvement loop")
    d.add_argument("--dates", default="", help="comma separated dates (default: 5 training days)")
    d.add_argument("--out", default="", help="output directory (default: runs/demo)")
    d.add_argument("--quiet", action="store_true")
    d.set_defaults(func=cmd_demo)

    f = sub.add_parser("final", help="run the frozen final creator on 3 unseen days")
    f.add_argument("--dates", default="", help="comma separated dates (default: 3 final days)")
    f.add_argument("--playbook", default="", help="path to learned playbook (default: runs/demo/playbooks/playbook.final.json)")
    f.add_argument("--out", default="", help="output directory (default: output)")
    f.add_argument("--quiet", action="store_true")
    f.set_defaults(func=cmd_final)

    b = sub.add_parser("baseline", help="diagnostic: untrained playbook v0 on the final days")
    b.add_argument("--dates", default="", help="comma separated dates (default: 3 final days)")
    b.add_argument("--out", default="", help="output directory (default: runs/baseline)")
    b.add_argument("--quiet", action="store_true")
    b.set_defaults(func=cmd_baseline)

    v = sub.add_parser("verify", help="check puzzle files with the starter checker")
    v.add_argument("files", nargs="+")
    v.set_defaults(func=cmd_verify)

    s = sub.add_parser("show", help="pretty-print puzzle files")
    s.add_argument("files", nargs="+")
    s.set_defaults(func=cmd_show)

    n = sub.add_parser("news", help="fetch/inspect one day's cached news")
    n.add_argument("--date", required=True)
    n.add_argument("--force", action="store_true")
    n.set_defaults(func=cmd_news)

    c = sub.add_parser("compare", help="compare final and baseline summaries on the same days")
    c.add_argument("--final", default="runs/final/summary.json")
    c.add_argument("--baseline", default="runs/baseline/summary.json")
    c.set_defaults(func=cmd_compare)
    return p


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
