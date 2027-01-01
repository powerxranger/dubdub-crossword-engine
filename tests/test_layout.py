import pytest

from crossword.layout import (
    LayoutError,
    build_puzzle,
    connected,
    extract_runs,
    grid_to_strings,
    runs_match,
    solve_layout,
    empty_grid,
)
from crossword.validation import dummy_plays, starter_check, validate_core


def make_pool():
    words = {
        "sports": ["WICKET", "MEDAL", "MATCH", "SCORE", "COACH", "RALLY", "SPRINT", "BOXING",
                   "TENNIS", "LEAGUE", "STADIUM", "TROPHY", "PITCH", "GOAL"],
        "entertainment": ["ALBUM", "ACTOR", "SINGER", "TRAILER", "CINEMA", "CONCERT", "FILM",
                          "SCREEN", "AWARD", "STAGE", "DRAMA", "MUSIC", "OPERA", "COMIC"],
        "current_affairs": ["BUDGET", "MERGER", "MARKET", "TRADE", "VOTE", "TAX", "SUMMIT",
                            "REFORM", "BANK", "COURT", "POLICY", "ENERGY", "BILL", "DEAL"],
    }
    cands = []
    for topic, ws in words.items():
        for i, w in enumerate(ws):
            cands.append(
                {
                    "answer": w,
                    "topic": topic,
                    "quality": 4,
                    "familiarity": 3,
                    # alternate classes so both headline and body pools are populated
                    "in_headline": i % 2 == 0,
                    "source": {"title": "t", "url": "https://example.com/a", "published_date": "2026-12-24"},
                }
            )
    return cands


QUOTA = {"sports": 3, "entertainment": 3, "current_affairs": 2}
BODY_TARGETS = {"sports": 1, "entertainment": 2, "current_affairs": 1}


def build_valid_layout(**kwargs):
    cands = make_pool()
    prio = {c["answer"]: 1.0 for c in cands}
    return solve_layout(cands, QUOTA, prio, body_targets=BODY_TARGETS, seed=1, max_solutions=6, node_limit=30000, time_limit=10)


def test_solver_produces_starter_valid_puzzle():
    layout = build_valid_layout()
    grid = layout["grid"]
    assert len(grid) == 9 and all(len(r) == 9 for r in grid)
    assert len(layout["placements"]) == 8
    clues = {p["answer"]: "A fair clue about something in the news" for p in layout["placements"]}
    puzzle = build_puzzle(layout, clues, puzzle_id="test-1", news_date="2026-12-24")
    assert validate_core(puzzle) == []
    puzzle["plays"] = dummy_plays(puzzle)
    assert starter_check(puzzle) == []


def test_solver_respects_topic_and_class_quotas():
    layout = build_valid_layout()
    placements = layout["placements"]
    assert len(placements) == 8
    topics = {}
    bodies = {}
    for p in placements:
        topics[p["topic"]] = topics.get(p["topic"], 0) + 1
        if not p["candidate"]["in_headline"]:
            bodies[p["topic"]] = bodies.get(p["topic"], 0) + 1
    assert topics == QUOTA
    assert bodies == BODY_TARGETS
    assert len({p["answer"] for p in placements}) == 8


def test_layout_is_connected_and_has_no_stray_runs():
    layout = build_valid_layout()
    grid = [[None if ch == "#" else ch for ch in row] for row in layout["grid"]]
    assert connected(grid)
    runs = extract_runs(grid)
    assert len(runs) == 8
    assert all(len(r[3]) >= 3 for r in runs)
    placed = []
    for p in layout["placements"]:
        from crossword.layout import Placement

        placed.append(Placement(p["answer"], p["topic"], p["direction"], p["row"], p["col"]))
    assert runs_match(placed, grid)


def test_solver_is_deterministic_for_same_seed():
    a = build_valid_layout()
    b = build_valid_layout()
    assert a["grid"] == b["grid"]
    assert [(p["answer"], p["direction"], p["row"], p["col"]) for p in a["placements"]] == [
        (p["answer"], p["direction"], p["row"], p["col"]) for p in b["placements"]
    ]


def test_too_small_pool_raises_layout_error():
    cands = make_pool()[:5]
    with pytest.raises(LayoutError):
        solve_layout(cands, QUOTA, body_targets=None)


def test_class_shortage_raises_layout_error():
    cands = make_pool()
    for c in cands:
        if c["topic"] == "sports":
            c["in_headline"] = True  # no body-only sports words available
    with pytest.raises(LayoutError, match="body candidates"):
        solve_layout(cands, QUOTA, body_targets=BODY_TARGETS)


def test_quota_must_sum_to_eight():
    with pytest.raises(LayoutError):
        solve_layout(make_pool(), {"sports": 3, "entertainment": 3, "current_affairs": 3})


def test_extract_runs_ignores_lone_letters_but_catches_pairs():
    g = empty_grid()
    g[0][0] = "A"
    g[4][4] = "T"
    assert extract_runs(g) == []
    g[4][5] = "O"
    runs = extract_runs(g)
    assert runs == [("across", 4, 4, "TO")]


def test_connected_detects_islands():
    g = empty_grid()
    g[0][0] = "A"
    g[5][5] = "B"
    assert not connected(g)
    g[0][1] = "B"
    assert not connected(g)  # the island at (5,5) is still separate
    g[5][5] = None
    assert connected(g)


def test_relaxed_classes_require_at_least_the_body_targets():
    cands = make_pool()
    prio = {c["answer"]: 1.0 for c in cands}
    layout = solve_layout(
        cands, QUOTA, prio, body_targets=BODY_TARGETS, relaxed_classes=True,
        seed=0, max_solutions=4, node_limit=30000, time_limit=10,
    )
    body_counts = {}
    head_counts = {}
    for p in layout["placements"]:
        bucket = head_counts if p["candidate"]["in_headline"] else body_counts
        bucket[p["topic"]] = bucket.get(p["topic"], 0) + 1
    for beat in QUOTA:
        assert body_counts.get(beat, 0) >= BODY_TARGETS[beat]
        assert head_counts.get(beat, 0) <= QUOTA[beat] - BODY_TARGETS[beat]
    assert sum(body_counts.values()) + sum(head_counts.values()) == 8


def test_numbering_uses_standard_crossword_rules():
    layout = build_valid_layout()
    clues = {p["answer"]: "A fair clue about something in the news" for p in layout["placements"]}
    puzzle = build_puzzle(layout, clues, puzzle_id="test-1", news_date="2026-12-24")
    ids = [w["id"] for w in puzzle["words"]]
    assert len(ids) == len(set(ids)) == 8
    assert all(i[:-1].isdigit() and i[-1] in "AD" for i in ids)
    # sorted by number then across before down
    ordered = sorted(ids, key=lambda i: (int(i[:-1]), 0 if i.endswith("A") else 1))
    assert ids == ordered
