from crossword.runner import compare_summaries, render_comparison_table


def test_compare_summaries_pairs_by_date_and_counts_targets():
    final = {
        "dates": ["2026-12-30", "2026-12-31"],
        "playbook_version": 5,
        "rounds": [
            {"news_date": "2026-12-30", "scores": {"sports_fan": 5, "entertainment_fan": 6, "current_affairs_fan": 5}, "in_target_count": 3},
            {"news_date": "2026-12-31", "scores": {"sports_fan": 6, "entertainment_fan": 5, "current_affairs_fan": 6}, "in_target_count": 3},
        ],
    }
    baseline = {
        "playbook_version": 0,
        "rounds": [
            {"news_date": "2026-12-31", "scores": {"sports_fan": 8, "entertainment_fan": 7, "current_affairs_fan": 8}, "in_target_count": 0},
            {"news_date": "2026-12-30", "scores": {"sports_fan": 7, "entertainment_fan": 6, "current_affairs_fan": 8}, "in_target_count": 0},
        ],
    }
    cmp = compare_summaries(final, baseline)
    assert [r["news_date"] for r in cmp["rows"]] == ["2026-12-30", "2026-12-31"]
    assert cmp["rows"][0]["baseline"]["sports_fan"] == 7  # matched by date, not order
    assert cmp["final_in_target"] == 6
    assert cmp["baseline_in_target"] == 0
    assert cmp["final_totals"] == {"sports_fan": 11, "entertainment_fan": 11, "current_affairs_fan": 11}
    table = render_comparison_table(cmp)
    assert "2026-12-30" in table and "final **6/9**" in table
