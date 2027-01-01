"""Minimal Gemini REST client with retries, JSON parsing and an on-disk response cache."""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

import requests

from .config import LLM_CACHE_DIR


class LLMError(RuntimeError):
    """Raised when the model cannot produce a usable response."""


# Free-tier keys are rate limited per model (requests per minute). A process-wide
# sliding window keeps us under the limit across the creator, coach and player clients.
_RATE_LOCK = threading.Lock()
_RATE_HISTORY: dict[str, deque[float]] = {}


def _throttle(model: str, rpm_limit: int) -> None:
    if rpm_limit <= 0:
        return
    while True:
        with _RATE_LOCK:
            q = _RATE_HISTORY.setdefault(model, deque())
            now = time.monotonic()
            while q and now - q[0] > 60.0:
                q.popleft()
            if len(q) < rpm_limit:
                q.append(now)
                return
            wait = 60.0 - (now - q[0]) + 0.05
        time.sleep(min(max(wait, 0.1), 5.0))


def _default_rpm_limit(model: str) -> int:
    name = model.lower()
    if "flash-lite" in name:
        return 14
    if "flash-preview" in name or "flash-latest" in name:
        return 4
    if "gemma" in name:
        return 25
    return 10


def _parse_duration_seconds(value: Any) -> float:
    """Parse Google's retryDelay strings such as '34s' or '1.5s'."""
    if isinstance(value, (int, float)):
        return float(value)
    m = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)s\s*$", str(value or ""))
    return float(m.group(1)) if m else 0.0


def parse_json_loose(text: str) -> Any:
    """Parse JSON that may be wrapped in code fences or surrounded by stray prose."""
    if text is None:
        raise LLMError("empty model response")
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    # Find the first JSON object/array and try progressively smaller suffixes.
    starts = [i for i in (s.find("{"), s.find("[")) if i != -1]
    if not starts:
        raise LLMError(f"no JSON found in response: {s[:200]!r}")
    start = min(starts)
    for end in range(len(s), start, -1):
        ch = s[end - 1]
        if ch not in "}]":
            continue
        try:
            return json.loads(s[start:end])
        except json.JSONDecodeError:
            continue
    raise LLMError(f"could not parse JSON from response: {s[:200]!r}")


