import json

import pytest

from crossword.llm import GeminiClient, LLMError


def test_cache_hit_works_without_api_key_and_cache_miss_fails_clearly(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    model = "gemini-3.1-flash-lite"
    prompt = "Return JSON with ok true"
    system = "test system"
    client = GeminiClient(model, api_key="", cache_dir=tmp_path, max_output_tokens=100)
    key = client._cache_key(prompt, system, 0.0, 100)
    (tmp_path / f"{key}.json").write_text(json.dumps({"text": '{"ok": true}'}), encoding="utf-8")

    assert client.generate_json(prompt, system=system, max_output_tokens=100) == {"ok": True}
    assert client.stats["cache_hits"] == 1
    assert client.stats["api_calls"] == 0

    with pytest.raises(LLMError, match="not in the committed cache"):
        client.generate_json("a prompt that is not cached", max_output_tokens=100)
