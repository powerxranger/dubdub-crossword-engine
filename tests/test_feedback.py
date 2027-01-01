import copy

import pytest

from crossword.config import BEATS, PERSONAS, TARGET_MAX, TARGET_MIN
from crossword.feedback import (
    SHARE_STEPS,
    _guard_guidance,
    _merge_guidance,
    controller_update,
    initial_playbook,
    render_improvement_log,
    update_playbook,
)

WORD_IDS = ["1D", "2D", "3A", "4D", "5D", "6D", "7A", "8A"]


def plays_with(sports, ent, ca, gave_up=None):
    gave_up = gave_up or {}
    return [
        {"persona": "sports_fan", "words_solved": sports, "gave_up": gave_up.get("sports_fan", False), "attempts": []},
        {"persona": "entertainment_fan", "words_solved": ent, "gave_up": gave_up.get("entertainment_fan", False), "attempts": []},
        {"persona": "current_affairs_fan", "words_solved": ca, "gave_up": gave_up.get("current_affairs_fan", False), "attempts": []},
    ]


def test_initial_playbook_is_sane():
    pb = initial_playbook()
    assert pb["version"] == 0
    assert sum(pb["topic_quota"].values()) == 8
    assert set(pb["topic_quota"]) == set(BEATS)
    assert all(1 <= v <= 4 for v in pb["topic_quota"].values())


def test_all_in_target_means_no_numeric_change():
    pb = initial_playbook()
    new, changes, diag = controller_update(pb, plays_with(6, 5, 6))
    assert changes == []
    assert new["topic_quota"] == pb["topic_quota"]
    assert new["body_share"] == pb["body_share"]
    assert new["familiarity_target"] == pb["familiarity_target"]
    assert all(diag["in_target"].values())


def test_under_target_only_gets_easier_knobs():
    pb = initial_playbook()
    new, changes, _ = controller_update(pb, plays_with(3, 5, 6))
    assert new["topic_quota"] == pb["topic_quota"]  # no over-target persona to take a slot from
    # own-beat answers become more familiar (easier)
    assert new["familiarity_target"]["sports"] > pb["familiarity_target"]["sports"]
    # non-sports beats get fewer body clues (easier for the sports fan)
    assert new["body_share"]["entertainment"] <= pb["body_share"]["entertainment"]
    assert new["body_share"]["current_affairs"] <= pb["body_share"]["current_affairs"]
    # every change is logged with a reason
    assert changes and all(c["reason"] and c["knob"] for c in changes)


def test_over_target_only_gets_harder_knobs():
    pb = initial_playbook()
    new, changes, _ = controller_update(pb, plays_with(8, 8, 8))
    assert new["topic_quota"] == pb["topic_quota"]
    for beat in BEATS:
        assert new["body_share"][beat] >= pb["body_share"][beat]
        assert new["familiarity_target"][beat] <= pb["familiarity_target"][beat]
    assert new["body_share"]["sports"] == 0.5
    assert changes


def test_low_and_high_shift_one_word_slot_between_their_beats():
    pb = initial_playbook()
    new, changes, _ = controller_update(pb, plays_with(2, 8, 5))
    # entertainment was too easy for its fan -> one slot moves to under-target sports
    assert new["topic_quota"] == {"sports": 4, "entertainment": 2, "current_affairs": 2}
    assert sum(new["topic_quota"].values()) == 8
    quota_changes = [c for c in changes if c["knob"] == "topic_quota"]
    assert len(quota_changes) == 1
    assert "entertainment" in quota_changes[0]["detail"] and "sports" in quota_changes[0]["detail"]


def test_quota_bounds_hold_under_repeated_pressure():
    pb = initial_playbook()
    new, changes, _ = controller_update(pb, plays_with(0, 8, 5))
    assert all(1 <= v <= 4 for v in new["topic_quota"].values())
    assert sum(new["topic_quota"].values()) == 8
    # cannot go above 4: sports at 4 stays, so no quota transfer should happen
    pb2 = copy.deepcopy(new)
    new2, changes2, _ = controller_update(pb2, plays_with(0, 8, 5))
    assert new2["topic_quota"]["sports"] <= 4
    assert sum(new2["topic_quota"].values()) == 8


def test_shares_and_familiarity_stay_in_bounds_over_many_rounds():
    pb = initial_playbook()
    for i in range(25):
        score = (8, 0, 8) if i % 2 == 0 else (0, 8, 0)
        pb, _, _ = controller_update(pb, plays_with(*score))
        for beat in BEATS:
            assert pb["body_share"][beat] in SHARE_STEPS
            assert 1 <= pb["familiarity_target"][beat] <= 5
            assert 1 <= pb["topic_quota"][beat] <= 4
        assert sum(pb["topic_quota"].values()) == 8


def test_merge_guidance_dedupes_and_caps_at_eight():
    existing = [f"rule {i}" for i in range(7)]
    merged, added, removed = _merge_guidance(existing, ["rule 7", "rule 7", "rule 8", "rule 9"], ["rule 0"])
    assert "rule 0" in removed
    assert "rule 1" in removed  # oldest kept rule is dropped to make room
    assert added == ["rule 7", "rule 8", "rule 9"]
    assert len(merged) == 8
    assert merged == ["rule 2", "rule 3", "rule 4", "rule 5", "rule 6", "rule 7", "rule 8", "rule 9"]


