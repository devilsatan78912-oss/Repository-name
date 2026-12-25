"""Historical Backtesting Engine: Accuracy, Brier Score, ROI/EV, Confusion Matrix & Calibration Curve."""

from __future__ import annotations

import math
from typing import Any, Dict, List

from src.data_fetcher import SportsDataFetcher
from src.math_engine import SportsMathEngine


class SportsBacktester:
    """Evaluates the multi-factor discrete math engine across historical match windows."""

    def __init__(self, fetcher: SportsDataFetcher, engine: SportsMathEngine) -> None:
        self.fetcher = fetcher
        self.engine = engine

    def run_backtest(
        self,
        sport: str,
        days: int = 30,
        vault_adjustments: Dict[str, float] | None = None,
        edge_threshold: float = 0.03,
    ) -> Dict[str, Any]:
        sport = sport.lower()
        matches = self.fetcher.get_historical_matches(sport, days=days)
        edges = self.fetcher.get_matchup_edges(sport)

        tp = fp = tn = fn = 0
        brier_sum = 0.0
        logloss_sum = 0.0

        # ROI / Expected Value simulation (flat 1-unit stake when model edge >= threshold)
        total_bets = 0
        total_profit = 0.0
        ev_sum = 0.0
        equity_curve: List[Dict[str, Any]] = []

        # 5 calibration bins: [0-0.2), [0.2-0.4), [0.4-0.6), [0.6-0.8), [0.8-1.0]
        bins = [
            {"label": "0-20%", "pred_sum": 0.0, "actual_sum": 0.0, "count": 0},
            {"label": "20-40%", "pred_sum": 0.0, "actual_sum": 0.0, "count": 0},
            {"label": "40-60%", "pred_sum": 0.0, "actual_sum": 0.0, "count": 0},
            {"label": "60-80%", "pred_sum": 0.0, "actual_sum": 0.0, "count": 0},
            {"label": "80-100%", "pred_sum": 0.0, "actual_sum": 0.0, "count": 0},
        ]

        sample_logs: List[Dict[str, Any]] = []

        for idx, m in enumerate(matches):
            home = self.fetcher.get_team(sport, m["home_id"])
            away = self.fetcher.get_team(sport, m["away_id"])
            pred = self.engine.predict_match(
                sport=sport,
                home=home,
                away=away,
                edges=edges,
                vault_adjustments=vault_adjustments,
            )

            # Normalize 2-way home win prob for binary evaluation
            p_home = pred["probabilities"]["home_win"] / 100.0
            p_away = pred["probabilities"]["away_win"] / 100.0
            p_two_way = p_home / max(1e-6, p_home + p_away)
            p_clipped = max(0.01, min(0.99, p_two_way))

            actual = int(m["actual_home_win"])
            predicted_label = 1 if p_clipped >= 0.5 else 0

            if predicted_label == 1 and actual == 1:
                tp += 1
            elif predicted_label == 1 and actual == 0:
                fp += 1
            elif predicted_label == 0 and actual == 0:
                tn += 1
            else:
                fn += 1

            brier_sum += (p_clipped - actual) ** 2
            logloss_sum += -(actual * math.log(p_clipped) + (1 - actual) * math.log(1 - p_clipped))

            # Calibration bin
            b_idx = min(4, int(p_clipped * 5))
            bins[b_idx]["pred_sum"] += p_clipped
            bins[b_idx]["actual_sum"] += actual
            bins[b_idx]["count"] += 1

            # ROI / EV vs simulated market implied probability (with standard 4% vig)
            mkt_home = m["market_home_prob"]
            mkt_away = 1.0 - mkt_home
            edge_home = p_clipped - mkt_home
            edge_away = (1.0 - p_clipped) - mkt_away

            if edge_home >= edge_threshold:
                decimal_odds = (1.0 / max(0.08, mkt_home)) * 0.96
                ev_sum += p_clipped * (decimal_odds - 1.0) - (1.0 - p_clipped)
                total_bets += 1
                total_profit += (decimal_odds - 1.0) if actual == 1 else -1.0
            elif edge_away >= edge_threshold:
                decimal_odds = (1.0 / max(0.08, mkt_away)) * 0.96
                ev_sum += (1.0 - p_clipped) * (decimal_odds - 1.0) - p_clipped
                total_bets += 1
                total_profit += (decimal_odds - 1.0) if actual == 0 else -1.0

            if (idx + 1) % max(1, len(matches) // 12) == 0 or idx == len(matches) - 1:
                equity_curve.append(
                    {
                        "date": m["date"],
                        "cumulative_profit": round(total_profit, 2),
                        "bets": total_bets,
                    }
                )

            if len(sample_logs) < 10:
                sample_logs.append(
                    {
                        "date": m["date"],
                        "matchup": f"{m['home_name']} vs {m['away_name']}",
                        "model_home_prob": round(p_clipped * 100, 1),
                        "market_home_prob": round(mkt_home * 100, 1),
                        "actual_winner": m["home_name"] if actual == 1 else m["away_name"],
                        "correct": predicted_label == actual,
                    }
                )

        n = max(1, len(matches))
        accuracy = (tp + tn) / n * 100.0
        brier = brier_sum / n
        logloss = logloss_sum / n
        roi = (total_profit / max(1, total_bets)) * 100.0 if total_bets > 0 else 0.0
        avg_ev = (ev_sum / max(1, total_bets)) * 100.0 if total_bets > 0 else 0.0

        calibration_curve = []
        for b in bins:
            if b["count"] > 0:
                calibration_curve.append(
                    {
                        "bin": b["label"],
                        "predicted_avg": round((b["pred_sum"] / b["count"]) * 100, 1),
                        "actual_rate": round((b["actual_sum"] / b["count"]) * 100, 1),
                        "count": b["count"],
                    }
                )
            else:
                calibration_curve.append(
                    {"bin": b["label"], "predicted_avg": None, "actual_rate": None, "count": 0}
                )

        return {
            "sport": sport,
            "days": days,
            "total_matches": len(matches),
            "metrics": {
                "accuracy": round(accuracy, 1),
                "brier_score": round(brier, 4),
                "log_loss": round(logloss, 4),
                "roi_pct": round(roi, 2),
                "avg_ev_pct": round(avg_ev, 2),
                "total_value_bets": total_bets,
                "net_units": round(total_profit, 2),
            },
            "confusion_matrix": {
                "tp": tp,
                "fp": fp,
                "tn": tn,
                "fn": fn,
            },
            "calibration_curve": calibration_curve,
            "equity_curve": equity_curve,
            "recent_samples": sample_logs,
        }
