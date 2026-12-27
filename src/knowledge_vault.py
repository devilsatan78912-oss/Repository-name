"""Knowledge Vault: Cloud Turso / Local SQLite + zlib storage with Statistical Brake & Shadow Mode A/B Governance."""

from __future__ import annotations

import json
import math
import zlib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.config import (
    MAX_SINGLE_WEIGHT_STEP,
    MAX_TOTAL_WEIGHT_DRIFT,
    MIN_SAMPLES_FOR_ADAPTATION,
    SHADOW_EVAL_WINDOW,
    VAULT_DB_PATH,
)
from src.db import DatabaseClient


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _compress_json(obj: Any) -> bytes:
    raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    return zlib.compress(raw, level=6)


def _decompress_json(blob: Optional[bytes]) -> Any:
    if not blob:
        return {}
    return json.loads(zlib.decompress(blob).decode("utf-8"))


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-20.0, min(20.0, x))))


class KnowledgeVault:
    """
    Persistent self-learning vault with institutional quant safeguards:
    1. Cloud Turso Edge SQLite (or local SQLite fallback) + zlib compression.
    2. Statistical Brake: requires >= MIN_SAMPLES_FOR_ADAPTATION samples, decaying learning rate,
       and strict ±1.5% single-step clamping to prevent overfitting to short-term upsets.
    3. Shadow Mode A/B Testing: candidate weight adjustments run virtually alongside production
       weights for SHADOW_EVAL_WINDOW games and are ONLY promoted if shadow Brier Score beats
       production Brier Score.
    """

    ROOT_CAUSE_WEIGHT_ADJUSTMENTS: Dict[str, Dict[str, float]] = {
        "賽前臨時輪休/傷兵未及時更新": {"injury_set": 0.015, "base_rating": -0.010, "schedule_fatigue": 0.008},
        "主客場權重過高導致低估客隊": {"venue": -0.014, "home_away_split": -0.008, "base_rating": 0.012},
        "背靠背賽程疲勞低估": {"schedule_fatigue": 0.015, "base_rating": -0.010},
        "低比分賽事受突發紅牌/失誤影響": {"matchup_graph": 0.010, "venue": -0.008},
        "近期戰術狀態轉移失真": {"markov_form": -0.012, "matchup_graph": 0.010},
        "對位互剋低估關鍵防守壓制": {"matchup_graph": 0.014, "base_rating": -0.008},
    }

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
                    category TEXT NOT NULL,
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

                CREATE TABLE IF NOT EXISTS shadow_experiments (
                    sport TEXT PRIMARY KEY,
                    status TEXT NOT NULL,            -- 'observing' | 'promoted' | 'rejected'
                    candidate_deltas_json TEXT NOT NULL,
                    rationale TEXT NOT NULL,
                    eval_samples INTEGER NOT NULL DEFAULT 0,
                    prod_brier_sum REAL NOT NULL DEFAULT 0.0,
                    shadow_brier_sum REAL NOT NULL DEFAULT 0.0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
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
        if explicit_cause:
            cause = explicit_cause
        else:
            contrib = prediction.get("factor_contributions", {})
            if abs(contrib.get("venue", 0.0)) >= 4.5:
                cause = "主客場權重過高導致低估客隊"
            elif abs(contrib.get("schedule_fatigue", 0.0)) >= 3.5:
                cause = "背靠背賽程疲勞低估"
            elif abs(contrib.get("markov_form", 0.0)) >= 4.0:
                cause = "近期戰術狀態轉移失真"
            elif abs(contrib.get("injury_set", 0.0)) < 1.0:
                cause = "賽前臨時輪休/傷兵未及時更新"
            elif sport == "soccer":
                cause = "低比分賽事受突發紅牌/失誤影響"
            else:
                cause = "對位互剋低估關鍵防守壓制"

        lesson_map = {
            "賽前臨時輪休/傷兵未及時更新": "提議微調傷兵集合折損權重（送入影子測試驗證，受 ±1.5% 統計煞車保護）。",
            "主客場權重過高導致低估客隊": "提議收斂主場環境與主客分拆加成（需通過影子測試 Brier 驗證才上線）。",
            "背靠背賽程疲勞低估": "提議調升 B2B 疲勞權重並強化強隊連戰過濾。",
            "低比分賽事受突發紅牌/失誤影響": "降低單場主場偏誤並強化球員對位圖與卜瓦松和局校準。",
            "近期戰術狀態轉移失真": "適度收斂馬可夫鏈連勝動能權重，避免短樣本連勝過度外推。",
            "對位互剋低估關鍵防守壓制": "提議小幅調升有向加權圖互剋權重，經影子模式驗證後生效。",
        }
        return cause, lesson_map.get(cause, "已記錄失準特徵並納入統計煞車觀察池。")

    def _evaluate_shadow_experiment(
        self,
        sport: str,
        prediction: Dict[str, Any],
        actual_home_win: int,
        prod_brier: float,
    ) -> None:
        """
        Evaluate active Shadow Mode candidate weights virtually on this finished game.
        Auto-promotes candidate weights ONLY after SHADOW_EVAL_WINDOW games if shadow Brier < prod Brier.
        """
        with self._connect() as conn:
            exp = conn.execute(
                "SELECT * FROM shadow_experiments WHERE sport = ? AND status = 'observing'",
                (sport,),
            ).fetchone()
            if not exp:
                return

            candidate_deltas: Dict[str, float] = json.loads(exp["candidate_deltas_json"])
            factors = prediction.get("factors") or {}
            # Re-score virtually using candidate delta shift on available factor scores
            p_prod = max(0.02, min(0.98, prediction["probabilities"]["home_win"] / 100.0))
            base_logit = math.log(p_prod / (1.0 - p_prod))
            delta_logit = 0.0
            for fname, d_w in candidate_deltas.items():
                f_score = (factors.get(fname) or {}).get("score", 0.0)
                delta_logit += d_w * float(f_score) * 2.35
            p_shadow = max(0.02, min(0.98, _sigmoid(base_logit + delta_logit)))
            shadow_brier = round((p_shadow - actual_home_win) ** 2, 4)

            new_n = int(exp["eval_samples"]) + 1
            new_prod_sum = float(exp["prod_brier_sum"]) + prod_brier
            new_shadow_sum = float(exp["shadow_brier_sum"]) + shadow_brier
            now = _utc_now()

            if new_n >= SHADOW_EVAL_WINDOW:
                avg_prod = new_prod_sum / new_n
                avg_shadow = new_shadow_sum / new_n
                if avg_shadow < avg_prod - 0.002:
                    # Shadow beat Production! Promote bounded deltas to live adaptive_rules
                    current_adj = self.get_adaptive_adjustments(sport)
                    for fname, step in candidate_deltas.items():
                        new_val = round(
                            max(-MAX_TOTAL_WEIGHT_DRIFT, min(MAX_TOTAL_WEIGHT_DRIFT, current_adj.get(fname, 0.0) + step)),
                            4,
                        )
                        rationale = (
                            f"✅ 通過影子測試 ({new_n} 場：Shadow Brier {avg_shadow:.4f} < Prod {avg_prod:.4f}) 正式晉升 {step:+.3f}"
                        )
                        conn.execute(
                            """
                            INSERT OR REPLACE INTO adaptive_rules (sport, factor_name, weight_delta, rationale, updated_at)
                            VALUES (?, ?, ?, ?, ?)
                            """,
                            (sport, fname, new_val, rationale, now),
                        )
                    conn.execute(
                        """
                        UPDATE shadow_experiments
                        SET status = 'promoted', eval_samples = ?, prod_brier_sum = ?, shadow_brier_sum = ?, updated_at = ?
                        WHERE sport = ?
                        """,
                        (new_n, round(new_prod_sum, 4), round(new_shadow_sum, 4), now, sport),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE shadow_experiments
                        SET status = 'rejected', eval_samples = ?, prod_brier_sum = ?, shadow_brier_sum = ?, updated_at = ?
                        WHERE sport = ?
                        """,
                        (new_n, round(new_prod_sum, 4), round(new_shadow_sum, 4), now, sport),
                    )
            else:
                conn.execute(
                    """
                    UPDATE shadow_experiments
                    SET eval_samples = ?, prod_brier_sum = ?, shadow_brier_sum = ?, updated_at = ?
                    WHERE sport = ?
                    """,
                    (new_n, round(new_prod_sum, 4), round(new_shadow_sum, 4), now, sport),
                )

    def _propose_shadow_candidate(self, sport: str) -> None:
        """
        Statistical Brake + Learning Rate Decay:
        - Requires >= MIN_SAMPLES_FOR_ADAPTATION total graded samples before proposing new candidate weights.
        - Applies decaying learning rate eta = 1 / sqrt(N / MIN_SAMPLES) and clamps each step to ±MAX_SINGLE_WEIGHT_STEP.
        - Writes proposal into `shadow_experiments` (observing) instead of mutating live production weights!
        """
        with self._connect() as conn:
            total_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM vault_records WHERE sport = ?",
                (sport,),
            ).fetchone()
            total_n = int(total_row["cnt"]) if total_row else 0
            if total_n < MIN_SAMPLES_FOR_ADAPTATION:
                return

            # Do not overwrite an actively observing shadow test, and enforce cooldown
            # so a completed shadow experiment stays visible for at least SHADOW_EVAL_WINDOW new games
            existing_exp = conn.execute(
                "SELECT status, eval_samples FROM shadow_experiments WHERE sport = ?",
                (sport,),
            ).fetchone()
            if existing_exp:
                if existing_exp["status"] == "observing":
                    return
                last_n_row = conn.execute(
                    "SELECT value FROM vault_meta WHERE key = ?",
                    (f"shadow_last_n_{sport}",),
                ).fetchone()
                last_n = int(last_n_row["value"]) if last_n_row else 0
                if total_n - last_n < SHADOW_EVAL_WINDOW:
                    return

            err_rows = conn.execute(
                """
                SELECT root_cause FROM vault_records
                WHERE sport = ? AND category = 'error_postmortem' AND root_cause IS NOT NULL
                ORDER BY id DESC LIMIT 40
                """,
                (sport,),
            ).fetchall()
            if len(err_rows) < 5:
                return

            counts = Counter(r["root_cause"] for r in err_rows)
            total_errs = sum(counts.values())
            # Decaying learning rate to stabilize weights as sample size grows
            lr_decay = 1.0 / math.sqrt(max(1.0, total_n / float(MIN_SAMPLES_FOR_ADAPTATION)))

            deltas: Dict[str, float] = {}
            for cause, cnt in counts.items():
                ratio = cnt / max(1, total_errs)
                for factor, step in self.ROOT_CAUSE_WEIGHT_ADJUSTMENTS.get(cause, {}).items():
                    deltas[factor] = deltas.get(factor, 0.0) + step * ratio * lr_decay

            clamped = {
                k: round(max(-MAX_SINGLE_WEIGHT_STEP, min(MAX_SINGLE_WEIGHT_STEP, v)), 4)
                for k, v in deltas.items()
                if abs(v) >= 0.002
            }
            if not clamped:
                return

            top_cause = counts.most_common(1)[0][0]
            now = _utc_now()
            rationale = (
                f"累積 {total_n} 場達統計門檻（學習率衰減 η={lr_decay:.2f}，主因：{top_cause}），進入 {SHADOW_EVAL_WINDOW} 場影子測試觀察"
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO shadow_experiments
                (sport, status, candidate_deltas_json, rationale, eval_samples, prod_brier_sum, shadow_brier_sum, created_at, updated_at)
                VALUES (?, 'observing', ?, ?, 0, 0.0, 0.0, ?, ?)
                """,
                (sport, json.dumps(clamped, ensure_ascii=False), rationale, now, now),
            )
            conn.execute(
                "INSERT OR REPLACE INTO vault_meta (key, value) VALUES (?, ?)",
                (f"shadow_last_n_{sport}", str(total_n + SHADOW_EVAL_WINDOW)),
            )

    def record_outcome(
        self,
        match_id: str,
        sport: str,
        prediction: Dict[str, Any],
        actual_home_win: int,
        explicit_cause: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Record a finished match, update Shadow Mode A/B evaluation, and check Statistical Brake."""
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
            lesson = "常規命中樣本，持續累積統計門檻與校準數據。"

        matchup = f"{prediction['home_team']['zh_name']} vs {prediction['away_team']['zh_name']}"
        compressed_features = _compress_json(
            {
                "factor_contributions": prediction.get("factor_contributions", {}),
                "weights_used": prediction.get("weights_used", {}),
                "venue_notes": prediction.get("factors", {}).get("venue", {}).get("notes", []),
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

        # Step 1: Score active Shadow Mode experiment if running
        self._evaluate_shadow_experiment(sport, prediction, actual_home_win, brier_error)
        # Step 2: Only propose a new Shadow Mode candidate when Statistical Brake (>= 50 samples) allows
        if category == "error_postmortem":
            self._propose_shadow_candidate(sport)

        return {
            "match_id": match_id,
            "category": category,
            "is_hit": is_hit,
            "brier_error": brier_error,
            "root_cause": root_cause,
            "lesson": lesson,
        }

    def get_adaptive_adjustments(self, sport: str) -> Dict[str, float]:
        """Return Shadow-Mode-verified live weight deltas for math_engine.py; empty dict on cold start."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT factor_name, weight_delta FROM adaptive_rules WHERE sport = ?",
                (sport.lower(),),
            ).fetchall()
        return {r["factor_name"]: float(r["weight_delta"]) for r in rows}

    def seed_initial_records_if_empty(self, fetcher: Any, engine: Any) -> int:
        """
        Seed each sport independently if empty, preferring REAL ESPN completed historical games
        so Basketball/Baseball/Soccer never collide and Basketball immediately runs live
        Statistical Brake + Shadow Mode A/B evaluation on real NBA outcomes.
        """
        inserted = 0
        for sport in ("basketball", "baseball", "soccer"):
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM vault_records WHERE sport = ?",
                    (sport,),
                ).fetchone()
                count = int(row["cnt"]) if row else 0
            if count > 0:
                continue

            edges = fetcher.get_matchup_edges(sport)
            hist_pack = fetcher.fetch_real_historical_games(sport, days=30, force_refresh=False)
            raw_games = [g for g in hist_pack.get("games", []) if not g.get("is_draw", False)]
            limit = 62 if sport == "basketball" else (30 if sport == "soccer" else 24)
            selected = raw_games[-limit:]

            for m in selected:
                try:
                    home = fetcher.get_team(sport, m["home_id"])
                    away = fetcher.get_team(sport, m["away_id"])
                    pred = engine.predict_match(sport, home, away, edges)
                except ValueError:
                    # Lightweight fallback for historical opponent not in current live team map
                    h_pre = m.get("home_pre_wr")
                    a_pre = m.get("away_pre_wr")
                    diff = ((h_pre - a_pre) * 2.1 + 0.08) if (h_pre is not None and a_pre is not None) else 0.08
                    p_home = round(100.0 / (1.0 + math.exp(-max(-3.0, min(3.0, diff)))), 1)
                    pred = {
                        "home_team": {"zh_name": m.get("home_name", m["home_id"])},
                        "away_team": {"zh_name": m.get("away_name", m["away_id"])},
                        "probabilities": {"home_win": p_home, "away_win": round(100.0 - p_home, 1), "draw": 0.0},
                        "confidence_index": round(min(85.0, 56.0 + abs(p_home - 50.0) * 1.1), 1),
                        "factor_contributions": {},
                        "weights_used": {},
                        "factors": {},
                    }
                self.record_outcome(
                    match_id=m["match_id"],
                    sport=sport,
                    prediction=pred,
                    actual_home_win=int(m["actual_home_win"]),
                    explicit_cause=m.get("surprise_event"),
                )
                inserted += 1
        return inserted

    def get_summary(self, sport: Optional[str] = None) -> Dict[str, Any]:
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
                shadow_rows = conn.execute(
                    "SELECT * FROM shadow_experiments WHERE sport = ?",
                    (sport.lower(),),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM vault_records ORDER BY id DESC").fetchall()
                rule_rows = conn.execute("SELECT * FROM adaptive_rules ORDER BY sport, factor_name").fetchall()
                shadow_rows = conn.execute("SELECT * FROM shadow_experiments ORDER BY sport").fetchall()

            meta_row = conn.execute(
                "SELECT value FROM vault_meta WHERE key = 'last_distillation'"
            ).fetchone()

        total = len(rows)
        hits = sum(
            1
            for r in rows
            if (1 if float(r["predicted_home_prob"]) >= 50.0 else 0) == int(r["actual_home_win"])
        )
        avg_brier = round(sum(float(r["brier_error"]) for r in rows) / max(1, total), 4)

        verified_hits: List[Dict[str, Any]] = []
        post_mortems: List[Dict[str, Any]] = []
        cause_counter: Counter[str] = Counter()
        sport_counts: Counter[str] = Counter()

        for r in rows:
            sport_counts[r["sport"]] += 1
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

        db_size_kb = (
            round(self.db_path.stat().st_size / 1024.0, 2)
            if (not self.db.is_cloud and self.db_path.exists())
            else 0.0
        )

        shadow_list = []
        for sr in shadow_rows:
            n_eval = max(1, int(sr["eval_samples"]))
            shadow_list.append(
                {
                    "sport": sr["sport"],
                    "status": sr["status"],
                    "candidate_deltas": json.loads(sr["candidate_deltas_json"]),
                    "rationale": sr["rationale"],
                    "eval_samples": int(sr["eval_samples"]),
                    "eval_target": SHADOW_EVAL_WINDOW,
                    "prod_avg_brier": round(float(sr["prod_brier_sum"]) / n_eval, 4) if int(sr["eval_samples"]) > 0 else None,
                    "shadow_avg_brier": round(float(sr["shadow_brier_sum"]) / n_eval, 4) if int(sr["eval_samples"]) > 0 else None,
                    "updated_at": sr["updated_at"],
                }
            )

        brake_sports = [sport.lower()] if sport else ["basketball", "baseball", "soccer"]
        brake_status = [
            {
                "sport": sp,
                "samples": sport_counts[sp],
                "min_required": MIN_SAMPLES_FOR_ADAPTATION,
                "unlocked": sport_counts[sp] >= MIN_SAMPLES_FOR_ADAPTATION,
                "lr_decay": round(1.0 / math.sqrt(max(1.0, sport_counts[sp] / float(MIN_SAMPLES_FOR_ADAPTATION))), 3),
            }
            for sp in brake_sports
        ]

        return {
            "total_predictions": total,
            "hit_rate": round((hits / max(1, total)) * 100, 1),
            "avg_brier_score": avg_brier,
            "verified_hits_count": sum(1 for r in rows if r["category"] == "verified_hit"),
            "post_mortem_count": sum(1 for r in rows if r["category"] == "error_postmortem"),
            "db_size_kb": db_size_kb,
            "db_backend": self.db.get_backend_info(),
            "compression": "Turso Edge SQLite / Local SQLite + zlib (level 6)",
            "governance": {
                "min_samples_for_adaptation": MIN_SAMPLES_FOR_ADAPTATION,
                "max_single_step_pct": round(MAX_SINGLE_WEIGHT_STEP * 100, 1),
                "max_total_drift_pct": round(MAX_TOTAL_WEIGHT_DRIFT * 100, 1),
                "shadow_eval_window": SHADOW_EVAL_WINDOW,
                "brake_by_sport": brake_status,
                "shadow_experiments": shadow_list,
            },
            "cause_breakdown": [{"cause": c, "count": n} for c, n in cause_counter.most_common()],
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
        pruned_count = 0
        with self._connect() as conn:
            for sport in ("basketball", "baseball", "soccer"):
                stale = conn.execute(
                    """
                    SELECT id FROM vault_records
                    WHERE sport = ? AND category = 'standard'
                    ORDER BY id DESC LIMIT -1 OFFSET 15
                    """,
                    (sport,),
                ).fetchall()
                if stale:
                    ids = [(r["id"],) for r in stale]
                    conn.executemany("DELETE FROM vault_records WHERE id = ?", ids)
                    pruned_count += len(ids)

        if not self.db.is_cloud and pruned_count > 0:
            with self._connect() as vconn:
                vconn.execute("VACUUM")

        for sport in ("basketball", "baseball", "soccer"):
            self._propose_shadow_candidate(sport)

        summary = self.get_summary()
        if ai_analyst is not None:
            report = ai_analyst.generate_vault_distillation(summary)
        else:
            report = {"provider": "rule_engine", "summary": "已完成知識寶庫瘦身與統計煞車/影子測試檢核。"}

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
        summary = self.get_summary()
        summary["exported_at"] = _utc_now()
        return summary
