"""Offline smoke test: checks the reviewer-visible artifacts without calling any API.

Usage: python scripts/smoke.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from check_puzzle import check as starter_check  # noqa: E402

PERSONAS = {"sports_fan", "entertainment_fan", "current_affairs_fan"}
TARGET = (5, 6)


def fail(msg: str, errors: list[str]) -> None:
    errors.append(msg)
    print(f"  FAIL {msg}")


def main() -> int:
    errors: list[str] = []
    print("1. Final puzzle files + starter checker")
    for i in (1, 2, 3):
        p = ROOT / "output" / f"final-{i}.json"
        if not p.exists():
            fail(f"missing {p.relative_to(ROOT)}", errors)
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        errs = starter_check(data)
        if errs:
            fail(f"{p.name}: {errs}", errors)
        else:
            print(f"  PASS {p.name}")
        if data.get("puzzle_id") != f"final-{i}":
            fail(f"{p.name}: puzzle_id is {data.get('puzzle_id')!r}", errors)
        if len(data.get("words", [])) != 8:
            fail(f"{p.name}: expected 8 words, got {len(data.get('words', []))}", errors)
        plays = data.get("plays", [])
        if {x.get("persona") for x in plays} != PERSONAS:
            fail(f"{p.name}: plays must cover the three personas", errors)
        for play in plays:
            words = {w["id"]: w["answer"] for w in data["words"]}
            solved = {a["word"] for a in play["attempts"] if a["guess"] == words.get(a["word"])}
            if play.get("words_solved") != len(solved):
                fail(f"{p.name}/{play.get('persona')}: words_solved mismatch", errors)

    print("2. Training artifacts")
    log = ROOT / "runs" / "demo" / "improvement_log.md"
    if not log.exists():
        fail("missing runs/demo/improvement_log.md", errors)
    else:
        text = log.read_text(encoding="utf-8")
        for rnd in range(1, 6):
            if f"## Round {rnd} -" not in text:
                fail(f"improvement log has no entry for round {rnd}", errors)
        if "### What the creator changed" not in text:
            fail("improvement log has no change sections", errors)
        print("  PASS improvement_log.md has 5 round entries")
    for i in range(1, 6):
        rp = ROOT / "runs" / "demo" / "rounds" / f"round-{i}.json"
        if not rp.exists():
            fail(f"missing runs/demo/rounds/round-{i}.json", errors)
            continue
        data = json.loads(rp.read_text(encoding="utf-8"))
        errs = starter_check(data)
        if errs:
            fail(f"round-{i}.json: {errs}", errors)
        else:
            print(f"  PASS round-{i}.json")
    pb_final = ROOT / "runs" / "demo" / "playbooks" / "playbook.final.json"
    if pb_final.exists():
        pb = json.loads(pb_final.read_text(encoding="utf-8"))
        if sum(pb.get("topic_quota", {}).values()) != 8:
            fail("final playbook topic_quota does not sum to 8", errors)
        else:
            print(f"  PASS final playbook v{pb.get('version')}")
    else:
        fail("missing playbook.final.json", errors)

    print("3. Submission documents and data")
    for rel in ("output/improvement_log.md", "output/one-page.pdf", "docs/one-page.md", "README.md"):
        p = ROOT / rel
        if not p.exists() or p.stat().st_size < 200:
            fail(f"missing or empty {rel}", errors)
        else:
            print(f"  PASS {rel}")
    pdf = ROOT / "output" / "one-page.pdf"
    if pdf.exists() and not pdf.read_bytes().startswith(b"%PDF-"):
        fail("output/one-page.pdf is not a PDF", errors)
    news_dates = ["2026-12-25", "2026-12-26", "2026-12-27", "2026-12-28", "2026-12-29",
                  "2026-12-30", "2026-12-31", "2027-01-01"]
    for d in news_dates:
        if not (ROOT / "data" / "news" / f"{d}.json").exists():
            fail(f"missing cached news for {d}", errors)
    print(f"  PASS news cache has {len(news_dates)} days")
    cache_files = list((ROOT / "data" / "llm_cache").glob("*.json")) if (ROOT / "data" / "llm_cache").exists() else []
    if len(cache_files) < 100:
        fail("LLM replay cache looks incomplete", errors)
    else:
        print(f"  PASS LLM replay cache files: {len(cache_files)}")

    print("4. Baseline and comparison artifacts")
    for rel in ("runs/baseline/summary.json", "runs/final/summary.json", "runs/final/baseline_comparison.json"):
        p = ROOT / rel
        if not p.exists():
            fail(f"missing {rel}", errors)
        else:
            print(f"  PASS {rel}")

    if errors:
        print(f"\nSMOKE FAILED ({len(errors)} problem(s))")
        return 1
    print("\nSMOKE PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
