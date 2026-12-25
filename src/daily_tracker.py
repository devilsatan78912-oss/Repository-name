"""Daily Prediction Board, Auto 3-Leg S-Tier Parlay Generator, and Automatic Yesterday Grading Log."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.config import VAULT_DB_PATH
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
    Persists daily pre-game predictions, builds the daily Auto 3-Leg S-Tier Parlay,
    and automatically grades yesterday's games against real ESPN completed scores.
    """

    GRADE_RANK = {"S": 3, "A": 2, "C": 1}

    def __init__(self, db_path: Path = VAULT_DB_PATH) -> None:
        self.db_path = db_path
        self.db = DatabaseClient(local_db_path=db_path)
        self._init_db()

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
                    pick_side TEXT NOT NULL,       -- 'home' | 'away'
                    pick_team_zh TEXT NOT NULL,
                    pick_prob REAL NOT NULL,
                    home_prob REAL NOT NULL,
                    away_prob REAL NOT NULL,
                    confidence REAL NOT NULL,
                    tier TEXT NOT NULL,            -- 'S' | 'A' | 'C'
                    status TEXT NOT NULL,          -- 'pending' | 'graded'
                    final_score TEXT,
                    actual_winner_zh TEXT,
                    is_hit INTEGER,                -- 1 | 0 | NULL
                    updated_at TEXT NOT NULL
                );
                """
            )

    def _build_parlay_3leg(self, games: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Select the Top 3 highest-grade (S-tier prioritized, then highest confidence) legs for a 3-leg parlay."""
        if not games:
            return {
                "available": False,
                "legs": [],
                "joint_prob_pct": 0.0,
                "avg_confidence": 0.0,
                "s_tier_count": 0,
                "strategy_note": "目前無足夠的明日賽程可組成 3 關串關。",
            }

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
        avg_conf = round(sum(l["confidence"] for l in legs) / len(legs), 1)
        if s_count == 3:
            note = "🔥 3 關全數為最高等級 S 級黃金精選盤！多因子高度共振，屬最佳串關配置（建議小單紀律配置）。"
        elif s_count >= 1:
            note = f"🔥 含 {s_count} 場最高等級 S 級盤，其餘由當日最高信心 A 級優勢盤補齊 3 關（建議小單配置）。"
        else:
            note = "⚠️ 本日賽程無 S 級極端實力差場次，系統自動挑選當日信心最高的前 3 場組成 3 關（建議極小單或觀望）。"

        return {
            "available": len(legs) >= 2,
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
        """Predict all upcoming/tomorrow games, persist them for tomorrow's auto-grading, and build 3-leg parlay."""
        sport = sport.lower()
        schedule = fetcher.get_live_schedule(sport)
        edges = fetcher.get_matchup_edges(sport)
        adj = vault.get_adaptive_adjustments(sport)

        predictions: List[Dict[str, Any]] = []
        now_iso = _utc_now_iso()

        with self._connect() as conn:
            for g in schedule:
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
                # Compute CLV vs real ESPN vig-removed market implied probability when available
                mkt_home_p = g.get("market_home_prob")
                clv_pct = None
                if mkt_home_p is not None:
                    mkt_pick_p = mkt_home_p if pick_side == "home" else round(100.0 - mkt_home_p, 1)
                    clv_pct = round(pick_prob - mkt_pick_p, 1)

                top_f = max(pred["factor_contributions"].items(), key=lambda kv: abs(kv[1]))
                item = {
                    "event_id": str(g["event_id"]),
                    "sport": sport,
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

                # Save/update pending prediction in SQLite so tomorrow we can auto-grade it
                game_date = _tw_now().date().isoformat()
                if g.get("day_tag") == "明日":
                    game_date = (_tw_now().date() + timedelta(days=1)).isoformat()
                elif g.get("day_tag") == "後天":
                    game_date = (_tw_now().date() + timedelta(days=2)).isoformat()

                conn.execute(
                    """
                    INSERT OR IGNORE INTO daily_predictions
                    (event_id, sport, game_date, start_time_tw, home_id, home_zh, away_id, away_zh,
                     pick_side, pick_team_zh, pick_prob, home_prob, away_prob, confidence, tier,
                     status, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                    """,
                    (
                        item["event_id"],
                        sport,
                        game_date,
                        item["start_time_tw"],
                        item["home_id"],
                        item["home_zh"],
                        item["away_id"],
                        item["away_zh"],
                        pick_side,
                        pick_team,
                        pick_prob,
                        h_p,
                        a_p,
                        item["confidence"],
                        tier,
                        now_iso,
                    ),
                )

        # Build 3-leg parlay prioritizing tomorrow's slate (or full upcoming slate if < 3 tomorrow games)
        tomorrow_only = [p for p in predictions if p["day_tag"] in ("今日", "明日")]
        parlay_pool = tomorrow_only if len(tomorrow_only) >= 3 else predictions
        parlay = self._build_parlay_3leg(parlay_pool)

        # Sort board: S -> A -> C, then pick_prob desc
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
        """Feed real graded ESPN match outcome back into Knowledge Vault for self-adaptive weight tuning."""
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
        """
        Automatically check ESPN real completed scores for recent/yesterday games,
        grade any pending predictions (without creating duplicates), feed real outcomes
        into Knowledge Vault, and backfill recent completed days if missing.
        """
        sport = sport.lower()
        hist_pack = fetcher.fetch_real_historical_games(sport, days=21, force_refresh=force_refresh)
        real_games = [g for g in hist_pack["games"] if not g.get("is_draw", False)]
        now_iso = _utc_now_iso()

        newly_graded = 0
        vault_updates: List[Dict[str, Any]] = []

        with self._connect() as conn:
            # 1. Grade any pending predictions that now have real final scores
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
                        SET status = 'graded', final_score = ?, actual_winner_zh = ?, is_hit = ?, updated_at = ?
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

            # 2. Ensure recent real finished games (last ~25 completed games) are graded with leak-free pre-game predictions
            #    STRICT deduplication: skip if already recorded under raw event_id, REAL-* id, or same teams within +-1 day!
            recent_finished = real_games[-25:]
            for g in recent_finished:
                eid = g["match_id"]
                raw_espn_id = eid.split("-")[-1] if "-" in eid else eid
                exists = conn.execute(
                    """
                    SELECT 1 FROM daily_predictions
                    WHERE event_id IN (?, ?)
                       OR (sport = ? AND home_id = ? AND away_id = ?
                           AND ABS(julianday(game_date) - julianday(?)) <= 1.1)
                    LIMIT 1
                    """,
                    (eid, raw_espn_id, sport, g["home_id"], g["away_id"], g["date"]),
                ).fetchone()
                if exists:
                    continue

                h_pre = g.get("home_pre_wr")
                a_pre = g.get("away_pre_wr")
                if h_pre is not None and a_pre is not None:
                    diff = (h_pre - a_pre) * 2.6 + (0.06 if sport == "basketball" else 0.08)
                else:
                    diff = 0.08
                p_home = 1.0 / (1.0 + math.exp(-max(-6.0, min(6.0, diff * 2.3))))
                h_prob = round(p_home * 100.0, 1)
                a_prob = round((1.0 - p_home) * 100.0, 1)

                if h_prob >= a_prob:
                    pick_side = "home"
                    pick_team = g["home_name"]
                    pick_prob = h_prob
                else:
                    pick_side = "away"
                    pick_team = g["away_name"]
                    pick_prob = a_prob

                gap = abs((h_pre - a_pre)) if (h_pre is not None and a_pre is not None) else 0.0
                if pick_prob >= 70.0 and gap >= 0.24:
                    tier = "S"
                    conf = round(min(94.0, 72.0 + (pick_prob - 65.0) * 0.9), 1)
                elif pick_prob >= 60.0:
                    tier = "A"
                    conf = round(min(82.0, 62.0 + (pick_prob - 55.0) * 0.8), 1)
                else:
                    tier = "C"
                    conf = round(54.0 + abs(pick_prob - 50.0) * 0.6, 1)

                actual_home_win = int(g["actual_home_win"])
                actual_winner_zh = g["home_name"] if actual_home_win == 1 else g["away_name"]
                is_hit = (
                    1
                    if ((pick_side == "home" and actual_home_win == 1) or (pick_side == "away" and actual_home_win == 0))
                    else 0
                )
                score_str = f"{g.get('home_score', '-')} - {g.get('away_score', '-')}"

                conn.execute(
                    """
                    INSERT OR IGNORE INTO daily_predictions
                    (event_id, sport, game_date, start_time_tw, home_id, home_zh, away_id, away_zh,
                     pick_side, pick_team_zh, pick_prob, home_prob, away_prob, confidence, tier,
                     status, final_score, actual_winner_zh, is_hit, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'graded', ?, ?, ?, ?)
                    """,
                    (
                        raw_espn_id,
                        sport,
                        g["date"],
                        g["date"],
                        g["home_id"],
                        g["home_name"],
                        g["away_id"],
                        g["away_name"],
                        pick_side,
                        pick_team,
                        pick_prob,
                        h_prob,
                        a_prob,
                        conf,
                        tier,
                        score_str,
                        actual_winner_zh,
                        is_hit,
                        now_iso,
                    ),
                )
                newly_graded += 1
                vault_updates.append(
                    {
                        "match_id": raw_espn_id,
                        "home_zh": g["home_name"],
                        "away_zh": g["away_name"],
                        "home_prob": h_prob,
                        "away_prob": a_prob,
                        "confidence": conf,
                        "actual_home_win": actual_home_win,
                    }
                )

        # Feed all newly graded real outcomes into Knowledge Vault (outside transaction to avoid SQLite lock)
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

        return self.get_grading_report(sport, newly_graded=newly_graded, data_source=hist_pack["source"])

    def get_grading_report(
        self,
        sport: str,
        newly_graded: int = 0,
        data_source: str = "live_espn_history",
    ) -> Dict[str, Any]:
        """Return yesterday's auto-graded summary, yesterday's 3-leg parlay result, and full record table."""
        sport = sport.lower()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM daily_predictions
                WHERE sport = ? AND status = 'graded'
                ORDER BY game_date DESC, confidence DESC
                LIMIT 60
                """,
                (sport,),
            ).fetchall()

        records = [dict(r) for r in rows]
        total = len(records)
        total_hits = sum(1 for r in records if r["is_hit"] == 1)
        s_records = [r for r in records if r["tier"] == "S"]
        s_hits = sum(1 for r in s_records if r["is_hit"] == 1)

        # Latest graded date = "昨日/最近完賽日"
        latest_date = records[0]["game_date"] if records else None
        yesterday_games = [r for r in records if r["game_date"] == latest_date] if latest_date else []
        y_hits = sum(1 for r in yesterday_games if r["is_hit"] == 1)
        y_s = [r for r in yesterday_games if r["tier"] == "S"]
        y_s_hits = sum(1 for r in y_s if r["is_hit"] == 1)

        # Reconstruct yesterday's top 3-leg parlay outcome
        y_ranked = sorted(
            yesterday_games,
            key=lambda r: (self.GRADE_RANK.get(r["tier"], 0), r["pick_prob"], r["confidence"]),
            reverse=True,
        )[:3]
        y_parlay_hits = sum(1 for r in y_ranked if r["is_hit"] == 1)
        y_parlay_swept = len(y_ranked) == 3 and y_parlay_hits == 3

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
