"""Discrete Mathematics & Multi-Factor Statistical Win-Rate Engine."""

from __future__ import annotations

import math
import statistics
from typing import Any, Dict, List, Optional, Tuple

from src.config import DEFAULT_SPORT_WEIGHTS, SPORT_METADATA


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-20.0, min(20.0, x))))


def _poisson_pmf(lam: float, k: int) -> float:
    lam = max(0.05, lam)
    return (math.pow(lam, k) * math.exp(-lam)) / math.factorial(k)


def _poisson_outcome_probs(lam_home: float, lam_away: float, max_goals: int = 12) -> Tuple[float, float, float]:
    """Compute (home_win, draw, away_win) from independent Poisson distributions."""
    p_home = 0.0
    p_draw = 0.0
    p_away = 0.0
    for h in range(max_goals + 1):
        ph = _poisson_pmf(lam_home, h)
        for a in range(max_goals + 1):
            pa = _poisson_pmf(lam_away, a)
            joint = ph * pa
            if h > a:
                p_home += joint
            elif h == a:
                p_draw += joint
            else:
                p_away += joint
    total = p_home + p_draw + p_away
    if total <= 0:
        return 0.4, 0.2, 0.4
    return p_home / total, p_draw / total, p_away / total


class SportsMathEngine:
    """
    Five-factor discrete mathematics & statistical modeling engine:
    1. Base Rating (Elo + Poisson Distribution)
    2. Venue & Environment Factor
    3. Player Matchup & Synergy Matrix (Directed Weighted Graph / Adjacency Matrix)
    4. Injury Set Impact (Combinatorial / Set Theory + VORP)
    5. Recent Tactics & State Transition (Markov Chain Transition Matrix)
    """

    STATUS_PENALTY = {
        "Active": 0.0,
        "Questionable": 0.45,
        "Doubtful": 0.78,
        "Out": 1.0,
    }

    def __init__(self, custom_weights: Optional[Dict[str, Dict[str, float]]] = None) -> None:
        self.base_weights = custom_weights or {
            k: dict(v) for k, v in DEFAULT_SPORT_WEIGHTS.items()
        }

    def get_effective_weights(
        self,
        sport: str,
        vault_adjustments: Optional[Dict[str, float]] = None,
    ) -> Dict[str, float]:
        """Merge default weights with Knowledge Vault self-adaptive adjustments and re-normalize."""
        weights = dict(self.base_weights.get(sport, DEFAULT_SPORT_WEIGHTS["basketball"]))
        if vault_adjustments:
            for k, delta in vault_adjustments.items():
                if k in weights:
                    weights[k] = max(0.05, min(0.55, weights[k] + delta))
        total = sum(weights.values())
        return {k: round(v / total, 4) for k, v in weights.items()}

    # ------------------------------------------------------------------
    # Factor 1: Base Rating (Elo + Poisson)
    # ------------------------------------------------------------------
    def _compute_base_rating(
        self,
        sport: str,
        home: Dict[str, Any],
        away: Dict[str, Any],
    ) -> Dict[str, Any]:
        elo_diff = home["elo"] - away["elo"]
        p_elo_home = 1.0 / (1.0 + math.pow(10.0, -elo_diff / 400.0))

        poisson_detail: Dict[str, Any] = {}
        if sport == "soccer":
            lam_h = max(0.35, (home["xg_for"] + away["xg_against"]) / 2.0 * 1.08)
            lam_a = max(0.30, (away["xg_for"] + home["xg_against"]) / 2.0 * 0.94)
            ph, pd, pa = _poisson_outcome_probs(lam_h, lam_a, max_goals=8)
            # Blend Elo and Poisson
            blended_home = 0.45 * p_elo_home + 0.55 * (ph + 0.5 * pd)
            poisson_detail = {
                "lambda_home": round(lam_h, 2),
                "lambda_away": round(lam_a, 2),
                "poisson_home_win": round(ph * 100, 1),
                "poisson_draw": round(pd * 100, 1),
                "poisson_away_win": round(pa * 100, 1),
            }
        elif sport == "baseball":
            pf = home["venue"].get("park_factor", 1.0)
            lam_h = max(1.2, (home["runs_per_game"] + away["runs_allowed"]) / 2.0 * pf * 1.03)
            lam_a = max(1.2, (away["runs_per_game"] + home["runs_allowed"]) / 2.0 * pf * 0.98)
            ph, pd, pa = _poisson_outcome_probs(lam_h, lam_a, max_goals=14)
            # Extra innings split draw probability proportionally
            ph_adj = ph + pd * (ph / max(1e-6, ph + pa))
            blended_home = 0.50 * p_elo_home + 0.50 * ph_adj
            poisson_detail = {
                "lambda_home_runs": round(lam_h, 2),
                "lambda_away_runs": round(lam_a, 2),
                "poisson_home_win": round(ph_adj * 100, 1),
            }
        else:
            # Basketball: Elo + Net Rating blend
            home_net = home.get("off_rating", 115.0) - home.get("def_rating", 115.0)
            away_net = away.get("off_rating", 115.0) - away.get("def_rating", 115.0)
            net_prob = _sigmoid((home_net - away_net) * 0.14)
            blended_home = 0.60 * p_elo_home + 0.40 * net_prob
            poisson_detail = {
                "home_net_rating": round(home_net, 1),
                "away_net_rating": round(away_net, 1),
            }

        # Convert probability centered at 0.5 into normalized score in [-1, 1]
        score = max(-1.0, min(1.0, (blended_home - 0.5) * 2.4))
        return {
            "score": round(score, 4),
            "elo_diff": round(elo_diff, 1),
            "elo_home_prob": round(p_elo_home * 100, 1),
            "blended_home_prob": round(blended_home * 100, 1),
            "detail": poisson_detail,
        }

    # ------------------------------------------------------------------
    # Factor 2: Venue & Environment
    # ------------------------------------------------------------------
    def _compute_venue_factor(
        self,
        sport: str,
        home: Dict[str, Any],
        away: Dict[str, Any],
    ) -> Dict[str, Any]:
        venue = home["venue"]
        crowd = venue.get("home_crowd_boost", 0.75)
        rest_diff = home.get("rest_days", 1) - away.get("rest_days", 1)
        notes: List[str] = [f"主場場館：{venue['name']}（主場氣氛係數 {crowd:.2f}）"]

        raw = (crowd - 0.50) * 0.85 + rest_diff * 0.08

        if sport == "basketball":
            alt = venue.get("altitude_ft", 0)
            if alt >= 4000 and away["venue"].get("altitude_ft", 0) < 3000:
                raw += 0.24
                notes.append(f"高海拔優勢 ({alt} ft)：客隊體能與投籃延展性受壓")
            if rest_diff != 0:
                notes.append(f"休息天數差：主隊 {home['rest_days']} 天 vs 客隊 {away['rest_days']} 天")
        elif sport == "baseball":
            pf = venue.get("park_factor", 1.0)
            wind = venue.get("wind_mph", 0)
            wind_dir = venue.get("wind_direction", "Dome")
            roof = venue.get("roof_type", "Open")
            # Home team is roster-built for its home park factor
            raw += abs(pf - 1.0) * 0.9
            if "Out" in wind_dir and wind >= 8:
                home_power = home.get("runs_per_game", 4.5) - away.get("runs_per_game", 4.5)
                raw += max(-0.18, min(0.18, home_power * 0.12))
                notes.append(f"順風 ({wind} mph {wind_dir})：有利長打火力較強方")
            notes.append(f"球場係數 PF={pf:.2f} / 屋頂：{roof}")
        elif sport == "soccer":
            pitch = venue.get("pitch_quality", 0.95)
            rain = venue.get("rain_prob", 0.2)
            raw += (pitch - 0.90) * 0.6
            if rain >= 0.45 and "Possession" in away.get("tactical_style", ""):
                raw += 0.15
                notes.append(f"降雨機率 {int(rain*100)}%：濕滑草皮干擾客隊地面傳控")
            else:
                notes.append(f"草皮品質 {pitch:.2f} / 天氣：{venue.get('weather', '正常')}")

        score = max(-1.0, min(1.0, raw))
        return {
            "score": round(score, 4),
            "venue_name": venue["name"],
            "notes": notes,
        }

    # ------------------------------------------------------------------
    # Factor 3: Directed Weighted Graph & Adjacency Matrix (Matchup + Synergy)
    # ------------------------------------------------------------------
    def _compute_matchup_graph(
        self,
        sport: str,
        home: Dict[str, Any],
        away: Dict[str, Any],
        edges: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        # Active / partial availability factor per player
        def avail(player: Dict[str, Any]) -> float:
            return 1.0 - self.STATUS_PENALTY.get(player["status"], 0.0)

        home_players = home["roster"]
        away_players = away["roster"]
        all_players = home_players + away_players
        idx_map = {p["id"]: i for i, p in enumerate(all_players)}
        avail_map = {p["id"]: avail(p) for p in all_players}
        team_map = {p["id"]: "home" for p in home_players}
        team_map.update({p["id"]: "away" for p in away_players})

        n = len(all_players)
        adj: List[List[float]] = [[0.0] * n for _ in range(n)]

        # 1. Intra-team synergy edges (undirected positive weights)
        home_synergy = 0.0
        away_synergy = 0.0
        for p in all_players:
            u = idx_map[p["id"]]
            au = avail_map[p["id"]]
            for partner_id in p.get("synergy", []):
                if partner_id in idx_map:
                    v = idx_map[partner_id]
                    av = avail_map[partner_id]
                    w = 0.14 * au * av
                    adj[u][v] = max(adj[u][v], w)
                    if team_map[p["id"]] == "home":
                        home_synergy += w * 0.5
                    else:
                        away_synergy += w * 0.5

        # 2. Cross-team directed H2H suppression edges
        active_h2h_edges: List[Dict[str, Any]] = []
        h2h_net = 0.0
        for e in edges:
            u_id, v_id = e["from"], e["to"]
            if u_id in idx_map and v_id in idx_map and team_map[u_id] != team_map[v_id]:
                eff_w = e["weight"] * avail_map[u_id] * max(0.3, avail_map[v_id])
                adj[idx_map[u_id]][idx_map[v_id]] = eff_w
                if team_map[u_id] == "home":
                    h2h_net += eff_w
                    direction = "主隊壓制"
                else:
                    h2h_net -= eff_w
                    direction = "客隊壓制"
                active_h2h_edges.append(
                    {
                        "from": next(p["name"] for p in all_players if p["id"] == u_id),
                        "to": next(p["name"] for p in all_players if p["id"] == v_id),
                        "weight": round(eff_w, 3),
                        "direction": direction,
                        "note": e["note"],
                    }
                )

        # Position-based baseline matchup residual if no explicit edge exists
        home_top_avail = sum(p["impact"] * avail_map[p["id"]] for p in home_players) / max(1, len(home_players))
        away_top_avail = sum(p["impact"] * avail_map[p["id"]] for p in away_players) / max(1, len(away_players))
        baseline_mismatch = (home_top_avail - away_top_avail) * 0.08

        raw_graph = (home_synergy - away_synergy) * 0.65 + h2h_net * 0.85 + baseline_mismatch
        score = max(-1.0, min(1.0, raw_graph))
        non_zero_edges = sum(1 for row in adj for val in row if val != 0.0)

        # Build balanced 5 Home + 5 Away unique nodes for Cyberpunk Directed Weighted Graph Visualizer
        selected_players = home_players[:5] + away_players[:5]
        seen_names = set()
        graph_nodes = []
        for p in selected_players:
            disp_name = p["name"]
            if disp_name in seen_names:
                disp_name = f"{disp_name} ({p['pos']})"
            seen_names.add(disp_name)
            graph_nodes.append(
                {
                    "id": p["id"],
                    "name": disp_name,
                    "pos": p["pos"],
                    "team": "home" if team_map[p["id"]] == "home" else "away",
                    "status": p["status"],
                    "vorp": p["vorp"],
                }
            )
        node_ids = {nd["id"] for nd in graph_nodes}
        graph_edges: List[Dict[str, Any]] = []
        for e in edges:
            u_id, v_id = e["from"], e["to"]
            if u_id in node_ids and v_id in node_ids and team_map[u_id] != team_map[v_id]:
                graph_edges.append(
                    {
                        "from_id": u_id,
                        "to_id": v_id,
                        "type": "h2h",
                        "direction": "home" if team_map[u_id] == "home" else "away",
                        "weight": round(e["weight"] * avail_map[u_id] * max(0.3, avail_map[v_id]), 3),
                        "note": e["note"],
                    }
                )
        # If no explicit H2H edge between these two teams, derive top positional matchup edges so graph is always informative
        if not graph_edges and home_players and away_players:
            h_top = sorted(home_players[:5], key=lambda x: x["vorp"], reverse=True)[:2]
            a_top = sorted(away_players[:5], key=lambda x: x["vorp"], reverse=True)[:2]
            for hp, ap in zip(h_top, a_top):
                if hp["id"] in node_ids and ap["id"] in node_ids:
                    if hp["vorp"] >= ap["vorp"]:
                        w = round(min(0.45, 0.15 + (hp["vorp"] - ap["vorp"]) * 0.08), 3)
                        graph_edges.append({"from_id": hp["id"], "to_id": ap["id"], "type": "h2h", "direction": "home", "weight": w, "note": f"核心對位壓制 (VORP {hp['vorp']} vs {ap['vorp']})"})
                    else:
                        w = round(min(0.45, 0.15 + (ap["vorp"] - hp["vorp"]) * 0.08), 3)
                        graph_edges.append({"from_id": ap["id"], "to_id": hp["id"], "type": "h2h", "direction": "away", "weight": w, "note": f"核心對位壓制 (VORP {ap['vorp']} vs {hp['vorp']})"})

        # Add intra-team synergy edges
        seen_syn = set()
        for p in selected_players:
            for partner_id in p.get("synergy", []):
                if partner_id in node_ids:
                    pair = tuple(sorted((p["id"], partner_id)))
                    if pair not in seen_syn:
                        seen_syn.add(pair)
                        graph_edges.append(
                            {
                                "from_id": p["id"],
                                "to_id": partner_id,
                                "type": "synergy",
                                "direction": team_map[p["id"]],
                                "weight": round(0.14 * avail_map[p["id"]] * avail_map[partner_id], 3),
                                "note": "同隊雙核協同連線",
                            }
                        )

        return {
            "score": round(score, 4),
            "home_synergy": round(home_synergy, 3),
            "away_synergy": round(away_synergy, 3),
            "h2h_net": round(h2h_net, 3),
            "matrix_size": f"{n}x{n}",
            "non_zero_edges": non_zero_edges,
            "key_matchups": active_h2h_edges[:5],
            "graph_nodes": graph_nodes,
            "graph_edges": graph_edges,
        }

    # ------------------------------------------------------------------
    # Factor 4: Injury Set Impact (Combinatorial / Set Theory)
    # ------------------------------------------------------------------
    def _compute_team_injury_loss(self, team: Dict[str, Any]) -> Dict[str, Any]:
        roster = team["roster"]
        injured_nodes = [p for p in roster if p["status"] != "Active"]
        available_count = len(roster) - sum(1 for p in roster if p["status"] == "Out")

        linear_loss = 0.0
        core_out_count = 0
        details: List[Dict[str, Any]] = []

        for p in injured_nodes:
            alpha = self.STATUS_PENALTY.get(p["status"], 0.5)
            # Weighted node loss: usage * VORP * status_alpha
            node_loss = p["usage"] * p["vorp"] * alpha * 0.28
            linear_loss += node_loss
            if alpha >= 0.45 and p["vorp"] >= 2.5:
                core_out_count += 1
            details.append(
                {
                    "player": p["name"],
                    "pos": p["pos"],
                    "status": p["status"],
                    "vorp": p["vorp"],
                    "impact_drop": round(node_loss * 100, 2),
                }
            )

        # Combinatorial non-linear synergy loss C(k, 2) when multiple core players are unavailable
        comb_pairs = math.comb(core_out_count, 2) if core_out_count >= 2 else 0
        combinatorial_penalty = comb_pairs * 0.045
        total_loss = min(0.65, linear_loss + combinatorial_penalty)

        return {
            "total_loss": round(total_loss, 4),
            "available_core": f"{available_count}/{len(roster)}",
            "combinatorial_pairs": comb_pairs,
            "injured_list": details,
        }

    def _compute_injury_set_impact(
        self,
        home: Dict[str, Any],
        away: Dict[str, Any],
    ) -> Dict[str, Any]:
        home_inj = self._compute_team_injury_loss(home)
        away_inj = self._compute_team_injury_loss(away)
        # Positive score favors home team (away suffers more injury loss)
        score = max(-1.0, min(1.0, (away_inj["total_loss"] - home_inj["total_loss"]) * 1.45))
        return {
            "score": round(score, 4),
            "home_injury": home_inj,
            "away_injury": away_inj,
        }

    # ------------------------------------------------------------------
    # Factor 5: Markov Chain State Transition (Recent Form & Tactics)
    # ------------------------------------------------------------------
    def _estimate_markov_chain(self, results: List[str]) -> Dict[str, Any]:
        """
        Map rolling 2-game windows to discrete states:
        0 = Hot (W-W), 1 = Steady (W-L / L-W / D), 2 = Cold (L-L)
        Estimate 3x3 transition matrix T with Laplace smoothing and compute next-step pi_{t+1}.
        """
        states: List[int] = []
        for i in range(1, len(results)):
            pair = (results[i - 1], results[i])
            if pair == ("W", "W"):
                states.append(0)
            elif pair == ("L", "L"):
                states.append(2)
            else:
                states.append(1)

        if not states:
            states = [1]

        # Laplace-smoothed 3x3 transition count matrix
        counts = [[0.5, 0.5, 0.5] for _ in range(3)]
        for s_curr, s_next in zip(states[:-1], states[1:]):
            counts[s_curr][s_next] += 1.0

        T = []
        for row in counts:
            row_sum = sum(row)
            T.append([x / row_sum for x in row])

        current_state = states[-1]
        pi_next = T[current_state]

        state_names = ["Hot (連勝火燙)", "Steady (平穩波動)", "Cold (連敗低迷)"]
        momentum = float(pi_next[0] - pi_next[2])  # in [-1, 1]
        return {
            "current_state": state_names[current_state],
            "next_state_probs": {
                "Hot": round(float(pi_next[0]), 3),
                "Steady": round(float(pi_next[1]), 3),
                "Cold": round(float(pi_next[2]), 3),
            },
            "transition_matrix": [[round(float(x), 3) for x in row] for row in T],
            "momentum": round(momentum, 4),
            "recent_win_rate": round(
                sum(1.0 if r == "W" else (0.5 if r == "D" else 0.0) for r in results) / max(1, len(results)),
                3,
            ),
        }

    def _compute_markov_form(
        self,
        home: Dict[str, Any],
        away: Dict[str, Any],
    ) -> Dict[str, Any]:
        home_mc = self._estimate_markov_chain(home["recent_results"])
        away_mc = self._estimate_markov_chain(away["recent_results"])
        score = max(-1.0, min(1.0, (home_mc["momentum"] - away_mc["momentum"]) * 1.15))
        return {
            "score": round(score, 4),
            "home_markov": home_mc,
            "away_markov": away_mc,
            "home_tactics": home.get("tactical_style", "Balanced"),
            "away_tactics": away.get("tactical_style", "Balanced"),
        }

    def _compute_schedule_fatigue(
        self,
        sport: str,
        home: Dict[str, Any],
        away: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Quantify Back-to-Back (B2B) fatigue, rest advantage, and travel wear."""
        h_rest = int(home.get("rest_days", 2))
        a_rest = int(away.get("rest_days", 2))
        rest_diff = h_rest - a_rest

        # B2B (rest_days <= 1) is a proven strong negative signal, especially for road teams
        h_b2b_pen = -0.32 if h_rest <= 1 else (0.12 if h_rest >= 3 else 0.0)
        a_b2b_pen = -0.40 if a_rest <= 1 else (0.10 if a_rest >= 3 else 0.0)
        raw = (h_b2b_pen - a_b2b_pen) + max(-0.35, min(0.35, rest_diff * 0.14))
        score = max(-1.0, min(1.0, raw))

        notes = []
        if a_rest <= 1 and h_rest >= 2:
            notes.append(f"客隊背靠背出賽 (休息 {a_rest} 天) vs 主隊體能充沛 (休息 {h_rest} 天)")
        elif h_rest <= 1 and a_rest >= 2:
            notes.append(f"主隊背靠背疲勞 (休息 {h_rest} 天) vs 客隊休息 {a_rest} 天")
        else:
            notes.append(f"雙方休息天數：主隊 {h_rest} 天 vs 客隊 {a_rest} 天")

        return {
            "score": round(score, 4),
            "home_rest_days": h_rest,
            "away_rest_days": a_rest,
            "notes": notes,
        }

    def _compute_home_away_split(
        self,
        home: Dict[str, Any],
        away: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Evaluate Home team's home-court win rate vs Away team's road win rate."""
        h_home_wr = float(home.get("home_win_rate", 0.58))
        a_road_wr = float(away.get("away_win_rate", 0.44))
        raw = (h_home_wr - a_road_wr) * 1.45
        score = max(-1.0, min(1.0, raw))
        return {
            "score": round(score, 4),
            "home_at_home_wr": round(h_home_wr * 100, 1),
            "away_on_road_wr": round(a_road_wr * 100, 1),
        }

    # ------------------------------------------------------------------
    # Full Match Prediction & Calibration
    # ------------------------------------------------------------------
    def predict_match(
        self,
        sport: str,
        home: Dict[str, Any],
        away: Dict[str, Any],
        edges: List[Dict[str, Any]],
        vault_adjustments: Optional[Dict[str, float]] = None,
    ) -> Dict[str, Any]:
        sport = sport.lower()
        weights = self.get_effective_weights(sport, vault_adjustments)

        f_base = self._compute_base_rating(sport, home, away)
        f_venue = self._compute_venue_factor(sport, home, away)
        f_fatigue = self._compute_schedule_fatigue(sport, home, away)
        f_split = self._compute_home_away_split(home, away)
        f_graph = self._compute_matchup_graph(sport, home, away, edges)
        f_injury = self._compute_injury_set_impact(home, away)
        f_markov = self._compute_markov_form(home, away)

        composite_logit = (
            weights.get("base_rating", 0.30) * f_base["score"]
            + weights.get("venue", 0.11) * f_venue["score"]
            + weights.get("schedule_fatigue", 0.12) * f_fatigue["score"]
            + weights.get("home_away_split", 0.10) * f_split["score"]
            + weights.get("matchup_graph", 0.13) * f_graph["score"]
            + weights.get("injury_set", 0.13) * f_injury["score"]
            + weights.get("markov_form", 0.11) * f_markov["score"]
        ) * 2.35

        home_win_raw = _sigmoid(composite_logit)

        # Handle soccer 3-way probabilities (Home / Draw / Away)
        draw_prob = 0.0
        if SPORT_METADATA[sport]["supports_draw"]:
            poisson_draw = f_base["detail"].get("poisson_draw", 24.0) / 100.0
            closeness = math.exp(-abs(composite_logit) * 1.15)
            draw_prob = max(0.12, min(0.34, 0.55 * poisson_draw + 0.45 * (0.28 * closeness)))
            remaining = 1.0 - draw_prob
            home_prob = remaining * home_win_raw
            away_prob = remaining * (1.0 - home_win_raw)
        else:
            home_prob = home_win_raw
            away_prob = 1.0 - home_win_raw

        # Confidence index (0-100): higher when margin is clear & multi-factor consensus agrees
        factor_scores = [
            f_base["score"],
            f_venue["score"],
            f_fatigue["score"],
            f_split["score"],
            f_graph["score"],
            f_injury["score"],
            f_markov["score"],
        ]
        agreement = 1.0 - (statistics.pstdev(factor_scores) / 0.85)
        margin_strength = abs(home_prob - away_prob)
        confidence = max(48.0, min(97.0, 50.0 + margin_strength * 62.0 + max(0.0, agreement) * 20.0))

        # High-Confidence Signal Tier Gate (S / A / C)
        top_prob_pct = max(home_prob, away_prob) * 100.0
        fav_sign = 1 if home_prob >= away_prob else -1
        agreeing_factors = sum(1 for s in factor_scores if s * fav_sign > 0.03)

        if top_prob_pct >= 66.0 and confidence >= 74.0 and agreeing_factors >= 4:
            signal_tier = {
                "grade": "S",
                "label": "🔥 S 級黃金精選盤（高信心目標 ≥ 80%）",
                "summary": f"多達 {agreeing_factors}/7 項專業量化因子方向一致，勝率優勢顯著且無重大衝突。",
            }
        elif top_prob_pct >= 57.5 and confidence >= 64.0:
            signal_tier = {
                "grade": "A",
                "label": "✅ A 級優勢盤",
                "summary": f"具備明確統計優勢（{agreeing_factors}/7 因子同向），適合搭配即時傷兵追蹤。",
            }
        else:
            signal_tier = {
                "grade": "C",
                "label": "⚠️ C 級五五波觀望盤",
                "summary": "雙方實力接近或因子存在拉鋸，模型主動標記為高變異場次，建議觀望。",
            }

        # Per-factor signed percentage point contributions for dashboard breakdown chart
        contributions = {
            "base_rating": round(weights.get("base_rating", 0.30) * f_base["score"] * 42.0, 2),
            "venue": round(weights.get("venue", 0.11) * f_venue["score"] * 42.0, 2),
            "schedule_fatigue": round(weights.get("schedule_fatigue", 0.12) * f_fatigue["score"] * 42.0, 2),
            "home_away_split": round(weights.get("home_away_split", 0.10) * f_split["score"] * 42.0, 2),
            "matchup_graph": round(weights.get("matchup_graph", 0.13) * f_graph["score"] * 42.0, 2),
            "injury_set": round(weights.get("injury_set", 0.13) * f_injury["score"] * 42.0, 2),
            "markov_form": round(weights.get("markov_form", 0.11) * f_markov["score"] * 42.0, 2),
        }

        return {
            "sport": sport,
            "home_team": {
                "id": home["id"],
                "name": home["name"],
                "zh_name": home["zh_name"],
                "record": home["record"],
                "elo": home["elo"],
                "tactical_style": home["tactical_style"],
                "recent_results": home["recent_results"],
                "roster": home["roster"],
            },
            "away_team": {
                "id": away["id"],
                "name": away["name"],
                "zh_name": away["zh_name"],
                "record": away["record"],
                "elo": away["elo"],
                "tactical_style": away["tactical_style"],
                "recent_results": away["recent_results"],
                "roster": away["roster"],
            },
            "probabilities": {
                "home_win": round(home_prob * 100, 1),
                "draw": round(draw_prob * 100, 1),
                "away_win": round(away_prob * 100, 1),
            },
            "confidence_index": round(confidence, 1),
            "signal_tier": signal_tier,
            "composite_score": round(composite_logit, 4),
            "weights_used": weights,
            "vault_adaptive_active": bool(vault_adjustments),
            "factor_contributions": contributions,
            "factors": {
                "base_rating": f_base,
                "venue": f_venue,
                "schedule_fatigue": f_fatigue,
                "home_away_split": f_split,
                "matchup_graph": f_graph,
                "injury_set": f_injury,
                "markov_form": f_markov,
            },
        }
