import copy
import json
from pathlib import Path

from crossword.candidates import _clean_candidate, _word_in_text
from crossword.creator import assign_depths, body_targets
from crossword.feedback import initial_playbook
from crossword.validation import (
    clue_contains_answer,
    dummy_plays,
    starter_check,
    validate_candidate,
    validate_core,
)

ROOT = Path(__file__).resolve().parent.parent


def sample():
    return json.loads((ROOT / "sample_puzzle.json").read_text(encoding="utf-8"))


def test_sample_puzzle_passes_starter_checker():
    assert starter_check(sample()) == []
    assert validate_core(sample()) == []


def test_clue_may_not_contain_answer_even_inside_word():
    assert clue_contains_answer("Surprise midnight release with 11 new songs", "ALBUM") is False
    assert clue_contains_answer("Surprise album release", "ALBUM") is True
    assert clue_contains_answer("A stack of albums", "ALBUM") is True
    assert clue_contains_answer("The start of a new era", "ART") is True
    assert clue_contains_answer("A two-minute preview", "TRAILER") is False


def test_starter_rejects_clue_containing_answer():
    p = sample()
    p["words"][0]["clue"] = "A trailer for a space drama"
    errs = starter_check(p)
    assert any("contains the answer" in e for e in errs)
    assert any("contains the answer" in e for e in validate_core(p))


def test_starter_rejects_wrong_source_date():
    p = sample()
    p["words"][0]["source"]["published_date"] = "2026-12-29"
    assert any("source is not from news_date" in e for e in starter_check(p))
    assert any("source is not from news_date" in e for e in validate_core(p))


def test_starter_rejects_duplicate_answer():
    p = sample()
    p["words"][1]["answer"] = p["words"][0]["answer"]
    assert any("duplicate answer" in e for e in starter_check(p))


def test_starter_rejects_bad_grid_dimensions():
    p = sample()
    p["grid"] = p["grid"][:8]
    p["plays"] = []
    assert any("9 strings of 9" in e for e in starter_check(p))


def test_starter_rejects_stray_disconnected_run():
    p = sample()
    row = list(p["grid"][0])
    row[3] = "Z"  # adds a lone letter; not a run (allowed) unless adjacent
    p["grid"][0] = "".join(row)
    # A lone letter is ignored by the checker's run count but breaks connectivity unless attached.
    p["plays"] = dummy_plays(p)
    assert "words are not all connected" in " ".join(starter_check(p))


def test_starter_rejects_unlisted_two_letter_run():
    p = sample()
    row = list(p["grid"][0])
    row[1] = "Q"
    row[2] = "Q"  # creates an unlisted two-letter across run
    p["grid"][0] = "".join(row)
    errs = starter_check(p)
    assert any("grid has" in e for e in errs)


def test_validate_candidate_accepts_good_candidate():
    article = {
        "beat": "sports",
        "title": "Last-ball wicket seals one-run win",
        "text": "A last-ball wicket sealed a one-run win for the visitors in a tense final over.",
    }
    cand = {
        "answer": "WICKET",
        "topic": "sports",
        "headline_clue": "It fell on the last ball to seal a one-run win",
        "body_clue": "What the final delivery took to clinch a tense one-run victory",
    }
    assert validate_candidate(cand, article) == []


def test_validate_candidate_rejects_leaky_or_ungrounded_candidates():
    article = {"beat": "sports", "title": "Last-ball wicket seals win", "text": "A last-ball wicket sealed a win."}
    bad = {
        "answer": "WICKET",
        "topic": "entertainment",
        "headline_clue": "A wicket that fell on the last ball",
        "body_clue": "Short",
    }
    errs = validate_candidate(bad, article)
    joined = " ".join(errs)
    assert "topic does not match" in joined
    assert "headline clue contains answer" in joined
    assert "body clue too short" in joined


def test_word_in_text_requires_whole_word():
    article = {"title": "Albums are back", "text": "The band released three albums."}
    assert _word_in_text("ALBUM", article) is False
    assert _word_in_text("BAND", article) is True


def test_clean_candidate_sets_in_headline_flag():
    article = {
        "id": "a1",
        "beat": "entertainment",
        "title": "Space drama trailer breaks viewing record",
        "text": "The two-minute trailer for the space drama broke a one-day viewing record on Monday.",
        "url": "https://example.com/x",
        "published_date": "2026-12-30",
    }
    raw = {
        "answer": "TRAILER",
        "familiarity": 5,
        "quality": 4,
        "headline_clue": "Two-minute preview that broke a one-day viewing record",
        "body_clue": "The promo for a space drama that drew record views on Monday",
        "evidence_headline": "Space drama trailer breaks viewing record",
        "evidence_body": "The two-minute trailer for the space drama broke a one-day viewing record on Monday.",
    }
    cand = _clean_candidate(raw, article, "entertainment")
    assert cand is not None
    assert cand["in_headline"] is True
    raw["answer"] = "RECORD"
    raw["headline_clue"] = "What the trailer broke"
    raw["body_clue"] = "What the promo broke on Monday"
    cand2 = _clean_candidate(raw, article, "entertainment")
    assert cand2 is not None and cand2["in_headline"] is True
    raw["answer"] = "MINUTE"
    raw["headline_clue"] = "Short span the preview ran before breaking a viewing record"
    raw["body_clue"] = "Length in time of the promo that drew record views"
    cand3 = _clean_candidate(raw, article, "entertainment")
    assert cand3 is not None and cand3["in_headline"] is False


def test_body_targets_rounding_and_depths_follow_class():
    pb = initial_playbook()
    pb["body_share"] = {"sports": 0.25, "entertainment": 0.5, "current_affairs": 0.75}
    pb["topic_quota"] = {"sports": 3, "entertainment": 3, "current_affairs": 2}
    bt = body_targets(pb)
    assert bt == {"sports": 1, "entertainment": 2, "current_affairs": 2}
    # 0.75 of a three-word beat is 2 body-only words, not all 3 (1.0 is the all-body step).
    pb["body_share"] = {"sports": 0.75, "entertainment": 0.75, "current_affairs": 0.75}
    assert body_targets(pb) == {"sports": 2, "entertainment": 2, "current_affairs": 2}
    pb["body_share"] = {"sports": 1.0, "entertainment": 0.0, "current_affairs": 0.5}
    assert body_targets(pb) == {"sports": 3, "entertainment": 0, "current_affairs": 1}
    placements = [
        {"answer": "A", "topic": "sports", "candidate": {"in_headline": True}},
        {"answer": "B", "topic": "sports", "candidate": {"in_headline": False}},
        {"answer": "C", "topic": "entertainment", "candidate": {"in_headline": True}},
    ]
    d = assign_depths(placements, pb)
    assert d == {"A": "headline", "B": "body", "C": "headline"}
