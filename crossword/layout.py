"""Exact 9x9 crossword layout solver.

Rules enforced (identical to the starter checker):
  * 9x9 grid, letters A-Z or '#'
  * exactly eight maximal runs, each a placed word of length 3..9
  * no accidental one-letter runs or collinear joins
  * every letter cell belongs to one connected component

Search is a backtracking DFS. Every new word must cross the existing component.
Without loss of generality the first word starts at (0, 0) going across: take any
valid layout, crop it to its bounding box and, if needed, transpose it.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from typing import Iterable

from .config import GRID_SIZE, TOTAL_WORDS

N = GRID_SIZE
DIRS = {"across": (0, 1), "down": (1, 0)}


class LayoutError(RuntimeError):
    pass


@dataclass
class Placement:
    answer: str
    topic: str
    direction: str
    row: int
    col: int
    candidate: dict = field(repr=False, default_factory=dict)


def empty_grid() -> list[list[str | None]]:
    return [[None] * N for _ in range(N)]


def grid_to_strings(grid: list[list[str | None]]) -> list[str]:
    return ["".join(ch if ch is not None else "#" for ch in row) for row in grid]


def extract_runs(grid: list[list[str | None]]) -> list[tuple[str, int, int, str]]:
    """All maximal runs (>=1 letter) in standard orientation order."""
    runs: list[tuple[str, int, int, str]] = []
    for r in range(N):
        for c in range(N):
            if grid[r][c] is None:
                continue
            if c == 0 or grid[r][c - 1] is None:
                word, cc = "", c
                while cc < N and grid[r][cc] is not None:
                    word += grid[r][cc]
                    cc += 1
                # A lone letter (length 1) is not a run in the starter checker: every
                # run it counts has at least two cells. Unchecked letters are allowed.
                if len(word) >= 2:
                    runs.append(("across", r, c, word))
            if r == 0 or grid[r - 1][c] is None:
                word, rr = "", r
                while rr < N and grid[rr][c] is not None:
                    word += grid[rr][c]
                    rr += 1
                if len(word) >= 2:
                    runs.append(("down", r, c, word))
    return runs


def runs_match(placements: Iterable[Placement], grid: list[list[str | None]]) -> bool:
    expected = {(p.direction, p.row, p.col, p.answer): 1 for p in placements}
    actual: dict[tuple[str, int, int, str], int] = {}
    for run in extract_runs(grid):
        actual[run] = actual.get(run, 0) + 1
    return len(expected) == len(list(placements)) == len(actual) and expected == actual


def connected(grid: list[list[str | None]]) -> bool:
    cells = {(r, c) for r in range(N) for c in range(N) if grid[r][c] is not None}
    if not cells:
        return False
    start = next(iter(cells))
    seen: set[tuple[int, int]] = set()
    todo = [start]
    while todo:
        r, c = todo.pop()
        if (r, c) in seen or (r, c) not in cells:
            continue
        seen.add((r, c))
        todo.extend(((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)))
    return seen == cells


def number_grid(grid: list[list[str | None]]) -> dict[tuple[str, int, int], str]:
    """Standard crossword numbering matching check_puzzle.py."""
    numbers: dict[tuple[str, int, int], str] = {}
    n = 0
    for r in range(N):
        for c in range(N):
            if grid[r][c] is None:
                continue
            starts_across = (c == 0 or grid[r][c - 1] is None) and c + 1 < N and grid[r][c + 1] is not None
            starts_down = (r == 0 or grid[r - 1][c] is None) and r + 1 < N and grid[r + 1][c] is not None
            if starts_across or starts_down:
                n += 1
                if starts_across:
                    numbers[("across", r, c)] = f"{n}A"
                if starts_down:
                    numbers[("down", r, c)] = f"{n}D"
    return numbers


def _in_bounds(r: int, c: int) -> bool:
    return 0 <= r < N and 0 <= c < N


def _place(grid: list[list[str | None]], word: str, direction: str, r: int, c: int) -> bool:
    dr, dc = DIRS[direction]
    length = len(word)
    # Word must be maximal in its own direction: cells before/after must be empty.
    if _in_bounds(r - dr, c - dc) and grid[r - dr][c - dc] is not None:
        return False
    er, ec = r + dr * length, c + dc * length
    if _in_bounds(er, ec) and grid[er][ec] is not None:
        return False
    overlaps = 0
    for k, ch in enumerate(word):
        rr, cc = r + dr * k, c + dc * k
        cur = grid[rr][cc]
        if cur is not None:
            if cur != ch:
                return False
            overlaps += 1
    return overlaps > 0


def _set(grid: list[list[str | None]], word: str, direction: str, r: int, c: int) -> None:
    dr, dc = DIRS[direction]
    for k, ch in enumerate(word):
        grid[r + dr * k][c + dc * k] = ch


def _candidate_placements(
    grid: list[list[str | None]], word: str, placed: list[Placement]
) -> list[tuple[str, int, int]]:
    """All valid crossing placements for `word` against the current component."""
    out: dict[tuple[str, int, int], None] = {}
    length = len(word)
    for p in placed:
        dr, dc = DIRS[p.direction]
        # Try crossing at every cell of existing word where the new word has the same letter.
        for k in range(len(p.answer)):
            pr, pc = p.row + dr * k, p.col + dc * k
            ch = grid[pr][pc]
            # positions of ch in new word
            start = 0
            while True:
                i = word.find(ch, start)
                if i == -1:
                    break
                start = i + 1
                if p.direction == "across":
                    # new word goes down through (pr, pc)
                    nr, nc = pr - i, pc
                    ndir = "down"
                else:
                    nr, nc = pr, pc - i
                    ndir = "across"
                if not (0 <= nr < N and 0 <= nc < N):
                    continue
                ddr, ddc = DIRS[ndir]
                if nr + ddr * (length - 1) >= N or nc + ddc * (length - 1) >= N:
                    continue
                if (ndir, nr, nc) in out:
                    continue
                if _place(grid, word, ndir, nr, nc):
                    out[(ndir, nr, nc)] = None
    return list(out.keys())


def solve_layout(
    candidates: list[dict],
    quota: dict[str, int],
    priorities: dict[str, float] | None = None,
    *,
    body_targets: dict[str, int] | None = None,
    relaxed_classes: bool = False,
    seed: int = 0,
    max_solutions: int = 8,
    node_limit: int = 40000,
    time_limit: float = 20.0,
) -> dict:
    """Return the best valid layout found, or raise LayoutError.

    candidates: dicts with at least answer, topic, and optionally quality/familiarity.
    priorities: answer -> score (higher is better).
    body_targets: optional per-beat count of selected words whose answer is NOT in the
        article headline (``in_headline`` false). By default exactly that many body-only
        words and quota-body_targets headline words are selected per beat. With
        ``relaxed_classes`` the body-target is a minimum: extra body-only words may fill
        headline slots (used only as a fallback when an exact mix cannot be packed).
    """
    # Unique answers, legal length, allowed topics, sorted deterministically.
    by_answer: dict[str, dict] = {}
    for c in candidates:
        ans = (c.get("answer") or "").strip().upper()
        if not (3 <= len(ans) <= N) or not ans.isalpha() or not ans.isascii():
            continue
        if c.get("topic") not in quota or quota[c.get("topic", "")] <= 0:
            continue
        if ans not in by_answer or (c.get("quality", 0) > by_answer[ans].get("quality", 0)):
            by_answer[ans] = {**c, "answer": ans}
    pool = list(by_answer.values())
    if len(pool) < TOTAL_WORDS:
        raise LayoutError(f"only {len(pool)} usable candidates for {TOTAL_WORDS} slots")
    for topic, need in quota.items():
        have = sum(1 for c in pool if c["topic"] == topic)
        if have < need:
            raise LayoutError(f"not enough candidates for {topic}: need {need}, have {have}")
    if sum(quota.values()) != TOTAL_WORDS:
        raise LayoutError(f"quota must sum to {TOTAL_WORDS}, got {quota}")

    def klass(c: dict) -> str:
        return "headline" if c.get("in_headline") else "body"

    class_targets: dict[str, dict[str, int]] | None = None
    class_caps: dict[str, dict[str, int]] | None = None
    if body_targets is not None:
        class_targets = {}
        class_caps = {}
        for t, total in quota.items():
            body_need = int(body_targets.get(t, 0))
            head_need = int(total) - body_need
            if body_need < 0 or head_need < 0:
                raise LayoutError(f"invalid body_targets for {t}: {body_need} of {total}")
            class_targets[t] = {"headline": head_need, "body": body_need}
            # Exact mode caps both classes; relaxed mode lets body-only words take extra slots.
            class_caps[t] = {"headline": head_need, "body": int(total) if relaxed_classes else body_need}
            for cls, need in (("headline", head_need), ("body", body_need)):
                have = sum(1 for c in pool if c["topic"] == t and klass(c) == cls)
                if have < need:
                    raise LayoutError(
                        f"not enough {cls} candidates for {t}: need {need}, have {have} "
                        f"(body_targets={body_targets})"
                    )

    prio = priorities or {}
    rng = random.Random(seed)

    def priority(c: dict) -> float:
        base = float(prio.get(c["answer"], 0.0))
        q = float(c.get("quality", 3) or 3)
        return base + 0.15 * q

    # Sort pool by priority so early roots/options are strong. Add tiny deterministic tie-break.
    pool.sort(key=lambda c: (-priority(c), rng.random() if seed else 0, c["answer"]))

    grid = empty_grid()
    placed: list[Placement] = []
    counts = {t: 0 for t in quota}
    class_counts = {t: {"headline": 0, "body": 0} for t in quota}
    used: set[str] = set()
    solutions: dict[tuple, tuple[list[Placement], list[str], float]] = {}
    nodes = 0
    deadline = time.monotonic() + time_limit
    stop = False

    def allowed(c: dict) -> bool:
        t = c["topic"]
        if counts[t] >= quota[t]:
            return False
        if class_caps is not None and class_counts[t][klass(c)] >= class_caps[t][klass(c)]:
            return False
        return True

    def remaining_feasible() -> bool:
        for t, need in quota.items():
            if counts[t] > need:
                return False
            remaining_slots = need - counts[t]
            if remaining_slots <= 0:
                continue
            unused = [c for c in pool if c["topic"] == t and c["answer"] not in used]
            if len(unused) < remaining_slots:
                return False
            if class_targets is not None:
                if relaxed_classes:
                    body_deficit = class_targets[t]["body"] - class_counts[t]["body"]
                    if body_deficit > 0 and sum(1 for c in unused if klass(c) == "body") < body_deficit:
                        return False
                else:
                    for cls, cls_need in class_targets[t].items():
                        deficit = cls_need - class_counts[t][cls]
                        if deficit > 0 and sum(1 for c in unused if klass(c) == cls) < deficit:
                            return False
        return True

    def snapshot_key() -> tuple:
        return tuple(sorted((p.answer, p.direction, p.row, p.col) for p in placed))

    def record_solution() -> None:
        key = snapshot_key()
        if key in solutions:
            return
        score = sum(priority(p.candidate) for p in placed)
        # Prefer layouts with more crossings only as a tiny tiebreaker (more revealed letters).
        cells = sum(len(p.answer) for p in placed)
        letters = sum(1 for r in range(N) for c in range(N) if grid[r][c] is not None)
        crossings = cells - letters
        score += 0.05 * crossings
        solutions[key] = (
            [Placement(p.answer, p.topic, p.direction, p.row, p.col, p.candidate) for p in placed],
            grid_to_strings(grid),
            round(score, 4),
        )

    def dfs() -> None:
        nonlocal nodes, stop
        if stop or len(placed) == TOTAL_WORDS:
            if class_targets is None:
                classes_ok = True
            elif relaxed_classes:
                classes_ok = all(class_counts[t]["body"] >= class_targets[t]["body"] for t in quota)
            else:
                classes_ok = all(class_counts[t] == class_targets[t] for t in quota)
            if (
                len(placed) == TOTAL_WORDS
                and all(counts[t] == quota[t] for t in quota)
                and classes_ok
                and connected(grid)
                and runs_match(placed, grid)
            ):
                record_solution()
            return
        if nodes >= node_limit or time.monotonic() > deadline or len(solutions) >= max_solutions:
            stop = True
            return
        if not remaining_feasible():
            return

        # Build options: each unused candidate that can be placed, with its valid placements.
        options: list[tuple[int, float, str, list[tuple[str, int, int]]]] = []
        for c in pool:
            ans = c["answer"]
            if ans in used or not allowed(c):
                continue
            pls = _candidate_placements(grid, ans, placed)
            if not pls:
                continue
            options.append((len(pls), -priority(c), ans, pls))
        # Most constrained word first; high priority and a seeded shuffle break ties.
        options.sort(key=lambda o: (o[0], o[1], rng.random() if seed else 0.0, o[2]))

        for _, _, ans, pls in options:
            c = by_answer[ans]
            # Seeded shuffle of placement order adds layout diversity across restarts.
            if seed:
                pls = list(pls)
                rng.shuffle(pls)
            for direction, r, col in pls:
                if stop:
                    return
                nodes += 1
                if nodes > node_limit or time.monotonic() > deadline:
                    stop = True
                    return
                saved = [row[:] for row in grid]
                _set(grid, ans, direction, r, col)
                p = Placement(ans, c["topic"], direction, r, col, c)
                placed.append(p)
                used.add(ans)
                counts[c["topic"]] += 1
                class_counts[c["topic"]][klass(c)] += 1
                if runs_match(placed, grid):
                    dfs()
                class_counts[c["topic"]][klass(c)] -= 1
                counts[c["topic"]] -= 1
                used.remove(ans)
                placed.pop()
                for rr in range(N):
                    grid[rr] = saved[rr]
                if len(solutions) >= max_solutions:
                    stop = True
                    return
            if stop:
                return

    # Try roots in priority order. Root is always across at (0, 0).
    roots = [c for c in pool if quota.get(c["topic"], 0) > 0 and allowed(c)]
    for root in roots:
        if len(solutions) >= max_solutions or nodes >= node_limit or time.monotonic() > deadline:
            break
        ans = root["answer"]
        _set(grid, ans, "across", 0, 0)
        p = Placement(ans, root["topic"], "across", 0, 0, root)
        placed.append(p)
        used.add(ans)
        counts[root["topic"]] += 1
        class_counts[root["topic"]][klass(root)] += 1
        if runs_match(placed, grid):
            dfs()
        class_counts[root["topic"]][klass(root)] -= 1
        counts[root["topic"]] -= 1
        used.remove(ans)
        placed.pop()
        for rr in range(N):
            grid[rr] = [None] * N

    if not solutions:
        raise LayoutError(
            f"no valid {TOTAL_WORDS}-word layout found from {len(pool)} candidates "
            f"(nodes={nodes}, quota={quota})"
        )

    best_key = max(solutions, key=lambda k: (solutions[k][2], k))
    best_placed, best_grid, best_score = solutions[best_key]
    return {
        "grid": best_grid,
        "placements": [
            {
                "answer": p.answer,
                "topic": p.topic,
                "direction": p.direction,
                "row": p.row,
                "col": p.col,
                "candidate": p.candidate,
            }
            for p in best_placed
        ],
        "score": best_score,
        "nodes": nodes,
        "solutions_found": len(solutions),
    }


def build_puzzle(
    layout: dict,
    clues: dict[str, str],
    *,
    puzzle_id: str,
    news_date: str,
) -> dict:
    """Turn a layout + clue map into the starter puzzle format (without plays)."""
    grid_strings = layout["grid"]
    grid = [[None if ch == "#" else ch for ch in row] for row in grid_strings]
    numbers = number_grid(grid)
    words = []
    ordered = sorted(
        layout["placements"],
        key=lambda p: (
            int(numbers[(p["direction"], p["row"], p["col"])][:-1]),
            0 if p["direction"] == "across" else 1,
        ),
    )
    for p in ordered:
        wid = numbers[(p["direction"], p["row"], p["col"])]
        cand = p["candidate"]
        src = cand["source"]
        words.append(
            {
                "id": wid,
                "direction": p["direction"],
                "row": p["row"] + 1,
                "col": p["col"] + 1,
                "answer": p["answer"],
                "clue": clues[p["answer"]],
                "topic": p["topic"],
                "source": {
                    "title": src["title"],
                    "url": src["url"],
                    "published_date": src["published_date"],
                },
            }
        )
    return {
        "puzzle_id": puzzle_id,
        "news_date": news_date,
        "grid": grid_strings,
        "words": words,
        "plays": [],
    }
