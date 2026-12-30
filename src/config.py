"""Centralized configuration, paths, and tunable model weights."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:
    pass

BASE_DIR: Path = Path(__file__).resolve().parent.parent
DATA_DIR: Path = BASE_DIR / "data"
STATIC_DIR: Path = BASE_DIR / "static"

DATA_DIR.mkdir(parents=True, exist_ok=True)
STATIC_DIR.mkdir(parents=True, exist_ok=True)

VAULT_DB_PATH: Path = DATA_DIR / "knowledge_vault.db"
CACHE_FILE_PATH: Path = DATA_DIR / "sports_cache.json"
LOCKED_PREDICTIONS_PATH: Path = DATA_DIR / "locked_predictions.json"
GITHUB_LOCKED_SNAPSHOT_URL: str = os.getenv(
    "GITHUB_LOCKED_SNAPSHOT_URL",
    "https://raw.githubusercontent.com/devilsatan78912-oss/Repository-name/main/data/locked_predictions.json",
).strip()

# Application & Scheduler settings (auto-adapts to Render / Railway / HF Spaces PORT)
_IS_CLOUD: bool = any(os.getenv(k) for k in ("RENDER", "PORT", "SPACE_ID", "RAILWAY_ENVIRONMENT"))
APP_HOST: str = os.getenv("APP_HOST", "0.0.0.0" if _IS_CLOUD else "127.0.0.1")
APP_PORT: int = int(os.getenv("PORT", os.getenv("APP_PORT", "8000")))
SCHEDULER_INTERVAL_MINUTES: int = int(os.getenv("SCHEDULER_INTERVAL_MINUTES", "30"))
SIGNIFICANT_DELTA_THRESHOLD: float = float(os.getenv("SIGNIFICANT_DELTA_THRESHOLD", "3.0"))

# Security settings
ADMIN_ACCESS_TOKEN: str = os.getenv("ADMIN_ACCESS_TOKEN", "").strip()
ENABLE_API_DOCS: bool = os.getenv("ENABLE_API_DOCS", "false" if _IS_CLOUD else "true").strip().lower() == "true"
RATE_LIMIT_PER_MIN: int = int(os.getenv("RATE_LIMIT_PER_MIN", "90"))
RATE_LIMIT_AI_PER_MIN: int = int(os.getenv("RATE_LIMIT_AI_PER_MIN", "15"))

# Cloud Persistent Database (Turso Edge SQLite; falls back to local SQLite if empty)
TURSO_DATABASE_URL: str = os.getenv("TURSO_DATABASE_URL", "").strip()
TURSO_AUTH_TOKEN: str = os.getenv("TURSO_AUTH_TOKEN", "").strip()

# Statistical Brake & Shadow Mode hyperparameters (anti-overfitting safeguards)
MIN_SAMPLES_FOR_ADAPTATION: int = int(os.getenv("MIN_SAMPLES_FOR_ADAPTATION", "50"))
SHADOW_EVAL_WINDOW: int = int(os.getenv("SHADOW_EVAL_WINDOW", "14"))
MAX_SINGLE_WEIGHT_STEP: float = float(os.getenv("MAX_SINGLE_WEIGHT_STEP", "0.015"))
MAX_TOTAL_WEIGHT_DRIFT: float = float(os.getenv("MAX_TOTAL_WEIGHT_DRIFT", "0.040"))

# AI settings (never hardcoded; always loaded from environment)
AI_PROVIDER: str = os.getenv("AI_PROVIDER", "auto").strip().lower()
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip()
OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()

# External public API endpoints (optional; fallback to built-in dataset when offline)
SPORTS_DATA_MODE: str = os.getenv("SPORTS_DATA_MODE", "hybrid").strip().lower()
NBA_API_BASE_URL: str = os.getenv(
    "NBA_API_BASE_URL",
    "https://site.api.espn.com/apis/site/v2/sports/basketball/nba",
)
MLB_API_BASE_URL: str = os.getenv(
    "MLB_API_BASE_URL",
    "https://statsapi.mlb.com/api/v1",
)
SOCCER_API_BASE_URL: str = os.getenv(
    "SOCCER_API_BASE_URL",
    "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1",
)

# Default factor weights per sport (all tunable for backtesting & Knowledge Vault adaptation)
DEFAULT_SPORT_WEIGHTS: Dict[str, Dict[str, float]] = {
    "basketball": {
        "base_rating": 0.30,
        "venue": 0.11,
        "schedule_fatigue": 0.12,
        "home_away_split": 0.10,
        "matchup_graph": 0.13,
        "injury_set": 0.13,
        "markov_form": 0.11,
    },
    "baseball": {
        "base_rating": 0.28,
        "venue": 0.14,
        "schedule_fatigue": 0.08,
        "home_away_split": 0.10,
        "matchup_graph": 0.19,
        "injury_set": 0.11,
        "markov_form": 0.10,
    },
    "soccer": {
        "base_rating": 0.28,
        "venue": 0.15,
        "schedule_fatigue": 0.09,
        "home_away_split": 0.11,
        "matchup_graph": 0.13,
        "injury_set": 0.13,
        "markov_form": 0.11,
    },
}

SPORT_METADATA: Dict[str, Dict[str, object]] = {
    "basketball": {
        "label": "籃球 (Basketball / NBA)",
        "short_label": "籃球",
        "supports_draw": False,
        "base_model": "Elo + Tempo-Adjusted Efficiency",
        "key_venue_factors": ["主場優勢", "海拔高度 (如丹佛高原)", "背靠背疲勞/旅行距離", "場館節奏"],
        "impact_metric": "EPM / Usage% / VORP",
    },
    "baseball": {
        "label": "棒球 (Baseball / MLB)",
        "short_label": "棒球",
        "supports_draw": False,
        "base_model": "Elo + Poisson Run Expectancy",
        "key_venue_factors": ["球場係數 (Park Factor)", "風向與風速", "室內/室外屋頂", "氣溫與濕度"],
        "impact_metric": "WAR / OPS+ / FIP",
    },
    "soccer": {
        "label": "足球 (Soccer / Premier League)",
        "short_label": "足球",
        "supports_draw": True,
        "base_model": "Elo + Bivariate Poisson (xG / xGA)",
        "key_venue_factors": ["主場草皮品質", "主場球迷氣氛", "降雨/風速條件", "場地寬度"],
        "impact_metric": "xG / xA / Progressive Passes",
    },
}
