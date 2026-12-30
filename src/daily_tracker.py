"""Daily Prediction Board, Strict Single-Date Immutable 3-Leg Parlay Lock, and Automatic Yesterday Grading Log."""

from __future__ import annotations

import json
import math
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from src.config import (
    GITHUB_LOCKED_SNAPSHOT_URL,
    LOCKED_PREDICTIONS_PATH,
    SPORTS_DATA_MODE,
    VAULT_DB_PATH,
)
from src.data_fetcher import SportsDataFetcher
from src.db import DatabaseClient
from src.knowledge_vault import KnowledgeVault
from src.math_engine import SportsMathEngine


def _tw_now() -> datetime:
    return datetime.now(timezone(timedelta(hours=8)))


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class DailyPredictionTracker:
    """
    Persists daily pre-game predictions, enforces an IMMUTABLE single-date 3-Leg Parlay lock
    (`daily_parlay_locks` — once locked for a date, never substitutes legs as games start/finish),
    and automatically grades yesterday's games against real ESPN completed scores.
    """

    GRADE_RANK = {"S": 3, "A": 2, "C": 1}

    def __init__(self, db_path: Path = VAULT_DB_PATH, snapshot_path: Path = LOCKED_PREDICTIONS_PATH) -> None:
        self.db_path = db_path
        self.snapshot_path = snapshot_path
        self.db = DatabaseClient(local_db_path=db_path)
        self._last_remote_sync_ts: float = 0.0
        self._init_db()
        self._restore_locked_snapshot()
        self._sync_from_github_snapshot(force=True)

    def _connect(self):
        return self.db.connect()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS daily_predictions (
                    event_id TEXT PRIMARY KEY,
                    sport TEXT NOT NULL,
                    game_date TEXT NOT NULL,
                    start_time_tw TEXT NOT NULL,
                    home_id TEXT NOT NULL,
                    home_zh TEXT NOT NULL,
                    away_id TEXT NOT NULL,
                    away_zh TEXT NOT NULL,
                    pick_side TEXT NOT NULL,
                    pick_team_zh TEXT NOT NULL,
                    pick_prob REAL NOT NULL,
                    home_prob REAL NOT NULL,
                    away_prob REAL NOT NULL,
                    confidence REAL NOT NULL,
                    tier TEXT NOT NULL,
                    is_parlay_leg INTEGER NOT NULL DEFAULT 0,
                    is_locked INTEGER NOT NULL DEFAULT 1,
                    tipoff_utc TEXT,
                    locked_at TEXT,
                    market_home_prob REAL,
                    record_fav_side TEXT,
                    status TEXT NOT NULL,
                    final_score TEXT,
                    actual_winner_zh TEXT,
                    is_hit INTEGER,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS daily_parlay_locks (
                    sport TEXT NOT NULL,
                    parlay_date TEXT NOT NULL,
                    leg_event_ids_json TEXT NOT NULL,
                    locked_at TEXT NOT NULL,
                    PRIMARY KEY (sport, parlay_date)
                );
                """
            )
            for alter_sql in (
                "ALTER TABLE daily_predictions ADD COLUMN is_parlay_leg INTEGER NOT NULL DEFAULT 0",
                "ALTER TABLE daily_predictions ADD COLUMN is_locked INTEGER NOT NULL DEFAULT 1",
                "ALTER TABLE daily_predictions ADD COLUMN tipoff_utc TEXT",
                "ALTER TABLE daily_predictions ADD COLUMN locked_at TEXT",
                "ALTER TABLE daily_predictions ADD COLUMN market_home_prob REAL",
                "ALTER TABLE daily_predictions ADD COLUMN record_fav_side TEXT",
            ):
                try:
                    conn.execute(alter_sql)
                except Exception:
                    pass

    def _ingest_snapshot_payload(self, raw: Any, authoritative: bool = False) -> int:
        """Load predictions & parlay locks from a snapshot payload into SQLite."""
        if isinstance(raw, list):
            records = raw
            parlay_locks = []
        elif isinstance(raw, dict):
            records = raw.get("predictions", [])
            parlay_locks = raw.get("parlay_locks", [])
        else:
            return 0

        loaded = 0
        with self._connect() as conn:
            for r in records:
                # Skip legacy post-hoc backfilled rows (where start_time_tw == game_date)
                if r.get("start_time_tw") == r.get("game_date"):
                    continue
                is_locked = int(r.get("is_locked", 1 if r.get("status") == "graded" else 0))
                locked_at = r.get("locked_at") or (r.get("tipoff_utc") if is_locked else None)
                if authoritative:
                    # Remote GitHub Actions snapshot is authoritative for locked/graded pre-game records
                    existing = conn.execute(
                        "SELECT status, is_locked FROM daily_predictions WHERE event_id = ?",
                        (r["event_id"],),
                    ).fetchone()
                    if existing is None or (r.get("status") == "graded" and existing["status"] != "graded") or (
                        is_locked == 1 and int(existing["is_locked"] or 0) == 0
                    ):
                        conn.execute(
                            """
                            INSERT OR REPLACE INTO daily_predictions
                            (event_id, sport, game_date, start_time_tw, home_id, home_zh, away_id, away_zh,
                             pick_side, pick_team_zh, pick_prob, home_prob, away_prob, confidence, tier,
                             is_parlay_leg, is_locked, tipoff_utc, locked_at, market_home_prob, record_fav_side,
                             status, final_score, actual_winner_zh, is_hit, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                r["event_id"], r["sport"], r["game_date"], r["start_time_tw"],
                                r["home_id"], r["home_zh"], r["away_id"], r["away_zh"],
                                r["pick_side"], r["pick_team_zh"], r["pick_prob"], r["home_prob"],
                                r["away_prob"], r["confidence"], r["tier"], int(r.get("is_parlay_leg", 0)),
                                is_locked, r.get("tipoff_utc"), locked_at, r.get("market_home_prob"),
                                r.get("record_fav_side"), r["status"], r.get("final_score"),
                                r.get("actual_winner_zh"), r.get("is_hit"), r["updated_at"],
                            ),
                        )
                        loaded += 1
                else:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO daily_predictions
                        (event_id, sport, game_date, start_time_tw, home_id, home_zh, away_id, away_zh,
                         pick_side, pick_team_zh, pick_prob, home_prob, away_prob, confidence, tier,
                         is_parlay_leg, is_locked, tipoff_utc, locked_at, market_home_prob, record_fav_side,
                         status, final_score, actual_winner_zh, is_hit, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            r["event_id"], r["sport"], r["game_date"], r["start_time_tw"],
                            r["home_id"], r["home_zh"], r["away_id"], r["away_zh"],
                            r["pick_side"], r["pick_team_zh"], r["pick_prob"], r["home_prob"],
                            r["away_prob"], r["confidence"], r["tier"], int(r.get("is_parlay_leg", 0)),
                            is_locked, r.get("tipoff_utc"), locked_at, r.get("market_home_prob"),
                            r.get("record_fav_side"), r["status"], r.get("final_score"),
                            r.get("actual_winner_zh"), r.get("is_hit"), r["updated_at"],
                        ),
                    )
                    loaded += 1
            for lk in parlay_locks:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO daily_parlay_locks
                    (sport, parlay_date, leg_event_ids_json, locked_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        lk["sport"],
                        lk["parlay_date"],
                        json.dumps(lk["leg_event_ids"], ensure_ascii=False),
                        lk.get("locked_at", _utc_now_iso()),
                    ),
                )
        return loaded

    def _restore_locked_snapshot(self) -> None:
        """Restore immutable pre-game predictions AND per-date 3-leg parlay locks from local snapshot."""
        if not self.snapshot_path.exists():
            return
        try:
            raw = json.loads(self.snapshot_path.read_text(encoding="utf-8"))
            self._ingest_snapshot_payload(raw, authoritative=False)
        except Exception:
            pass

    def _sync_from_github_snapshot(self, force: bool = False) -> int:
        """
        Pull the latest authoritative pre-game locked snapshot committed by GitHub Actions
        so ephemeral Render containers NEVER diverge from GitHub `data/locked_predictions.json`.
        """
        if self.snapshot_path != LOCKED_PREDICTIONS_PATH:
            return 0
        if SPORTS_DATA_MODE == "offline" or not GITHUB_LOCKED_SNAPSHOT_URL or self.db.is_cloud:
            return 0
        now_mono = time.monotonic()
        if not force and (now_mono - self._last_remote_sync_ts) < 180.0:
            return 0
        self._last_remote_sync_ts = now_mono
        try:
            with httpx.Client(timeout=3.5) as client:
                resp = client.get(GITHUB_LOCKED_SNAPSHOT_URL)
                resp.raise_for_status()
                raw = resp.json()
            return self._ingest_snapshot_payload(raw, authoritative=True)
        except Exception:
            return 0

    def _save_locked_snapshot(self) -> None:
        """Persist predictions and immutable per-date parlay locks to data/locked_predictions.json."""
        try:
            with self._connect() as conn:
                pred_rows = conn.execute(
                    "SELECT * FROM daily_predictions ORDER BY game_date DESC, updated_at DESC LIMIT 2000"
                ).fetchall()
                lock_rows = conn.execute(
                    "SELECT * FROM daily_parlay_locks ORDER BY parlay_date DESC LIMIT 200"
                ).fetchall()
            payload = {
                "predictions": [dict(r) for r in pred_rows],
                "parlay_locks": [
                    {
                        "sport": r["sport"],
                        "parlay_date": r["parlay_date"],
                        "leg_event_ids": json.loads(r["leg_event_ids_json"]),
                        "locked_at": r["locked_at"],
                    }
                    for r in lock_rows
                ],
            }
            self.snapshot_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    @staticmethod
    def _derive_game_date(g: Dict[str, Any]) -> str:
        """Extract exact YYYY-MM-DD Taipei calendar date for a scheduled game."""
        today_tw = _tw_now().date()
        tag = g.get("day_tag", "")
        if tag == "今日":
            return today_tw.isoformat()
        if tag == "明日":
            return (today_tw + timedelta(days=1)).isoformat()
        if tag == "後天":
            return (today_tw + timedelta(days=2)).isoformat()
        # Parse MM/DD from start_time_tw like "12/28 08:00 (台北)"
        st = g.get("start_time_tw", "")
        if len(st) >= 5 and st[2] == "/" and st[:2].isdigit() and st[3:5].isdigit():
            m, d = int(st[:2]), int(st[3:5])
            y = today_tw.year + (1 if (m == 1 and today_tw.month == 12) else 0)
            try:
                return datetime(y, m, d).date().isoformat()
            except ValueError:
                pass
        return (today_tw + timedelta(days=1)).isoformat()

    @staticmethod
    def _derive_tipoff_utc(g: Dict[str, Any]) -> Optional[datetime]:
        """Parse exact UTC tipoff datetime from start_time_utc or start_time_tw."""
        raw_utc = g.get("start_time_utc") or g.get("tipoff_utc") or ""
        if raw_utc:
            try:
                return datetime.fromisoformat(raw_utc.replace("Z", "+00:00")).astimezone(timezone.utc)
            except Exception:
                pass
        st = g.get("start_time_tw", "")
        # Format: "MM/DD HH:MM (台北)"
        if len(st) >= 11 and st[2] == "/" and st[8] == ":":
            try:
                tw_tz = timezone(timedelta(hours=8))
                today_tw = _tw_now().date()
                m, d = int(st[:2]), int(st[3:5])
                hh, mm = int(st[6:8]), int(st[9:11])
                y = today_tw.year + (1 if (m == 1 and today_tw.month == 12) else 0)
                return datetime(y, m, d, hh, mm, tzinfo=tw_tz).astimezone(timezone.utc)
            except Exception:
                pass
        return None

    @staticmethod
    def _is_in_lock_window(tipoff_utc: Optional[datetime], lock_minutes: int = 30) -> bool:
        """True once within `lock_minutes` of tip-off (or already started), triggering permanent freeze."""
        if tipoff_utc is None:
            return True
        return datetime.now(timezone.utc) >= (tipoff_utc - timedelta(minutes=lock_minutes))

    def _build_parlay_3leg(
        self,
        games: List[Dict[str, Any]],
        parlay_date: Optional[str] = None,
        locked: bool = False,
    ) -> Dict[str, Any]:
        """Build 3-leg parlay payload; preserves exact locked legs when locked=True."""
        if not games:
            return {
                "available": False,
                "parlay_date": parlay_date,
                "locked": locked,
                "legs": [],
                "joint_prob_pct": 0.0,
                "avg_confidence": 0.0,
                "s_tier_count": 0,
                "strategy_note": "目前無足夠的明日賽程可組成 3 關串關。",
            }

        if locked:
            legs = games[:3]
        else:
            ranked = sorted(
                games,
                key=lambda g: (
                    self.GRADE_RANK.get(g["tier"], 0),
                    g["pick_prob"],
                    g["confidence"],
                ),
                reverse=True,
            )
            legs = ranked[:3]

        joint_p = 1.0
        for leg in legs:
            joint_p *= max(0.01, min(0.99, leg["pick_prob"] / 100.0))

        s_count = sum(1 for l in legs if l["tier"] == "S")
        c_count = sum(1 for l in legs if l["tier"] == "C")
        avg_conf = round(sum(l["confidence"] for l in legs) / len(legs), 1)
        if locked and parlay_date:
            lock_prefix = f"🔒 已於開賽前 30 分鐘封盤鎖死 {parlay_date} 單日 3 關（開打後絕不遞補更換）｜"
        elif parlay_date:
            lock_prefix = f"🔄 賽前動態追蹤中（{parlay_date} 將於首場開賽前 30 分鐘隨最新傷兵封盤鎖死）｜"
        else:
            lock_prefix = ""

        if s_count == 3:
            note = f"{lock_prefix}🔥 3 關全數為最高等級 S 級黃金精選盤！多因子高度共振，屬最佳串關配置。"
        elif s_count >= 1 and c_count == 0:
            note = f"{lock_prefix}🔥 含 {s_count} 場 S 級盤，其餘由高信心 A 級優勢盤補齊 3 關（零 C 級五五波）。"
        elif c_count == 0:
            note = f"{lock_prefix}✅ 3 關皆達 A 級優勢盤（已過濾 C 級五五波，平均信心 {avg_conf}）。"
        else:
            note = f"{lock_prefix}⚠️ 本日強勢場次不足 3 場，包含 {c_count} 場 C 級五五波，建議僅取前 {3 - c_count} 場或觀望。"

        return {
            "available": len(legs) >= 2,
            "parlay_date": parlay_date,
            "locked": locked,
            "leg_count": len(legs),
            "legs": legs,
            "joint_prob_pct": round(joint_p * 100.0, 1),
            "avg_confidence": avg_conf,
            "s_tier_count": s_count,
            "strategy_note": note,
        }

    def generate_tomorrow_board(
        self,
        sport: str,
        fetcher: SportsDataFetcher,
        engine: SportsMathEngine,
        vault: KnowledgeVault,
    ) -> Dict[str, Any]:
        """
        Predict all upcoming games, lock predictions once per event, and enforce a STRICT
        SINGLE-DATE immutable 3-Leg Parlay lock (`daily_parlay_locks`) that NEVER substitutes
        legs even as early games start or finish.
        """
        sport = sport.lower()
        self._sync_from_github_snapshot(force=False)
        schedule = fetcher.get_live_schedule(sport)
        edges = fetcher.get_matchup_edges(sport)
        adj = vault.get_adaptive_adjustments(sport)

        predictions: List[Dict[str, Any]] = []
        now_iso = _utc_now_iso()

        with self._connect() as conn:
            for g in schedule:
                st_low = str(g.get("status", "")).lower().strip()
                is_finished = (
                    any(k in st_low for k in ("final", "postponed", "canceled", "cancelled"))
                    or st_low == "ft"
                    or st_low.startswith("ft ")
                    or st_low.endswith(" ft")
                )
                if is_finished:
                    continue
                try:
                    home = fetcher.get_team(sport, g["home_id"])
                    away = fetcher.get_team(sport, g["away_id"])
                except ValueError:
                    continue

                pred = engine.predict_match(sport, home, away, edges, vault_adjustments=adj)
                probs = pred["probabilities"]
                h_p = probs["home_win"]
                a_p = probs["away_win"]

                if h_p >= a_p:
                    pick_side = "home"
                    pick_team = home["zh_name"]
                    pick_prob = h_p
                else:
                    pick_side = "away"
                    pick_team = away["zh_name"]
                    pick_prob = a_p

                tier = pred["signal_tier"]["grade"]
                mkt_home_p = g.get("market_home_prob")
                clv_pct = None
                if mkt_home_p is not None:
                    mkt_pick_p = mkt_home_p if pick_side == "home" else round(100.0 - mkt_home_p, 1)
                    clv_pct = round(pick_prob - mkt_pick_p, 1)

                game_date = self._derive_game_date(g)
                tipoff_dt = self._derive_tipoff_utc(g)
                tipoff_iso = tipoff_dt.isoformat() if tipoff_dt else None
                in_lock_window = self._is_in_lock_window(tipoff_dt, lock_minutes=30)
                top_f = max(pred["factor_contributions"].items(), key=lambda kv: abs(kv[1]))
                item = {
                    "event_id": str(g["event_id"]),
                    "sport": sport,
                    "game_date": game_date,
                    "tipoff_utc": tipoff_iso,
                    "is_locked": in_lock_window,
                    "day_tag": g.get("day_tag", "明日"),
                    "start_time_tw": g["start_time_tw"],
                    "venue": g.get("venue", home["venue"]["name"]),
                    "market_line": g.get("market_line", ""),
                    "market_home_prob": mkt_home_p,
                    "clv_pct": clv_pct,
                    "home_id": home["id"],
                    "home_zh": home["zh_name"],
                    "home_record": home["record"],
                    "away_id": away["id"],
                    "away_zh": away["zh_name"],
                    "away_record": away["record"],
                    "home_prob": h_p,
                    "draw_prob": probs.get("draw", 0.0),
                    "away_prob": a_p,
                    "pick_side": pick_side,
                    "pick_team_zh": pick_team,
                    "pick_prob": pick_prob,
                    "confidence": pred["confidence_index"],
                    "tier": tier,
                    "tier_label": pred["signal_tier"]["label"],
                    "key_reason": f"{pred['signal_tier']['summary']}（主驅動因子：{top_f[0]} {top_f[1]:+.1f}%）",
                }
                predictions.append(item)

                # Pre-Tipoff 30-Min Lock Policy:
                # - Before tipoff - 30 min: refresh pending prediction with latest ESPN injuries/records.
                # - Within 30 min of tipoff (or already locked/graded): permanently freeze (`is_locked = 1`).
                # Record simple baseline ("team with better season win rate") for transparent grading comparison
                def _rec_wr(rec_s: str) -> Optional[float]:
                    pts = [int(x) for x in str(rec_s or "").split("-") if x.isdigit()]
                    if len(pts) == 2 and (pts[0] + pts[1]) > 0:
                        return pts[0] / (pts[0] + pts[1])
                    if len(pts) == 3 and sum(pts) > 0:
                        return (pts[0] + 0.5 * pts[1]) / sum(pts)
                    return None
                h_wr_s, a_wr_s = _rec_wr(home.get("record", "")), _rec_wr(away.get("record", ""))
                record_fav_side = None
                if h_wr_s is not None and a_wr_s is not None and h_wr_s != a_wr_s:
                    record_fav_side = "home" if h_wr_s > a_wr_s else "away"

                locked_at_val = now_iso if in_lock_window else None
                existing_row = conn.execute(
                    "SELECT status, is_locked FROM daily_predictions WHERE event_id = ?",
                    (item["event_id"],),
                ).fetchone()
                if existing_row is None:
                    conn.execute(
                        """
                        INSERT INTO daily_predictions
                        (event_id, sport, game_date, start_time_tw, home_id, home_zh, away_id, away_zh,
                         pick_side, pick_team_zh, pick_prob, home_prob, away_prob, confidence, tier,
                         is_parlay_leg, is_locked, tipoff_utc, locked_at, market_home_prob, record_fav_side,
                         status, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, 'pending', ?)
                        """,
                        (
                            item["event_id"], sport, game_date, item["start_time_tw"],
                            item["home_id"], item["home_zh"], item["away_id"], item["away_zh"],
                            pick_side, pick_team, pick_prob, h_p, a_p, item["confidence"], tier,
                            1 if in_lock_window else 0, tipoff_iso, locked_at_val, mkt_home_p,
                            record_fav_side, now_iso,
                        ),
                    )
                elif existing_row["status"] == "pending" and int(existing_row["is_locked"] or 0) == 0:
                    conn.execute(
                        """
                        UPDATE daily_predictions
                        SET pick_side = ?, pick_team_zh = ?, pick_prob = ?, home_prob = ?, away_prob = ?,
                            confidence = ?, tier = ?, tipoff_utc = ?, is_locked = ?,
                            locked_at = COALESCE(locked_at, ?),
                            market_home_prob = COALESCE(?, market_home_prob),
                            record_fav_side = COALESCE(?, record_fav_side),
                            updated_at = ?
                        WHERE event_id = ? AND status = 'pending' AND is_locked = 0
                        """,
                        (
                            pick_side, pick_team, pick_prob, h_p, a_p, item["confidence"], tier,
                            tipoff_iso, 1 if in_lock_window else 0, locked_at_val, mkt_home_p,
                            record_fav_side, now_iso, item["event_id"],
                        ),
                    )

            # Sync every upcoming game's displayed pick with DB (guarantees locked games stay frozen)
            if predictions:
                eids = [p["event_id"] for p in predictions]
                placeholders = ",".join("?" for _ in eids)
                saved_rows = conn.execute(
                    f"SELECT event_id, pick_side, pick_team_zh, pick_prob, home_prob, away_prob, confidence, tier, is_locked FROM daily_predictions WHERE event_id IN ({placeholders})",
                    eids,
                ).fetchall()
                saved_map = {str(r["event_id"]): dict(r) for r in saved_rows}
                for p in predictions:
                    if p["event_id"] in saved_map:
                        s = saved_map[p["event_id"]]
                        p["pick_side"] = s["pick_side"]
                        p["pick_team_zh"] = s["pick_team_zh"]
                        p["pick_prob"] = float(s["pick_prob"])
                        p["home_prob"] = float(s["home_prob"])
                        p["away_prob"] = float(s["away_prob"])
                        p["confidence"] = float(s["confidence"])
                        p["tier"] = s["tier"]
                        p["is_locked"] = bool(s["is_locked"])

            # STRICT SINGLE-DATE PARLAY LOCK:
            # 1) Prefer the earliest date that ALREADY has an immutable lock in daily_parlay_locks.
            # 2) Otherwise pick the earliest upcoming date with >= 3 games (never mix two dates!).
            by_date: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
            for p in predictions:
                by_date[p["game_date"]].append(p)
            sorted_dates = sorted(by_date.keys())
            target_date: Optional[str] = None
            for d in sorted_dates:
                existing_lk = conn.execute(
                    "SELECT 1 FROM daily_parlay_locks WHERE sport = ? AND parlay_date = ?",
                    (sport, d),
                ).fetchone()
                if existing_lk:
                    target_date = d
                    break
            if target_date is None:
                for d in sorted_dates:
                    if len(by_date[d]) >= 3:
                        target_date = d
                        break
            if target_date is None and sorted_dates:
                target_date = sorted_dates[0]

            parlay = self._build_parlay_3leg([], parlay_date=target_date, locked=False)
            if target_date:
                lock_row = conn.execute(
                    "SELECT leg_event_ids_json FROM daily_parlay_locks WHERE sport = ? AND parlay_date = ?",
                    (sport, target_date),
                ).fetchone()

                if lock_row:
                    # IMMUTABLE: load the EXACT 3 locked event_ids from DB (even if 1 has already started/finished!)
                    locked_eids: List[str] = json.loads(lock_row["leg_event_ids_json"])
                    pred_by_id = {p["event_id"]: p for p in predictions}
                    locked_legs: List[Dict[str, Any]] = []
                    for leid in locked_eids:
                        if leid in pred_by_id:
                            locked_legs.append(pred_by_id[leid])
                        else:
                            db_row = conn.execute(
                                "SELECT * FROM daily_predictions WHERE event_id = ? AND sport = ?",
                                (leid, sport),
                            ).fetchone()
                            if db_row:
                                r = dict(db_row)
                                locked_legs.append(
                                    {
                                        "event_id": str(r["event_id"]),
                                        "sport": r["sport"],
                                        "game_date": r["game_date"],
                                        "day_tag": "已開賽/完賽" if r["status"] == "graded" else "已鎖定",
                                        "start_time_tw": r["start_time_tw"],
                                        "market_line": "",
                                        "clv_pct": None,
                                        "home_id": r["home_id"],
                                        "home_zh": r["home_zh"],
                                        "home_record": "",
                                        "away_id": r["away_id"],
                                        "away_zh": r["away_zh"],
                                        "away_record": "",
                                        "home_prob": float(r["home_prob"]),
                                        "away_prob": float(r["away_prob"]),
                                        "pick_side": r["pick_side"],
                                        "pick_team_zh": r["pick_team_zh"],
                                        "pick_prob": float(r["pick_prob"]),
                                        "confidence": float(r["confidence"]),
                                        "tier": r["tier"],
                                        "key_reason": f"賽前已鎖定此關（狀態：{r['status']}{' · 比分 ' + r['final_score'] if r.get('final_score') else ''}）",
                                    }
                                )
                    parlay = self._build_parlay_3leg(locked_legs, parlay_date=target_date, locked=True)
                else:
                    # Freeze target_date's Top 3 permanently ONCE the earliest game enters the 30-min pre-tipoff window!
                    # Before that window, show live dynamic Top 3 so late injury reports are incorporated.
                    date_games = by_date[target_date]
                    should_freeze_parlay = any(p.get("is_locked") for p in date_games)
                    parlay = self._build_parlay_3leg(date_games, parlay_date=target_date, locked=should_freeze_parlay)
                    locked_eids = [leg["event_id"] for leg in parlay.get("legs", [])]
                    if should_freeze_parlay and locked_eids:
                        conn.execute(
                            """
                            INSERT OR IGNORE INTO daily_parlay_locks
                            (sport, parlay_date, leg_event_ids_json, locked_at)
                            VALUES (?, ?, ?, ?)
                            """,
                            (sport, target_date, json.dumps(locked_eids, ensure_ascii=False), now_iso),
                        )
                        for leid in locked_eids:
                            conn.execute(
                                "UPDATE daily_predictions SET is_parlay_leg = 1, is_locked = 1 WHERE event_id = ? AND sport = ?",
                                (leid, sport),
                            )
                        parlay["locked"] = True

        self._save_locked_snapshot()

        predictions.sort(key=lambda x: (self.GRADE_RANK.get(x["tier"], 0), x["pick_prob"]), reverse=True)
        return {
            "sport": sport,
            "generated_at": now_iso,
            "total_games": len(predictions),
            "s_tier_count": sum(1 for p in predictions if p["tier"] == "S"),
            "parlay_3leg": parlay,
            "games": predictions,
        }

    def _record_into_vault(
        self,
        vault: Optional[KnowledgeVault],
        match_id: str,
        sport: str,
        home_zh: str,
        away_zh: str,
        home_prob: float,
        away_prob: float,
        confidence: float,
        actual_home_win: int,
    ) -> None:
        if vault is None:
            return
        try:
            pred_payload = {
                "home_team": {"zh_name": home_zh},
                "away_team": {"zh_name": away_zh},
                "probabilities": {"home_win": home_prob, "away_win": away_prob, "draw": 0.0},
                "confidence_index": confidence,
                "factor_contributions": {},
                "weights_used": {},
                "factors": {},
            }
            vault.record_outcome(
                match_id=f"DAILY-{match_id}",
                sport=sport,
                prediction=pred_payload,
                actual_home_win=actual_home_win,
            )
        except Exception:
            pass

    def auto_grade_yesterday(
        self,
        sport: str,
        fetcher: SportsDataFetcher,
        engine: SportsMathEngine,
        vault: KnowledgeVault,
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        """Grade ONLY genuine pre-game pending predictions against real ESPN final scores (zero post-hoc backfill)."""
        sport = sport.lower()
        self._sync_from_github_snapshot(force=force_refresh)
        hist_pack = fetcher.fetch_real_historical_games(sport, days=21, force_refresh=force_refresh)
        real_games = [g for g in hist_pack["games"] if not g.get("is_draw", False)]
        now_iso = _utc_now_iso()

        newly_graded = 0
        vault_updates: List[Dict[str, Any]] = []

        with self._connect() as conn:
            pending_rows = conn.execute(
                "SELECT * FROM daily_predictions WHERE sport = ? AND status = 'pending'",
                (sport,),
            ).fetchall()

            for row in pending_rows:
                matched = next(
                    (
                        g
                        for g in real_games
                        if g["match_id"].endswith(f"-{row['event_id']}")
                        or (
                            g["home_id"] == row["home_id"]
                            and g["away_id"] == row["away_id"]
                            and abs((datetime.fromisoformat(g["date"]) - datetime.fromisoformat(row["game_date"])).days) <= 1
                        )
                    ),
                    None,
                )
                if matched:
                    actual_home_win = int(matched["actual_home_win"])
                    actual_winner_zh = matched["home_name"] if actual_home_win == 1 else matched["away_name"]
                    is_hit = (
                        1
                        if (
                            (row["pick_side"] == "home" and actual_home_win == 1)
                            or (row["pick_side"] == "away" and actual_home_win == 0)
                        )
                        else 0
                    )
                    score_str = f"{matched.get('home_score', '-')} - {matched.get('away_score', '-')}"
                    conn.execute(
                        """
                        UPDATE daily_predictions
                        SET status = 'graded', is_locked = 1,
                            locked_at = COALESCE(locked_at, tipoff_utc, updated_at),
                            final_score = ?, actual_winner_zh = ?, is_hit = ?, updated_at = ?
                        WHERE event_id = ?
                        """,
                        (score_str, actual_winner_zh, is_hit, now_iso, row["event_id"]),
                    )
                    newly_graded += 1
                    vault_updates.append(
                        {
                            "match_id": str(row["event_id"]),
                            "home_zh": row["home_zh"],
                            "away_zh": row["away_zh"],
                            "home_prob": float(row["home_prob"]),
                            "away_prob": float(row["away_prob"]),
                            "confidence": float(row["confidence"]),
                            "actual_home_win": actual_home_win,
                        }
                    )

        for item in vault_updates:
            self._record_into_vault(
                vault=vault,
                match_id=item["match_id"],
                sport=sport,
                home_zh=item["home_zh"],
                away_zh=item["away_zh"],
                home_prob=item["home_prob"],
                away_prob=item["away_prob"],
                confidence=item["confidence"],
                actual_home_win=item["actual_home_win"],
            )

        self._save_locked_snapshot()
        return self.get_grading_report(sport, newly_graded=newly_graded, data_source=hist_pack["source"])

    def get_grading_report(
        self,
        sport: str,
        newly_graded: int = 0,
        data_source: str = "live_espn_history",
    ) -> Dict[str, Any]:
        """Return yesterday's auto-graded summary and EXACT pre-game locked 3-leg parlay (zero substitution)."""
        sport = sport.lower()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM daily_predictions
                WHERE sport = ? AND status = 'graded' AND start_time_tw != game_date
                ORDER BY game_date DESC, confidence DESC
                LIMIT 500
                """,
                (sport,),
            ).fetchall()

            records = [dict(r) for r in rows]
            today_tw_iso = _tw_now().date().isoformat()
            latest_date = records[0]["game_date"] if records else None

            # Choose the parlay grading date strictly:
            # - If latest_date already has an immutable lock in daily_parlay_locks, ALWAYS use those exact 3 legs.
            # - If latest_date is TODAY with no lock yet (partial day finishing), show the latest completed past date
            #   so early games finishing one by one never keep substituting into the 3-leg parlay!
            parlay_date = latest_date
            y_ranked: List[Dict[str, Any]] = []
            if latest_date:
                lock_row = conn.execute(
                    "SELECT leg_event_ids_json FROM daily_parlay_locks WHERE sport = ? AND parlay_date = ?",
                    (sport, latest_date),
                ).fetchone()
                if not lock_row and latest_date >= today_tw_iso:
                    past_dates = sorted({r["game_date"] for r in records if r["game_date"] < today_tw_iso}, reverse=True)
                    if past_dates:
                        parlay_date = past_dates[0]
                        lock_row = conn.execute(
                            "SELECT leg_event_ids_json FROM daily_parlay_locks WHERE sport = ? AND parlay_date = ?",
                            (sport, parlay_date),
                        ).fetchone()

                if lock_row:
                    locked_eids: List[str] = json.loads(lock_row["leg_event_ids_json"])
                    for leid in locked_eids:
                        r = conn.execute(
                            "SELECT * FROM daily_predictions WHERE event_id = ? AND sport = ?",
                            (leid, sport),
                        ).fetchone()
                        if r:
                            y_ranked.append(dict(r))
                elif parlay_date:
                    # Legacy completed date without lock: freeze top-3 once so it never drifts again
                    date_games = [r for r in records if r["game_date"] == parlay_date]
                    y_ranked = sorted(
                        date_games,
                        key=lambda r: (self.GRADE_RANK.get(r["tier"], 0), r["pick_prob"], r["confidence"]),
                        reverse=True,
                    )[:3]
                    if len(y_ranked) >= 3 and parlay_date < today_tw_iso:
                        conn.execute(
                            """
                            INSERT OR IGNORE INTO daily_parlay_locks
                            (sport, parlay_date, leg_event_ids_json, locked_at)
                            VALUES (?, ?, ?, ?)
                            """,
                            (
                                sport,
                                parlay_date,
                                json.dumps([str(x["event_id"]) for x in y_ranked], ensure_ascii=False),
                                _utc_now_iso(),
                            ),
                        )

        total = len(records)
        total_hits = sum(1 for r in records if r["is_hit"] == 1)
        s_records = [r for r in records if r["tier"] == "S"]
        s_hits = sum(1 for r in s_records if r["is_hit"] == 1)

        yesterday_games = [r for r in records if r["game_date"] == parlay_date] if parlay_date else []
        y_hits = sum(1 for r in yesterday_games if r["is_hit"] == 1)
        y_s = [r for r in yesterday_games if r["tier"] == "S"]
        y_s_hits = sum(1 for r in y_s if r["is_hit"] == 1)

        y_parlay_graded = [r for r in y_ranked if r.get("status") == "graded"]
        y_parlay_hits = sum(1 for r in y_parlay_graded if r.get("is_hit") == 1)
        y_parlay_swept = len(y_ranked) == 3 and len(y_parlay_graded) == 3 and y_parlay_hits == 3

        return {
            "sport": sport,
            "data_source": data_source,
            "newly_graded": newly_graded,
            "latest_graded_date": latest_date,
            "summary": {
                "total_graded": total,
                "total_hits": total_hits,
                "overall_hit_rate": round((total_hits / max(1, total)) * 100.0, 1),
                "s_tier_total": len(s_records),
                "s_tier_hits": s_hits,
                "s_tier_hit_rate": round((s_hits / max(1, len(s_records))) * 100.0, 1) if s_records else 0.0,
                "yesterday_total": len(yesterday_games),
                "yesterday_hits": y_hits,
                "yesterday_hit_rate": round((y_hits / max(1, len(yesterday_games))) * 100.0, 1) if yesterday_games else 0.0,
                "yesterday_s_hits": y_s_hits,
                "yesterday_s_total": len(y_s),
                "yesterday_parlay_hits": y_parlay_hits,
                "yesterday_parlay_legs": len(y_ranked),
                "yesterday_parlay_swept": y_parlay_swept,
            },
            "yesterday_parlay": y_ranked,
            "records": records[:35],
        }