class GeminiClient:
    """Thin wrapper around generateContent.

    Every successful response is cached by the hash of the full request so repeated
    runs are reproducible and do not spend tokens twice.
    """

    API_ROOT = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(
        self,
        model: str,
        api_key: str | None = None,
        cache_dir: Path | None = None,
        temperature: float = 0.0,
        max_output_tokens: int = 4096,
        timeout: int = 120,
        max_retries: int = 6,
        thinking_budget: int = 0,
        rpm_limit: int | None = None,
    ) -> None:
        self.model = model
        self.api_key = api_key or os.getenv("GEMINI_API_KEY", "").strip()
        # The key is only required for live calls: a complete response cache can replay
        # the recorded run without one.
        self.cache_dir = Path(cache_dir) if cache_dir else LLM_CACHE_DIR
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.temperature = temperature
        self.max_output_tokens = max_output_tokens
        self.timeout = timeout
        self.max_retries = max_retries
        self.thinking_budget = thinking_budget
        self.rpm_limit = _default_rpm_limit(model) if rpm_limit is None else int(rpm_limit)
        self.stats = {"api_calls": 0, "cache_hits": 0, "input_tokens": 0, "output_tokens": 0, "errors": 0}

    # ------------------------------------------------------------------ public
    def generate_json(
        self,
        prompt: str,
        system: str | None = None,
        *,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        label: str = "",
    ) -> Any:
        text = self.generate_text(
            prompt,
            system=system,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            label=label,
        )
        try:
            return parse_json_loose(text)
        except LLMError:
            # One clean retry if the model produced non-JSON (never cached).
            last_err: Exception | None = None
            for attempt in range(2):
                try:
                    text = self._call(
                        prompt,
                        system,
                        temperature if temperature is not None else self.temperature,
                        max_output_tokens if max_output_tokens is not None else self.max_output_tokens,
                        use_cache=False,
                    )
                    data = parse_json_loose(text)
                    self._store_cache(prompt, system, temperature, max_output_tokens, text, label=label)
                    return data
                except LLMError as exc:
                    last_err = exc
            raise LLMError(f"model did not return valid JSON after retries: {last_err}")

    def generate_text(
        self,
        prompt: str,
        system: str | None = None,
        *,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        label: str = "",
    ) -> str:
        return self._call(
            prompt,
            system,
            temperature if temperature is not None else self.temperature,
            max_output_tokens if max_output_tokens is not None else self.max_output_tokens,
            use_cache=True,
            label=label,
        )

    # ----------------------------------------------------------------- internal
    def _cache_key(self, prompt: str, system: str | None, temperature: float, max_output_tokens: int) -> str:
        payload = {
            "model": self.model,
            "system": system or "",
            "prompt": prompt,
            "temperature": temperature,
            "max_output_tokens": max_output_tokens,
            "thinking_budget": self.thinking_budget,
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()

    def _cache_path(self, key: str) -> Path:
        return self.cache_dir / f"{key}.json"

    def _store_cache(
        self,
        prompt: str,
        system: str | None,
        temperature: float | None,
        max_output_tokens: int | None,
        text: str,
        *,
        label: str = "",
    ) -> None:
        temp = temperature if temperature is not None else self.temperature
        max_tok = max_output_tokens if max_output_tokens is not None else self.max_output_tokens
        key = self._cache_key(prompt, system, temp, max_tok)
        path = self._cache_path(key)
        if path.exists():
            return
        payload = {"model": self.model, "label": label, "text": text}
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)

    def _call(
        self,
        prompt: str,
        system: str | None,
        temperature: float,
        max_output_tokens: int,
        use_cache: bool,
        label: str = "",
    ) -> str:
        key = self._cache_key(prompt, system, temperature, max_output_tokens)
        path = self._cache_path(key)
        if use_cache and path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                self.stats["cache_hits"] += 1
                return data["text"]
            except Exception:
                pass  # corrupt cache entry: fall through to a live call

        if not self.api_key:
            raise LLMError(
                "GEMINI_API_KEY is not set (put it in .env) and this request is not in the committed cache; "
                "add a key to make live calls, or use CROSSWORD_CACHE_DIR=data/llm_cache for the recorded run."
            )

        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_output_tokens,
                "responseMimeType": "application/json",
                "thinkingConfig": {"thinkingBudget": self.thinking_budget},
            },
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}

        url = f"{self.API_ROOT}/{self.model}:generateContent"
        last_error = ""
        for attempt in range(self.max_retries + 1):
            retry_delay = 0.0
            _throttle(self.model, self.rpm_limit)
            try:
                self.stats["api_calls"] += 1
                resp = requests.post(
                    url,
                    headers={"x-goog-api-key": self.api_key, "content-type": "application/json"},
                    json=payload,
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                last_error = f"network: {type(exc).__name__}: {exc}"
                resp = None

            if resp is not None:
                if resp.status_code == 200:
                    try:
                        data = resp.json()
                        usage = data.get("usageMetadata", {}) or {}
                        self.stats["input_tokens"] += int(usage.get("promptTokenCount", 0) or 0)
                        self.stats["output_tokens"] += int(usage.get("candidatesTokenCount", 0) or 0)
                        cands = data.get("candidates") or []
                        if not cands:
                            raise LLMError(f"no candidates in response: {str(data)[:300]}")
                        cand = cands[0]
                        finish = cand.get("finishReason", "")
                        parts = (cand.get("content") or {}).get("parts") or []
                        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
                        if finish == "MAX_TOKENS" and not text.strip():
                            raise LLMError("response truncated (MAX_TOKENS)")
                        if not text.strip():
                            raise LLMError(f"empty response (finishReason={finish})")
                        if finish == "MAX_TOKENS":
                            # JSON will almost certainly be incomplete; treat as a failed call.
                            self.stats["errors"] += 1
                            raise LLMError("response hit MAX_TOKENS")
                        if use_cache:
                            self._store_cache(prompt, system, temperature, max_output_tokens, text, label=label)
                        return text
                    except LLMError:
                        last_error = "malformed/truncated response"
                    except Exception as exc:  # noqa: BLE001
                        last_error = f"response parse: {type(exc).__name__}: {exc}"
                elif resp.status_code in (408, 409, 425, 429, 500, 502, 503, 504):
                    body_text = resp.text or ""
                    last_error = f"HTTP {resp.status_code}: {body_text[:500]}"
                    # Parse Google's RetryInfo / QuotaFailure details when present.
                    daily_quota = False
                    try:
                        err = (resp.json() or {}).get("error", {}) or {}
                        for detail in err.get("details", []) or []:
                            dtype = str(detail.get("@type", ""))
                            if "RetryInfo" in dtype:
                                retry_delay = max(retry_delay, _parse_duration_seconds(detail.get("retryDelay")))
                            if "QuotaFailure" in dtype:
                                for violation in detail.get("violations", []) or []:
                                    qid = str(violation.get("quotaId", ""))
                                    if "PerDay" in qid:
                                        daily_quota = True
                                    retry_delay = max(retry_delay, _parse_duration_seconds(violation.get("retryDelay")))
                    except Exception:  # noqa: BLE001
                        pass
                    if daily_quota and resp.status_code == 429:
                        self.stats["errors"] += 1
                        raise LLMError(
                            f"daily request quota exhausted for {self.model} on this API key: {body_text[:300]}"
                        )
                    ra = resp.headers.get("Retry-After")
                    if ra and ra.isdigit():
                        retry_delay = max(retry_delay, float(ra))
                else:
                    # Non-retryable client error: fail fast with the body for debugging.
                    raise LLMError(f"HTTP {resp.status_code}: {resp.text[:500]}")

            if attempt < self.max_retries:
                delay = min(2 ** attempt * 2.0, 30.0)
                delay = max(delay, min(retry_delay, 90.0))
                time.sleep(delay)

        self.stats["errors"] += 1
        raise LLMError(f"LLM call failed after {self.max_retries + 1} attempts: {last_error}")