def test_guard_guidance_never_cuts_a_rule_mid_word():
    long_rule = " ".join(["word"] * 100)
    guarded = _guard_guidance(long_rule)
    assert len(guarded) <= 240
    assert guarded.endswith(".")
    assert all(part == "word" for part in guarded.rstrip(".").split(" "))
    two_sentences = "First sentence is fine. " + "Second sentence " * 30
    guarded2 = _guard_guidance(two_sentences)
    assert guarded2 == "First sentence is fine."
    short = "Keep clues specific and fair."
    assert _guard_guidance(short) == short


class FakeCoach:
    def __init__(self, payload):
        self.payload = payload
        self.calls = 0

    def generate_json(self, *args, **kwargs):
        self.calls += 1
        return self.payload


def sample_puzzle():
    words = []
    topics = {
        "1D": "entertainment", "2D": "sports", "3A": "entertainment", "4D": "current_affairs",
        "5D": "sports", "6D": "current_affairs", "7A": "entertainment", "8A": "entertainment",
    }
    answers = {
        "1D": "TRAILER", "2D": "WICKET", "3A": "ALBUM", "4D": "BUDGET",
        "5D": "MEDAL", "6D": "MERGER", "7A": "ACTOR", "8A": "SINGER",
    }
    for wid in WORD_IDS:
        words.append(
            {
                "id": wid,
                "direction": "across" if wid.endswith("A") else "down",
                "row": 1,
                "col": 1,
                "answer": answers[wid],
                "clue": "A clue that does not give anything away",
                "topic": topics[wid],
                "source": {"title": "t", "url": "https://example.com/x", "published_date": "2026-12-24"},
            }
        )
    return {"puzzle_id": "round-1", "news_date": "2026-12-24", "grid": ["#" * 9] * 9, "words": words, "plays": []}


def make_play(persona, solved_ids, wrong_ids):
    attempts = [{"word": w, "guess": sample_puzzle()["words"][WORD_IDS.index(w)]["answer"]} for w in solved_ids]
    attempts += [{"word": w, "guess": ""} for w in wrong_ids]
    return {"persona": persona, "attempts": attempts, "gave_up": False, "words_solved": len(solved_ids)}


def test_update_playbook_merges_coach_guidance_and_versions():
    pb = initial_playbook()
    pb["clue_guidance"] = ["Keep clues short."]
    puzzle = sample_puzzle()
    plays = [
        make_play("sports_fan", ["2D", "5D", "7A", "8A", "3A"], ["4D", "6D"]),  # 5 solves -> in target
        make_play("entertainment_fan", ["1D", "3A", "7A", "8A", "2D", "5D", "4D"], ["6D"]),  # 7 -> over
        make_play("current_affairs_fan", ["4D", "6D", "1D", "2D", "3A"], ["5D", "7A", "8A"]),  # 5 -> in target
    ]
    traces = {p["persona"]: [] for p in plays}
    depths = {a: "headline" for a in ["TRAILER", "WICKET", "ALBUM", "BUDGET", "MEDAL", "MERGER", "ACTOR", "SINGER"]}
    coach = FakeCoach(
        {
            "summary": "Entertainment fan found it easy.",
            "persona_notes": {"entertainment_fan": "Solved almost everything."},
            "guidance_add": ["Avoid clues that name two possible answers in the same headline."],
            "guidance_drop": [],
        }
    )
    new_pb, entry = update_playbook(pb, puzzle, plays, traces, depths, coach)
    assert coach.calls == 1
    assert new_pb["version"] == 1
    assert entry["playbook_before"] == 0 and entry["playbook_after"] == 1
    assert entry["scores"] == {"sports_fan": 5, "entertainment_fan": 7, "current_affairs_fan": 5}
    assert entry["in_target"] == {"sports_fan": True, "entertainment_fan": False, "current_affairs_fan": True}
    assert new_pb["clue_guidance"] == [
        "Keep clues short.",
        "Avoid clues that name two possible answers in the same headline.",
    ]
    assert entry["guidance_changes"]["added"] == ["Avoid clues that name two possible answers in the same headline."]
    # entertainment over target -> its own-beat familiarity comes down (harder)
    assert new_pb["familiarity_target"]["entertainment"] < pb["familiarity_target"]["entertainment"]
    log = render_improvement_log([entry], meta={"creator_model": "m"})
    assert "Round 1" in log and "entertainment_fan" in log and "guidance added" in log


def test_update_playbook_handles_coach_failure():
    class BrokenCoach:
        def generate_json(self, *args, **kwargs):
            raise RuntimeError("boom")

    pb = initial_playbook()
    puzzle = sample_puzzle()
    plays = [
        make_play("sports_fan", ["2D", "5D", "7A", "8A", "3A"], ["4D", "6D"]),
        make_play("entertainment_fan", ["1D", "3A", "7A", "8A", "2D", "5D", "4D"], ["6D"]),
        make_play("current_affairs_fan", ["4D", "6D", "1D", "2D", "3A"], ["5D", "7A", "8A"]),
    ]
    traces = {p["persona"]: [] for p in plays}
    depths = {w["answer"]: "headline" for w in puzzle["words"]}
    new_pb, entry = update_playbook(pb, puzzle, plays, traces, depths, BrokenCoach())
    assert new_pb["version"] == 1
    assert "Coach unavailable" in entry["coach"]["summary"]
    # deterministic controller still did its job: entertainment target went down
    assert new_pb["familiarity_target"]["entertainment"] < pb["familiarity_target"]["entertainment"]
