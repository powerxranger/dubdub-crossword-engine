"""Shared configuration: paths, personas, beats and fixed run dates."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
NEWS_DIR = DATA_DIR / "news"
# LLM responses used by the recorded runs are committed here so a fresh clone can
# replay demo/final/baseline with zero API calls. Point CROSSWORD_CACHE_DIR elsewhere
# (or delete the files) to force live model calls.
CACHE_DIR = Path(os.getenv("CROSSWORD_CACHE_DIR", DATA_DIR / "llm_cache"))
LLM_CACHE_DIR = CACHE_DIR
OUTPUT_DIR = ROOT / "output"
RUNS_DIR = ROOT / "runs"

# Training (5 rounds) and final (3 unseen days, including the day before submission).
TRAIN_DATES = ["2026-12-25", "2026-12-26", "2026-12-27", "2026-12-28", "2026-12-29"]
FINAL_DATES = ["2026-12-30", "2026-12-31", "2027-01-01"]

TARGET_MIN = 5
TARGET_MAX = 6
TARGET_MID = 5.5
TOTAL_WORDS = 8
GRID_SIZE = 9

BEATS = ("sports", "entertainment", "current_affairs")

PERSONAS = {
    "sports_fan": {
        "beat": "sports",
        "miss_limit": 3,
        "label": "Sports fan",
        "reads": "Cricket, football and other sports",
    },
    "entertainment_fan": {
        "beat": "entertainment",
        "miss_limit": 4,
        "label": "Entertainment fan",
        "reads": "Films, music and celebrities",
    },
    "current_affairs_fan": {
        "beat": "current_affairs",
        "miss_limit": 6,
        "label": "Current affairs fan",
        "reads": "Politics, business and tech",
    },
}
PERSONA_BY_BEAT = {v["beat"]: k for k, v in PERSONAS.items()}

TOPIC_LABELS = {
    "sports": "sports",
    "entertainment": "entertainment",
    "current_affairs": "current affairs",
}

# News search queries per beat. Deliberately broad; the candidate extractor filters noise.
# Each query is wrapped with a date window for the target day.
NEWS_QUERIES = {
    "sports": "(cricket OR football OR tennis OR athletics OR olympics OR sports)",
    "entertainment": "(film OR cinema OR music OR Bollywood OR actor OR singer OR \"box office\" OR entertainment)",
    "current_affairs": "(politics OR parliament OR election OR economy OR business OR technology OR startup OR government)",
}

# How many articles per beat are kept in a day's corpus.
ARTICLES_PER_BEAT = 12


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def creator_model() -> str:
    # Flash-Lite is the only model on the free-tier key with a workable daily request
    # budget (about 500 requests/day vs 20 for Flash preview).
    return env("CREATOR_MODEL", "gemini-3.1-flash-lite")


def player_model() -> str:
    return env("PLAYER_MODEL", "gemini-3.1-flash-lite")


def coach_model() -> str:
    return env("COACH_MODEL", "gemini-3.1-flash-lite")
