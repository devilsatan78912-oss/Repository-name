"""AI Quantitative Sports Analyst (Gemini / OpenAI via .env with structured rule-based fallback)."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

import httpx

from src.config import (
    AI_PROVIDER,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    OPENAI_API_KEY,
    OPENAI_MODEL,
)


class SportsAIAnalyst:
    """Packages discrete math indicators into AI prompts; supports runtime API key configuration."""

    def __init__(self) -> None:
        self.provider_mode: str = AI_PROVIDER
        self.gemini_api_key: str = GEMINI_API_KEY
        self.gemini_model: str = GEMINI_MODEL
        self.openai_api_key: str = OPENAI_API_KEY
        self.openai_model: str = OPENAI_MODEL

    @staticmethod
    def _mask_key(key: str) -> str:
        if not key:
            return ""
        if len(key) <= 8:
            return "*" * len(key)
        return f"{key[:4]}...{key[-4:]}"

    def update_config(
        self,
        provider_mode: Optional[str] = None,
        gemini_api_key: Optional[str] = None,
        gemini_model: Optional[str] = None,
        openai_api_key: Optional[str] = None,
        openai_model: Optional[str] = None,
    ) -> Dict[str, Any]:
        if provider_mode is not None and provider_mode.strip().lower() in ("auto", "gemini", "openai", "rule_engine"):
            self.provider_mode = provider_mode.strip().lower()
        if gemini_api_key is not None and gemini_api_key.strip() != "":
            self.gemini_api_key = gemini_api_key.strip()
        if gemini_model is not None and gemini_model.strip() != "":
            self.gemini_model = gemini_model.strip()
        if openai_api_key is not None and openai_api_key.strip() != "":
            self.openai_api_key = openai_api_key.strip()
        if openai_model is not None and openai_model.strip() != "":
            self.openai_model = openai_model.strip()
        return self.get_provider_status()

    def clear_keys(self) -> Dict[str, Any]:
        self.gemini_api_key = ""
        self.openai_api_key = ""
        self.provider_mode = "auto"
        return self.get_provider_status()

    def test_connection(self) -> Dict[str, Any]:
        active = self._resolve_provider()
        if active == "rule_engine":
            return {
                "ok": False,
                "provider": "rule_engine",
                "message": "尚未填入有效的 Gemini 或 OpenAI API Key，目前維持內建規則引擎模式。",
            }
        res = self._call_llm(
            "You are a connectivity test.",
            "Reply with exactly: OK_CONNECTED",
        )
        if res:
            return {
                "ok": True,
                "provider": res[0],
                "message": f"✅ {res[0].upper()} API 連線成功！已啟用真實 AI 深度分析與異動簡報。",
            }
        return {
            "ok": False,
            "provider": active,
            "message": f"❌ {active.upper()} API 連線失敗，請確認 API Key 是否正確或額度是否足夠。",
        }

    def get_provider_status(self) -> Dict[str, Any]:
        active = self._resolve_provider()
        return {
            "configured_mode": self.provider_mode,
            "active_provider": active,
            "has_gemini_key": bool(self.gemini_api_key),
            "gemini_key_masked": self._mask_key(self.gemini_api_key),
            "gemini_model": self.gemini_model,
            "has_openai_key": bool(self.openai_api_key),
            "openai_key_masked": self._mask_key(self.openai_api_key),
            "openai_model": self.openai_model,
            "fallback_mode": active == "rule_engine",
        }

    def _resolve_provider(self) -> str:
        if self.provider_mode == "gemini" and self.gemini_api_key:
            return "gemini"
        if self.provider_mode == "openai" and self.openai_api_key:
            return "openai"
        if self.provider_mode == "rule_engine":
            return "rule_engine"
        if self.provider_mode == "auto":
            if self.gemini_api_key:
                return "gemini"
            if self.openai_api_key:
                return "openai"
        return "rule_engine"

    def _call_llm(self, system_prompt: str, user_prompt: str) -> Optional[tuple[str, str]]:
        provider = self._resolve_provider()
        if provider == "gemini":
            try:
                url = (
                    f"https://generativelanguage.googleapis.com/v1beta/models/"
                    f"{self.gemini_model}:generateContent?key={self.gemini_api_key}"
                )
                payload = {
                    "contents": [
                        {
                            "role": "user",
                            "parts": [{"text": f"{system_prompt}\n\n{user_prompt}"}],
                        }
                    ],
                    "generationConfig": {"temperature": 0.35, "maxOutputTokens": 900},
                }
                with httpx.Client(timeout=18.0) as client:
                    resp = client.post(url, json=payload)
                    resp.raise_for_status()
                    data = resp.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                return "gemini", text.strip()
            except Exception:
                return None

        if provider == "openai":
            try:
                url = "https://api.openai.com/v1/chat/completions"
                headers = {
                    "Authorization": f"Bearer {self.openai_api_key}",
                    "Content-Type": "application/json",
                }
                payload = {
                    "model": self.openai_model,
                    "temperature": 0.35,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                }
                with httpx.Client(timeout=18.0) as client:
                    resp = client.post(url, headers=headers, json=payload)
                    resp.raise_for_status()
                    data = resp.json()
                text = data["choices"][0]["message"]["content"]
                return "openai", text.strip()
            except Exception:
                return None

        return None

    # ------------------------------------------------------------------
    # 1. Pre-game Quantitative Briefing
    # ------------------------------------------------------------------
    def generate_pregame_briefing(
        self,
        prediction: Dict[str, Any],
        vault_summary: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        home = prediction["home_team"]
        away = prediction["away_team"]
        probs = prediction["probabilities"]
        factors = prediction["factors"]
        contrib = prediction["factor_contributions"]

        system_prompt = (
            "你是一位資深職業運動數據量化分析師。請根據提供的離散數學模型輸出"
            "（Elo/卜瓦松、場地環境、有向加權圖互剋矩陣、傷兵集合折損、馬可夫鏈狀態轉移與知識寶庫權重），"
            "以繁體中文撰寫結構化、專業且精簡的賽前數據分析簡報（分點呈現：核心結論、關鍵因子拆解、傷兵與對位風險、戰術狀態觀察）。"
        )
        user_prompt = json.dumps(
            {
                "sport": prediction["sport"],
                "matchup": f"{home['zh_name']} (主) vs {away['zh_name']} (客)",
                "probabilities": probs,
                "confidence_index": prediction["confidence_index"],
                "factor_contributions_pct": contrib,
                "venue": factors["venue"],
                "matchup_graph": factors["matchup_graph"],
                "injury_set": factors["injury_set"],
                "markov_form": factors["markov_form"],
                "vault_adaptive_active": prediction.get("vault_adaptive_active", False),
                "vault_hit_rate": vault_summary.get("hit_rate") if vault_summary else None,
            },
            ensure_ascii=False,
        )

        llm_res = self._call_llm(system_prompt, user_prompt)
        if llm_res:
            provider, content = llm_res
            return {
                "provider": provider,
                "notice": None,
                "briefing": content,
            }

        # Structured rule-based fallback briefing
        fav = home["zh_name"] if probs["home_win"] >= probs["away_win"] else away["zh_name"]
        fav_prob = max(probs["home_win"], probs["away_win"])
        sorted_factors = sorted(contrib.items(), key=lambda kv: abs(kv[1]), reverse=True)
        factor_labels = {
            "base_rating": "基礎實力 (Elo / Poisson)",
            "venue": "主客場與場地環境",
            "matchup_graph": "球員互剋與協同圖論矩陣",
            "injury_set": "傷兵集合折損 (VORP)",
            "markov_form": "近期戰術馬可夫鏈動能",
        }
        top_key, top_val = sorted_factors[0]
        top_side = "主隊" if top_val >= 0 else "客隊"

        home_inj_list = factors["injury_set"]["home_injury"]["injured_list"]
        away_inj_list = factors["injury_set"]["away_injury"]["injured_list"]
        h_inj_txt = "、".join(f"{x['player']}({x['status']})" for x in home_inj_list) or "全員健康"
        a_inj_txt = "、".join(f"{x['player']}({x['status']})" for x in away_inj_list) or "全員健康"

        h2h_lines = [
            f"- {e['from']} → {e['to']}（{e['direction']}，權重 {e['weight']}）：{e['note']}"
            for e in factors["matchup_graph"].get("key_matchups", [])[:3]
        ]
        h2h_section = "\n".join(h2h_lines) if h2h_lines else "- 雙方核心陣容無極端單點壓制邊，勝負偏向整體協同效率。"

        draw_line = f" / 和局 {probs['draw']}%" if probs.get("draw", 0) > 0 else ""
        vault_note = (
            "已套用知識寶庫歷史復盤動態權重微調。"
            if prediction.get("vault_adaptive_active")
            else "目前採用預設基準權重（冷啟動保護）。"
        )

        briefing = (
            f"### 1. 量化核心結論\n"
            f"本場模型看好 **{fav}** 佔據優勢（預測勝率：主隊 {probs['home_win']}%{draw_line} vs 客隊 {probs['away_win']}%），"
            f"模型信心指數 **{prediction['confidence_index']} / 100**。{vault_note}\n\n"
            f"### 2. 關鍵驅動因子拆解\n"
            f"- 最大勝率拉鋸來源為 **{factor_labels[top_key]}**（對{top_side}貢獻 {abs(top_val):.2f}% 淨優勢）。\n"
            f"- 場館環境：{'; '.join(factors['venue'].get('notes', []))}\n\n"
            f"### 3. 有向加權圖對位與傷兵集合評估\n"
            f"{h2h_section}\n"
            f"- 主隊傷兵集合：{h_inj_txt}（總折損 {factors['injury_set']['home_injury']['total_loss']*100:.1f}%）\n"
            f"- 客隊傷兵集合：{a_inj_txt}（總折損 {factors['injury_set']['away_injury']['total_loss']*100:.1f}%）\n\n"
            f"### 4. 馬可夫鏈近期狀態轉移\n"
            f"- 主隊（{home['tactical_style']}）：當前處於 **{factors['markov_form']['home_markov']['current_state']}**，"
            f"下場進入 Hot 機率 {factors['markov_form']['home_markov']['next_state_probs']['Hot']*100:.1f}%。\n"
            f"- 客隊（{away['tactical_style']}）：當前處於 **{factors['markov_form']['away_markov']['current_state']}**，"
            f"下場進入 Hot 機率 {factors['markov_form']['away_markov']['next_state_probs']['Hot']*100:.1f}%。"
        )

        return {
            "provider": "rule_engine",
            "notice": "尚未於 .env 設定 GEMINI_API_KEY 或 OPENAI_API_KEY，目前自動切換為「結構化量化規則摘要模式」。",
            "briefing": briefing,
        }

    # ------------------------------------------------------------------
    # 2. 30-Minute Win-Rate Delta Briefing
    # ------------------------------------------------------------------
    def generate_30min_delta_briefing(
        self,
        shifts: List[Dict[str, Any]],
        changes: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        if not shifts:
            return {
                "provider": "rule_engine",
                "summary": "最近 30 分鐘各主要對戰勝率波動穩定，未偵測到超過門檻之劇烈異動。",
            }

        top_shift = max(shifts, key=lambda x: abs(x["delta_home_pct"]))
        system_prompt = (
            "你是即時運動量化監控助理。請用 2~3 句精簡繁體中文總結過去 30 分鐘內的勝率異動與傷兵/陣容原因。"
        )
        user_prompt = json.dumps({"shifts": shifts[:4], "roster_changes": changes}, ensure_ascii=False)

        llm_res = self._call_llm(system_prompt, user_prompt)
        if llm_res:
            return {"provider": llm_res[0], "summary": llm_res[1]}

        change_txt = (
            "；".join(
                f"{c['team_name']} {c['player']} ({c['old_status']}→{c['new_status']}：{c['reason']})"
                for c in changes
            )
            if changes
            else "賽前盤面微調與即時狀態更新"
        )
        direction = "上升" if top_shift["delta_home_pct"] > 0 else "下降"
        summary = (
            f"【30 分鐘即時異動】最大變動為 {top_shift['matchup']}，"
            f"主隊勝率由 {top_shift['prev_home_prob']}% {direction}至 {top_shift['new_home_prob']}% "
            f"（Δ {top_shift['delta_home_pct']:+.1f}%）。主要異動來源：{change_txt}。"
        )
        return {"provider": "rule_engine", "summary": summary}

    # ------------------------------------------------------------------
    # 3. Knowledge Vault Distillation Report
    # ------------------------------------------------------------------
    def generate_vault_distillation(self, vault_summary: Dict[str, Any]) -> Dict[str, Any]:
        system_prompt = (
            "你是量化模型復盤架構師。請依據知識寶庫的歷史命中率、常見失準原因與動態權重規則，"
            "以繁體中文輸出 3 點精簡的「復盤瘦身與進化建議」。"
        )
        user_prompt = json.dumps(
            {
                "total": vault_summary["total_predictions"],
                "hit_rate": vault_summary["hit_rate"],
                "avg_brier": vault_summary["avg_brier_score"],
                "causes": vault_summary["cause_breakdown"],
                "rules": vault_summary["adaptive_rules"][:6],
            },
            ensure_ascii=False,
        )
        llm_res = self._call_llm(system_prompt, user_prompt)
        if llm_res:
            return {"provider": llm_res[0], "summary": llm_res[1]}

        top_cause = (
            vault_summary["cause_breakdown"][0]["cause"]
            if vault_summary.get("cause_breakdown")
            else "尚無顯著集中失準原因"
        )
        summary = (
            f"1. 知識寶庫已完成瘦身與 zlib 壓縮整理，目前累積 {vault_summary['total_predictions']} 筆有效樣本，"
            f"歷史命中率 {vault_summary['hit_rate']}%（平均 Brier Score: {vault_summary['avg_brier_score']}）。\n"
            f"2. 最主要失準來源為「{top_cause}」，系統已自動更新對應運動項目的五維因子權重微調規則。\n"
            f"3. 建議維持每 30 分鐘傷兵與先發名單自動同步，以進一步壓低賽前突發異動造成的預測誤差。"
        )
        return {"provider": "rule_engine", "summary": summary}
