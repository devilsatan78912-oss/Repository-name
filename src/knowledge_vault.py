"""Knowledge Vault: SQLite + zlib compressed storage for Verified Hits, Error Post-Mortems, and Self-Adaptive Rules."""

from __future__ import annotations

import json
import sqlite3
import zlib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.config import VAULT_DB_PATH


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _compress_json(obj: Any) -> bytes:
    raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    return zlib.compress(raw, level=6)


def _decompress_json(blob: Optional[bytes]) -> Any:
    if not blob:
        return {}
    return json.loads(zlib.decompress(blob).decode("utf-8"))


class KnowledgeVault:
    """Persistent self-learning vault storing verified hits, error post-mortems, and adaptive weight rules."""

    ROOT_CAUSE_WEIGHT_ADJUSTMENTS: Dict[str, Dict[str, float]] = {
        "賽前臨時輪休/傷兵未及時更新": {"injury_set": 0.035, "base_rating": -0.020, "schedule_fatigue": 0.012},
        "主客場權重過高導致低估客隊": {"venue": -0.028, "home_away_split": -0.015, "base_rating": 0.022},
        "背靠背賽程疲勞低估": {"schedule_fatigue": 0.032, "base_rating": -0.018},
        "低比分賽事受突發紅牌/失誤影響": {"matchup_graph": 0.020, "venue": -0.015},
        "近期戰術狀態轉移失真": {"markov_form": -0.025, "matchup_graph": 0.020},
        "對位互剋低估關鍵防守壓制": {"matchup_graph": 0.030, "base_rating": -0.015},
    }

    def __init__(self, db_path: Path = VAULT_DB_PATH) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS vault_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    match_id TEXT UNIQUE,
                    created_at TEXT NOT NULL,
                    sport TEXT NOT NULL,
                    matchup TEXT NOT NULL,
                    predicted_home_prob REAL NOT NULL,
                    actual_home_win INTEGER NOT NULL,
                    confidence REAL NOT NULL,
                    brier_error REAL NOT NULL,
                    category TEXT NOT NULL, -- 'verified_hit' | 'error_postmortem' | 'standard'
                    root_cause TEXT,
                    lesson TEXT,
                    features_zlib BLOB NOT NULL
                );

                CREATE TABLE IF NOT EXISTS adaptive_rules (
                    sport TEXT NOT NULL,
                    factor_name TEXT NOT NULL,
                    weight_delta REAL NOT NULL,
                    rationale TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (sport, factor_name)
                );

                CREATE TABLE IF NOT EXISTS vault_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

    def _diagnose_error(
        self,
        sport: str,
        prediction: Dict[str, Any],
        actual_home_win: int,
        explicit_cause: Optional[str] = None,
    ) -> tuple[str, str]:
        """Automatically infer why a prediction missed based on factor contributions."""
        if explicit_cause:
            cause = explicit_cause
        else:
            contrib = prediction.get("factor_contributions", {})
            if abs(contrib.get("venue", 0.0)) >= 4.5:
                cause = "主客場權重過高導致低估客隊"
            elif abs(contrib.get("markov_form", 0.0)) >= 4.0:
                cause = "近期戰術狀態轉移失真"
            elif abs(contrib.get("injury_set", 0.0)) < 1.0:
                cause = "賽前臨時輪休/傷兵未及時更新"
            elif sport == "soccer":
                cause = "低比分賽事受突發紅牌/失誤影響"
            else:
                cause = "對位互剋低估關鍵防守壓制"

        lesson_map = {
            "賽前臨時輪休/傷兵未及時更新": "提高傷兵集合折損 (VORP + 組合懲罰) 權重，並強化賽前 30 分鐘排程監控。",
            "主客場權重過高導致低估客隊": "下調主場環境加成權重，避免過度高估強勢主場對高 Elo 客隊的壓制。",
            "低比分賽事受突發紅牌/失誤影響": "降低單場主場偏誤並強化球員對位圖與卜瓦松和局區間校準。",
            "近期戰術狀態轉移失真": "適度收斂馬可夫鏈連勝動能權重，避免短樣本連勝過度外推。",
            "對位互剋低估關鍵防守壓制": "調升有向加權圖互剋矩陣權重，放大核心對位鎖防影響力。",
        }
        return cause, lesson_map.get(cause, "已記錄失準特徵並納入下一輪權重校準。")

    def record_outcome(
        self,
        match_id: str,
        sport: str,
        prediction: Dict[str, Any],
        actual_home_win: int,
        explicit_cause: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Record a finished match into the vault and update adaptive rules if needed."""
        p_home = prediction["probabilities"]["home_win"] / 100.0
        confidence = float(prediction.get("confidence_index", 60.0))
        predicted_home_win = 1 if p_home >= 0.5 else 0
        is_hit = predicted_home_win == actual_home_win
        brier_error = round((p_home - actual_home_win) ** 2, 4)

        root_cause = None
        lesson = None
        if is_hit and confidence >= 65.0 and brier_error <= 0.18:
            category = "verified_hit"
            lesson = "高信心黃金命中盤：各離散數學因子方向一致，保留當前特徵權重配置。"
        elif not is_hit or brier_error >= 0.28:
            category = "error_postmortem"
            root_cause, lesson = self._diagnose_error(sport, prediction, actual_home_win, explicit_cause)
        else:
            category = "standard"
            lesson = "常規命中樣本，持續累積校準統計。"

        matchup = f"{prediction['home_team']['zh_name']} vs {prediction['away_team']['zh_name']}"
        compressed_features = _compress_json(
            {
                "factor_contributions": prediction.get("factor_contributions", {}),
                "weights_used": prediction.get("weights_used", {}),
                "venue_notes": prediction.get("factors", {}).get("venue", {}).get("notes", []),
                "markov_home": prediction.get("factors", {}).get("markov_form", {}).get("home_markov", {}).get("current_state"),
                "markov_away": prediction.get("factors", {}).get("markov_form", {}).get("away_markov", {}).get("current_state"),
            }
        )

        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO vault_records
                (match_id, created_at, sport, matchup, predicted_home_prob, actual_home_win,
                 confidence, brier_error, category, root_cause, lesson, features_zlib)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    match_id,
                    _utc_now(),
                    sport,
                    matchup,
                    round(p_home * 100, 1),
                    int(actual_home_win),
                    confidence,
                    brier_error,
                    category,
                    root_cause,
                    lesson,
                    compressed_features,
                ),
            )

        if category == "error_postmortem":
            self._recompute_adaptive_rules(sport)

        return {
            "match_id": match_id,
            "category": category,
            "is_hit": is_hit,
            "brier_error": brier_error,
            "root_cause": root_cause,
            "lesson": lesson,
        }

    def _recompute_adaptive_rules(self, sport: str) -> None:
        """Aggregate error post-mortems for a sport and update bounded self-adaptive weight deltas."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT root_cause FROM vault_records
                WHERE sport = ? AND category = 'error_postmortem' AND root_cause IS NOT NULL
                ORDER BY id DESC LIMIT 40
                """,
                (sport,),
            ).fetchall()

            if not rows:
                return

            counts = Counter(r["root_cause"] for r in rows)
            total_errs = sum(counts.values())
            deltas: Dict[str, float] = {
                "base_rating": 0.0,
                "venue": 0.0,
                "schedule_fatigue": 0.0,
                "home_away_split": 0.0,
                "matchup_graph": 0.0,
                "injury_set": 0.0,
                "markov_form": 0.0,
            }

            for cause, cnt in counts.items():
                ratio = cnt / max(1, total_errs)
                for factor, step in self.ROOT_CAUSE_WEIGHT_ADJUSTMENTS.get(cause, {}).items():
                    deltas[factor] += step * min(1.5, ratio * 2.0)

            now = _utc_now()
            top_cause = counts.most_common(1)[0][0]
            for factor, delta in deltas.items():
                bounded = round(max(-0.06, min(0.06, delta)), 4)
                if abs(bounded) < 0.002:
                    continue
                rationale = f"依據近 {total_errs} 筆失準復盤（主因：{top_cause}）自動微調 {bounded:+.3f}"
                conn.execute(
                    """
                    INSERT OR REPLACE INTO adaptive_rules (sport, factor_name, weight_delta, rationale, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (sport, factor, bounded, rationale, now),
                )

    def get_adaptive_adjustments(self, sport: str) -> Dict[str, float]:
        """Return learned weight deltas for math_engine.py; empty dict on cold start."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT factor_name, weight_delta FROM adaptive_rules WHERE sport = ?",
                (sport.lower(),),
            ).fetchall()
        return {r["factor_name"]: float(r["weight_delta"]) for r in rows}

    def seed_initial_records_if_empty(self, fetcher: Any, engine: Any) -> int:
        """Populate initial historical verified hits & post-mortems on first startup."""
        with self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM vault_records").fetchone()[0]
        if count > 0:
            return 0

        inserted = 0
        for sport in ("basketball", "baseball", "soccer"):
            hist = fetcher.get_historical_matches(sport, days=45)[:14]
            edges = fetcher.get_matchup_edges(sport)
            for m in hist:
                home = fetcher.get_team(sport, m["home_id"])
                away = fetcher.get_team(sport, m["away_id"])
                pred = engine.predict_match(sport, home, away, edges)
                self.record_outcome(
                    match_id=m["match_id"],
                    sport=sport,
                    prediction=pred,
                    actual_home_win=m["actual_home_win"],
                    explicit_cause=m.get("surprise_event"),
                )
                inserted += 1
        return inserted

    def get_summary(self, sport: Optional[str] = None) -> Dict[str, Any]:
        """Return full Knowledge Vault dashboard statistics, hits, post-mortems, and rules."""
        with self._connect() as conn:
            if sport:
                rows = conn.execute(
                    "SELECT * FROM vault_records WHERE sport = ? ORDER BY id DESC",
                    (sport.lower(),),
                ).fetchall()
                rule_rows = conn.execute(
                    "SELECT * FROM adaptive_rules WHERE sport = ? ORDER BY sport, factor_name",
                    (sport.lower(),),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM vault_records ORDER BY id DESC").fetchall()
                rule_rows = conn.execute("SELECT * FROM adaptive_rules ORDER BY sport, factor_name").fetchall()

            meta_row = conn.execute(
                "SELECT value FROM vault_meta WHERE key = 'last_distillation'"
            ).fetchone()

        total = len(rows)
        hits = sum(
            1
            for r in rows
            if (1 if r["predicted_home_prob"] >= 50.0 else 0) == r["actual_home_win"]
        )
        avg_brier = round(sum(r["brier_error"] for r in rows) / max(1, total), 4)

        verified_hits: List[Dict[str, Any]] = []
        post_mortems: List[Dict[str, Any]] = []
        cause_counter: Counter[str] = Counter()

        for r in rows:
            item = {
                "id": r["id"],
                "match_id": r["match_id"],
                "created_at": r["created_at"],
                "sport": r["sport"],
                "matchup": r["matchup"],
                "predicted_home_prob": r["predicted_home_prob"],
                "actual_home_win": r["actual_home_win"],
                "confidence": r["confidence"],
                "brier_error": r["brier_error"],
                "root_cause": r["root_cause"],
                "lesson": r["lesson"],
                "features": _decompress_json(r["features_zlib"]),
            }
            if r["category"] == "verified_hit" and len(verified_hits) < 12:
                verified_hits.append(item)
            elif r["category"] == "error_postmortem":
                if r["root_cause"]:
                    cause_counter[r["root_cause"]] += 1
                if len(post_mortems) < 12:
                    post_mortems.append(item)

        db_size_kb = round(self.db_path.stat().st_size / 1024.0, 2) if self.db_path.exists() else 0.0

        return {
            "total_predictions": total,
            "hit_rate": round((hits / max(1, total)) * 100, 1),
            "avg_brier_score": avg_brier,
            "verified_hits_count": sum(1 for r in rows if r["category"] == "verified_hit"),
            "post_mortem_count": sum(1 for r in rows if r["category"] == "error_postmortem"),
            "db_size_kb": db_size_kb,
            "compression": "SQLite + zlib (level 6)",
            "cause_breakdown": [
                {"cause": c, "count": n} for c, n in cause_counter.most_common()
            ],
            "verified_hits": verified_hits,
            "error_postmortems": post_mortems,
            "adaptive_rules": [
                {
                    "sport": r["sport"],
                    "factor_name": r["factor_name"],
                    "weight_delta": r["weight_delta"],
                    "rationale": r["rationale"],
                    "updated_at": r["updated_at"],
                }
                for r in rule_rows
            ],
            "last_distillation": json.loads(meta_row["value"]) if meta_row else None,
        }

    def distill_and_prune(self, ai_analyst: Any = None) -> Dict[str, Any]:
        """
        Execute one-click Knowledge Vault distillation & pruning:
        1. Prune low-signal 'standard' records beyond the latest 15 per sport.
        2. Recompute adaptive rules across all sports.
        3. Generate an AI (or structured rule-based) executive distillation summary.
        """
        pruned_count = 0
        with self._connect() as conn:
            for sport in ("basketball", "baseball", "soccer"):
                stale = conn.execute(
                    """
                    SELECT id FROM vault_records
                    WHERE sport = ? AND category = 'standard'
                    ORDER BY id DESC LIMIT -1 OFFSET 8
                    """,
                    (sport,),
                ).fetchall()
                if stale:
                    ids = [(r["id"],) for r in stale]
                    conn.executemany("DELETE FROM vault_records WHERE id = ?", ids)
                    pruned_count += len(ids)
            conn.execute("VACUUM")

        for sport in ("basketball", "baseball", "soccer"):
            self._recompute_adaptive_rules(sport)

        summary = self.get_summary()
        if ai_analyst is not None:
            report = ai_analyst.generate_vault_distillation(summary)
        else:
            report = {
                "provider": "rule_engine",
                "summary": "已完成知識寶庫瘦身與規則重算。",
            }

        distill_record = {
            "distilled_at": _utc_now(),
            "pruned_records": pruned_count,
            "provider": report.get("provider", "rule_engine"),
            "report": report.get("summary", ""),
        }
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO vault_meta (key, value) VALUES ('last_distillation', ?)",
                (json.dumps(distill_record, ensure_ascii=False),),
            )
        return distill_record

    def export_json(self) -> Dict[str, Any]:
        """Export full decompressed Knowledge Vault snapshot as JSON-serializable dict."""
        summary = self.get_summary()
        summary["exported_at"] = _utc_now()
        return summary
