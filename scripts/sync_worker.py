"""
Standalone Headless Sync Worker (for GitHub Actions Cron / External Scheduler).

Decouples ESPN scraping, injury syncing, yesterday auto-grading, Shadow Mode evaluation,
and tomorrow board pre-computation from the FastAPI Web process so the Web UI starts
instantly with zero cold-start scraping lag.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from src.daily_tracker import DailyPredictionTracker
from src.data_fetcher import SportsDataFetcher
from src.knowledge_vault import KnowledgeVault
from src.math_engine import SportsMathEngine


def run_sync() -> None:
    print(f"[{datetime.now(timezone.utc).isoformat()}] Starting decoupled sports sync worker...")
    fetcher = SportsDataFetcher(blocking_startup_sync=False)
    engine = SportsMathEngine()
    vault = KnowledgeVault()
    tracker = DailyPredictionTracker()

    print("Database backend:", vault.db.get_backend_info()["label"])

    summary = {}
    for sport in ("basketball", "baseball", "soccer"):
        snap = fetcher.fetch_public_api_snapshot(sport, timeout=6.0)
        inj = fetcher.fetch_real_injuries(sport, timeout=6.0) if sport == "basketball" else {"ok": False}
        grading = tracker.auto_grade_yesterday(sport, fetcher, engine, vault, force_refresh=True)
        tomorrow = tracker.generate_tomorrow_board(sport, fetcher, engine, vault)
        summary[sport] = {
            "schedule_events": snap.get("events_count", 0),
            "injuries_updated": inj.get("updated_teams", 0),
            "newly_graded": grading.get("newly_graded", 0),
            "tomorrow_games": tomorrow.get("total_games", 0),
            "parlay_joint_pct": tomorrow.get("parlay_3leg", {}).get("joint_prob_pct", 0.0),
        }

    fetcher._save_cache()
    print("Sync complete:", json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    run_sync()
