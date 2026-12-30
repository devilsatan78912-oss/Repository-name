"""30-Minute Background Scheduler for Win-Rate Delta Tracking & Automated AI Briefings."""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from src.ai_analyst import SportsAIAnalyst
from src.config import SCHEDULER_INTERVAL_MINUTES, SIGNIFICANT_DELTA_THRESHOLD
from src.data_fetcher import SportsDataFetcher
from src.knowledge_vault import KnowledgeVault
from src.math_engine import SportsMathEngine

try:
    from apscheduler.schedulers.background import BackgroundScheduler

    HAS_APSCHEDULER = True
except ImportError:
    BackgroundScheduler = None
    HAS_APSCHEDULER = False


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class WinRateScheduler:
    """
    Periodically (every 30 minutes) refreshes public sports/injury data,
    recomputes featured matchup win rates, tracks Δ% vs 30 minutes ago,
    and generates an AI/rule-based shift briefing with >= ±3% alert banners.
    """

    WATCHED_MATCHUPS = [
        ("basketball", "BOS", "DEN"),
        ("basketball", "OKC", "LAL"),
        ("baseball", "LAD", "NYY"),
        ("soccer", "MCI", "ARS"),
    ]

    def __init__(
        self,
        fetcher: SportsDataFetcher,
        engine: SportsMathEngine,
        vault: KnowledgeVault,
        analyst: SportsAIAnalyst,
        interval_minutes: int = SCHEDULER_INTERVAL_MINUTES,
        daily_tracker: Any = None,
    ) -> None:
        self.fetcher = fetcher
        self.engine = engine
        self.vault = vault
        self.analyst = analyst
        self.daily_tracker = daily_tracker
        self.interval_minutes = max(1, interval_minutes)

        self._lock = threading.Lock()
        self._scheduler: Any = None
        self._fallback_timer: Optional[threading.Timer] = None
        self._running: bool = False

        self._baseline_probs: Dict[str, float] = {}
        self._last_run_at: Optional[datetime] = None
        self._next_run_at: Optional[datetime] = None
        self._run_count: int = 0
        self._latest_shifts: List[Dict[str, Any]] = []
        self._latest_alerts: List[Dict[str, Any]] = []
        self._latest_changes: List[Dict[str, Any]] = []
        self._latest_briefing: Dict[str, Any] = {
            "provider": "rule_engine",
            "summary": "排程系統已就緒，正在監控三大運動賽前傷兵與勝率異動。",
        }

        # Capture initial baseline win rates on construction
        self._capture_initial_baseline()

    def _match_key(self, sport: str, home_id: str, away_id: str) -> str:
        return f"{sport}:{home_id}:{away_id}"

    def _capture_initial_baseline(self) -> None:
        for sport, h_id, a_id in self.WATCHED_MATCHUPS:
            home = self.fetcher.get_team(sport, h_id)
            away = self.fetcher.get_team(sport, a_id)
            edges = self.fetcher.get_matchup_edges(sport)
            adj = self.vault.get_adaptive_adjustments(sport)
            pred = self.engine.predict_match(sport, home, away, edges, adj)
            self._baseline_probs[self._match_key(sport, h_id, a_id)] = pred["probabilities"]["home_win"]

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._next_run_at = _utc_now() + timedelta(minutes=self.interval_minutes)

        if HAS_APSCHEDULER and BackgroundScheduler is not None:
            self._scheduler = BackgroundScheduler(daemon=True)
            self._scheduler.add_job(
                self.run_update_cycle,
                "interval",
                minutes=self.interval_minutes,
                id="sports_30min_refresh",
                replace_existing=True,
            )
            # Daily rollover sync (00:05 and 08:00 Taipei time = 16:05 and 00:00 UTC)
            # to guarantee next-day schedules are always fetched every single day.
            self._scheduler.add_job(
                self.run_update_cycle,
                "cron",
                hour="0,16",
                minute=5,
                id="sports_daily_nextday_sync",
                replace_existing=True,
            )
            self._scheduler.start()
        else:
            self._schedule_fallback_timer()

    def _schedule_fallback_timer(self) -> None:
        if not self._running:
            return
        self._fallback_timer = threading.Timer(self.interval_minutes * 60.0, self._fallback_tick)
        self._fallback_timer.daemon = True
        self._fallback_timer.start()

    def _fallback_tick(self) -> None:
        if not self._running:
            return
        try:
            self.run_update_cycle(simulate_shift=False)
        finally:
            self._schedule_fallback_timer()

    def stop(self) -> None:
        self._running = False
        if self._scheduler is not None:
            try:
                self._scheduler.shutdown(wait=False)
            except Exception:
                pass
            self._scheduler = None
        if self._fallback_timer is not None:
            self._fallback_timer.cancel()
            self._fallback_timer = None

    def run_update_cycle(self, simulate_shift: bool = False) -> Dict[str, Any]:
        """Execute a full 30-minute refresh cycle and compute Δ% shifts."""
        with self._lock:
            changes = self.fetcher.refresh_market_and_injuries(simulate_shift=simulate_shift)
            shifts: List[Dict[str, Any]] = []
            alerts: List[Dict[str, Any]] = []

            for sport, h_id, a_id in self.WATCHED_MATCHUPS:
                key = self._match_key(sport, h_id, a_id)
                home = self.fetcher.get_team(sport, h_id)
                away = self.fetcher.get_team(sport, a_id)
                edges = self.fetcher.get_matchup_edges(sport)
                adj = self.vault.get_adaptive_adjustments(sport)
                pred = self.engine.predict_match(sport, home, away, edges, adj)

                new_prob = pred["probabilities"]["home_win"]
                prev_prob = self._baseline_probs.get(key, new_prob)
                delta = round(new_prob - prev_prob, 1)
                self._baseline_probs[key] = new_prob

                # Match related injury/roster reason if any
                related_reasons = [
                    f"{c['team_name']} {c['player']} ({c['old_status']}→{c['new_status']})"
                    for c in changes
                    if c["sport"] == sport and c["team_id"] in (h_id, a_id)
                ]
                reason_text = "、".join(related_reasons) if related_reasons else "即時市場與模型狀態校準"

                item = {
                    "sport": sport,
                    "home_id": h_id,
                    "away_id": a_id,
                    "matchup": f"{home['zh_name']} vs {away['zh_name']}",
                    "prev_home_prob": prev_prob,
                    "new_home_prob": new_prob,
                    "delta_home_pct": delta,
                    "is_significant": abs(delta) >= SIGNIFICANT_DELTA_THRESHOLD,
                    "reason": reason_text,
                }
                shifts.append(item)
                if item["is_significant"]:
                    alerts.append(item)

            briefing = self.analyst.generate_30min_delta_briefing(shifts, changes)

            self._run_count += 1
            self._last_run_at = _utc_now()
            self._next_run_at = self._last_run_at + timedelta(minutes=self.interval_minutes)
            self._latest_shifts = shifts
            self._latest_alerts = alerts
            self._latest_changes = changes
            self._latest_briefing = briefing

            # Automatically grade yesterday's finished games & refresh tomorrow's board (all 3 sports)
            if self.daily_tracker is not None:
                for sp in ("basketball", "baseball", "soccer"):
                    try:
                        self.daily_tracker.auto_grade_yesterday(
                            sp, self.fetcher, self.engine, self.vault, force_refresh=False
                        )
                        self.daily_tracker.generate_tomorrow_board(sp, self.fetcher, self.engine, self.vault)
                    except Exception:
                        pass

            return self.get_status()

    def get_status(self) -> Dict[str, Any]:
        now = _utc_now()
        remaining = 0
        if self._next_run_at:
            remaining = max(0, int((self._next_run_at - now).total_seconds()))

        return {
            "running": self._running,
            "backend": "APScheduler" if HAS_APSCHEDULER else "ThreadingTimer",
            "interval_minutes": self.interval_minutes,
            "alert_threshold_pct": SIGNIFICANT_DELTA_THRESHOLD,
            "run_count": self._run_count,
            "last_run_at": self._last_run_at.isoformat() if self._last_run_at else None,
            "next_run_at": self._next_run_at.isoformat() if self._next_run_at else None,
            "seconds_remaining": remaining,
            "latest_shifts": self._latest_shifts,
            "significant_alerts": self._latest_alerts,
            "latest_changes": self._latest_changes,
            "latest_briefing": self._latest_briefing,
        }
