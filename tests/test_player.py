import json
from pathlib import Path

from crossword.player import play_puzzle


def sample_puzzle():
    root = Path(__file__).resolve().parent.parent
    p = json.loads((root / "sample_puzzle.json").read_text(encoding="utf-8"))
    p["plays"] = []
    return p


class ScriptedLLM:
    """Returns queued responses and records prompts; raises if the queue runs dry."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.prompts = []

    def generate_json(self, prompt, system=None, **kwargs):
        self.prompts.append(prompt)
        if not self.responses:
            raise AssertionError("player asked for more turns than the script provides")
        return self.responses.pop(0)


def response(word, guess, confidence=80, reason="test"):
    return {"word": word, "guess": guess, "confidence": confidence, "reason": reason}


# sample puzzle: 1D TRAILER, 2D WICKET, 3A ALBUM, 4D BUDGET, 5D MEDAL, 6D MERGER, 7A ACTOR, 8A SINGER
NEWS_DAY = {"date": "2026-12-30", "articles": []}


def test_sports_fan_gives_up_after_three_consecutive_misses():
    script = [
        # sports_fan
        response("2D", "WICKET"),
        response("5D", "MEDAL"),
        response("1D", "TRAILER"),   # solve resets the streak (even if not own beat)
        response("3A", "WRONG"),     # miss 1
        response("4D", ""),          # miss 2 (blank)
        response("6D", "WRONGG"),    # miss 3 -> give up
    ]
    script += [response(w, "") for w in ["1D", "2D", "3A", "4D"]]  # entertainment_fan
    script += [response(w, "") for w in ["1D", "2D", "3A", "4D", "5D", "6D"]]  # current_affairs_fan
    llm = ScriptedLLM(script)
    plays, traces = play_puzzle(sample_puzzle(), NEWS_DAY, llm)
    sports = next(p for p in plays if p["persona"] == "sports_fan")
    assert sports["words_solved"] == 3
    assert sports["gave_up"] is True
    assert len(sports["attempts"]) == 6
    assert sports["attempts"][-1] == {"word": "6D", "guess": "WRONGG"}
    assert sum(1 for r in traces["sports_fan"] if not r["correct"]) == 3
    assert len(llm.prompts) == 6 + 4 + 6


def test_all_personas_stop_at_their_own_limits():
    # Scripted replies for each persona in order: always pick the first still-open word and blank it.
    ids = ["1D", "2D", "3A", "4D", "5D", "6D", "7A", "8A"]
    script = []
    for persona, limit in (("sports_fan", 3), ("entertainment_fan", 4), ("current_affairs_fan", 6)):
        for i in range(limit):
            script.append(response(ids[i], ""))
    llm = ScriptedLLM(script)
    plays, _ = play_puzzle(sample_puzzle(), NEWS_DAY, llm)
    limits = {"sports_fan": 3, "entertainment_fan": 4, "current_affairs_fan": 6}
    for p in plays:
        n = limits[p["persona"]]
        assert p["gave_up"] is True
        assert p["words_solved"] == 0
        assert len(p["attempts"]) == n
        assert all(a["guess"] == "" for a in p["attempts"])
        assert len({a["word"] for a in p["attempts"]}) == n  # never retries a word
    assert len(llm.prompts) == sum(limits.values())


def test_solving_all_words_does_not_give_up():
    answers = {
        "1D": "TRAILER", "2D": "WICKET", "3A": "ALBUM", "4D": "BUDGET",
        "5D": "MEDAL", "6D": "MERGER", "7A": "ACTOR", "8A": "SINGER",
    }
    order = list(answers)
    script = [response(w, answers[w]) for w in order] * 3
    llm = ScriptedLLM(script)
    plays, traces = play_puzzle(sample_puzzle(), NEWS_DAY, llm)
    assert len(llm.prompts) == 24
    for p in plays:
        assert p["gave_up"] is False
        assert p["words_solved"] == 8
        assert len(p["attempts"]) == 8


def test_grid_letters_from_solved_words_are_revealed_in_later_prompts():
    script = [
        response("2D", "WICKET"),  # correct
        response("5D", ""), response("4D", ""), response("6D", ""),  # 3 misses -> sports gives up
    ]
    script += [response(w, "") for w in ["1D", "2D", "3A", "4D"]]  # entertainment_fan
    script += [response(w, "") for w in ["1D", "2D", "3A", "4D", "5D", "6D"]]  # current_affairs_fan
    llm = ScriptedLLM(script)
    play_puzzle(sample_puzzle(), NEWS_DAY, llm)
    second_prompt = llm.prompts[1]
    # WICKET is 2D at row 1 col 7 in the sample grid; its letters should now be on the displayed grid
    grid_section = second_prompt.split("Grid (9x9")[1].split("Words still open")[0]
    assert "W" in grid_section and "I" in grid_section and "C" in grid_section
    # Before solving anything, the first prompt's grid has only # and .
    first_grid = llm.prompts[0].split("Grid (9x9")[1].split("Words still open")[0]
    assert set(ch for ch in first_grid if ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ") == set()


def test_invalid_model_reply_is_repaired_and_never_breaks_a_play():
    # sports_fan: first reply names a nonexistent id -> repair call -> valid; then 3 misses -> give up.
    script = [
        response("99Z", "WICKET"),  # invalid
        response("2D", "WICKET"),   # valid after repair
        response("5D", "X"), response("4D", "Y"), response("6D", "Z"),
    ]
    # other personas: valid blank sequences up to their limits
    script += [response(w, "") for w in ["1D", "2D", "3A", "4D"]]
    script += [response(w, "") for w in ["1D", "2D", "3A", "4D", "5D", "6D"]]
    llm = ScriptedLLM(script)
    plays, _ = play_puzzle(sample_puzzle(), NEWS_DAY, llm)
    sports = next(p for p in plays if p["persona"] == "sports_fan")
    assert sports["words_solved"] == 1
    assert sports["attempts"][0] == {"word": "2D", "guess": "WICKET"}
    assert len(sports["attempts"]) == 4


def test_guess_normalisation_strips_punctuation_and_case():
    script = [response("2D", "  wicket!! "), response("5D", "medal")]
    script += [response(w, "") for w in ["1D", "3A", "4D"]]
    script += [response(w, "") for w in ["1D", "2D", "3A", "4D"]]
    script += [response(w, "") for w in ["1D", "2D", "3A", "4D", "5D", "6D"]]
    llm = ScriptedLLM(script)
    plays, _ = play_puzzle(sample_puzzle(), NEWS_DAY, llm)
    sports = next(p for p in plays if p["persona"] == "sports_fan")
    assert sports["words_solved"] == 2
    assert sports["attempts"][0]["guess"] == "WICKET"
    assert sports["attempts"][1]["guess"] == "MEDAL"
