"""Comprehensive Full-Coverage Test Suite for Sports Win-Rate Analytics Platform."""

from __future__ import annotations

import copy
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import pytest
from fastapi.testclient import TestClient

import src.security as sec
from app import app, fetcher
from src.ai_analyst import SportsAIAnalyst
from src.backtester import SportsBacktester
from src.daily_tracker import DailyPredictionTracker
from src.data_fetcher import SportsDataFetcher
from src.db import DatabaseClient, _TursoConnection
from src.knowledge_vault import KnowledgeVault
from src.math_engine import SportsMathEngine
from src.scheduler import WinRateScheduler


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------------------
# 1. Frontend, Static Assets & OWASP Security Headers
# ---------------------------------------------------------------------------
def test_index_static_and_owasp_headers(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "Sports Win-Rate Analytics Platform" in r.text
    assert "btn-toggle-layout" in r.text
    assert "og:image" in r.text
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert "default-src 'self'" in r.headers.get("Content-Security-Policy", "")
    assert "no-store" in r.headers.get("Cache-Control", "")

    for asset in ("/static/styles.css", "/static/app.js", "/static/og_preview.jpg"):
        res = client.get(asset)
        assert res.status_code == 200, f"Asset failed: {asset}"


# ---------------------------------------------------------------------------
# 2. Meta, Teams & Live Schedule Endpoints
# ---------------------------------------------------------------------------
def test_meta_teams_and_schedule_all_sports(client):
    meta = client.get("/api/meta").json()
    assert set(meta["sports"].keys()) == {"basketball", "baseball", "soccer"}
    assert "database" in meta and "security" in meta

    for sp in ("basketball", "baseball", "soccer"):
        teams_res = client.get(f"/api/teams?sport={sp}").json()
        assert len(teams_res["teams"]) >= 6
        sched_res = client.get(f"/api/schedule?sport={sp}").json()
        assert "games" in sched_res


# ---------------------------------------------------------------------------
# 3. Zero Duplicate Player Names & Balanced 5v5 Matchup Graph
# ---------------------------------------------------------------------------
def test_no_duplicate_player_names_or_graph_collisions():
    local_fetcher = SportsDataFetcher(blocking_startup_sync=False)
    engine = SportsMathEngine()

    for sp in ("basketball", "baseball", "soccer"):
        teams = local_fetcher.list_teams(sp)
        edges = local_fetcher.get_matchup_edges(sp)
        for t in teams:
            names = [p["name"] for p in t["roster"]]
            ids = [p["id"] for p in t["roster"]]
            assert len(names) == len(set(names)), f"Duplicate player names in {sp}/{t['id']}: {names}"
            assert len(ids) == len(set(ids)), f"Duplicate player IDs in {sp}/{t['id']}: {ids}"
            # Also verify 18-char SVG truncation produces zero identical display labels
            core_truncated = [n[:17] for n in names[:5]]
            assert len(core_truncated) == len(set(core_truncated)), (
                f"Truncated display collision in {sp}/{t['id']}: {names[:5]}"
            )

        # Verify balanced 5v5 graph nodes on sample matchup
        pred = engine.predict_match(sp, teams[0], teams[1], edges)
        gn = pred["factors"]["matchup_graph"]["graph_nodes"]
        h_nodes = [n for n in gn if n["team"] == "home"]
        a_nodes = [n for n in gn if n["team"] == "away"]
        assert len(h_nodes) == 5 and len(a_nodes) == 5
        g_names = [n["name"] for n in gn]
        assert len(g_names) == len(set(g_names)), f"Duplicate graph node names: {g_names}"


# ---------------------------------------------------------------------------
# 4. Discrete Math Engine Core (7 Factors, Normalization, Combinatorial C(k,2))
# ---------------------------------------------------------------------------
def test_math_engine_all_sports_and_combinatorial_injury(client):
    expected_factors = {
        "base_rating", "venue", "schedule_fatigue", "home_away_split",
        "matchup_graph", "injury_set", "markov_form",
    }
    for sp, h, a in [("basketball", "BOS", "DEN"), ("baseball", "LAD", "NYY"), ("soccer", "MCI", "ARS")]:
        res = client.post("/api/predict", json={"sport": sp, "home_id": h, "away_id": a})
        assert res.status_code == 200
        p = res.json()
        pr = p["probabilities"]
        assert 99.5 <= (pr["home_win"] + pr["draw"] + pr["away_win"]) <= 100.5
        if sp == "soccer":
            assert pr["draw"] > 0
        else:
            assert pr["draw"] == 0
        assert set(p["factor_contributions"].keys()) == expected_factors
        assert p["signal_tier"]["grade"] in ("S", "A", "C")

    # Same team rejected
    same = client.post("/api/predict", json={"sport": "basketball", "home_id": "BOS", "away_id": "BOS"})
    assert same.status_code == 400

    # Verify combinatorial C(k,2) injury penalty is strictly super-linear
    engine = SportsMathEngine()
    base_team = fetcher.get_team("basketball", "BOS")
    t1 = copy.deepcopy(base_team)
    t2 = copy.deepcopy(base_team)
    for pl in t1["roster"]:
        pl["status"] = "Active"
    for pl in t2["roster"]:
        pl["status"] = "Active"
    t1["roster"][0]["status"] = "Out"  # 1 core out -> C(1,2)=0
    t2["roster"][0]["status"] = "Out"
    t2["roster"][1]["status"] = "Out"  # 2 cores out -> C(2,2)=1
    loss1 = engine._compute_team_injury_loss(t1)
    loss2 = engine._compute_team_injury_loss(t2)
    assert loss1["combinatorial_pairs"] == 0
    assert loss2["combinatorial_pairs"] == 1
    assert loss2["total_loss"] > loss1["total_loss"]


# ---------------------------------------------------------------------------
# 5. Walk-Forward Backtester, Market Baseline & CLV
# ---------------------------------------------------------------------------
def test_backtester_ablation_market_baseline_and_clv(client):
    for sp in ("basketball", "baseball", "soccer"):
        bt = client.get(f"/api/backtest?sport={sp}&days=30").json()
        m = bt["metrics"]
        assert bt["total_matches"] > 0
        assert len(bt["ablation_study"]) == 5
        assert any("Market Baseline" in row["stage"] for row in bt["ablation_study"])
        assert "avg_clv_pct" in m and "market_baseline_accuracy" in m
        cm = bt["confusion_matrix"]
        assert (cm["tp"] + cm["fp"] + cm["tn"] + cm["fn"]) == bt["total_matches"]


# ---------------------------------------------------------------------------
# 6. Knowledge Vault: 50-Sample Statistical Brake & Shadow Mode A/B Promotion
# ---------------------------------------------------------------------------
def test_knowledge_vault_statistical_brake_and_shadow_mode(tmp_path):
    db_file = tmp_path / "test_vault.db"
    v = KnowledgeVault(db_path=db_file)
    engine = SportsMathEngine()
    local_fetcher = SportsDataFetcher(blocking_startup_sync=False)
    h = local_fetcher.get_team("basketball", "BOS")
    a = local_fetcher.get_team("basketball", "DEN")
    edges = local_fetcher.get_matchup_edges("basketball")
    pred = engine.predict_match("basketball", h, a, edges)

    # Insert 20 samples (< 50 brake threshold) -> brake MUST stay locked!
    for i in range(20):
        v.record_outcome(f"M-{i}", "basketball", pred, actual_home_win=0, explicit_cause="主客場權重過高導致低估客隊")
    s_early = v.get_summary("basketball")
    b_info = next(b for b in s_early["governance"]["brake_by_sport"] if b["sport"] == "basketball")
    assert b_info["unlocked"] is False
    assert len(s_early["governance"]["shadow_experiments"]) == 0
    assert v.get_adaptive_adjustments("basketball") == {}

    # Cross 50-sample brake threshold -> Shadow Mode experiment MUST enter 'observing'
    for i in range(20, 52):
        v.record_outcome(f"M-{i}", "basketball", pred, actual_home_win=0, explicit_cause="主客場權重過高導致低估客隊")
    s_mid = v.get_summary("basketball")
    assert len(s_mid["governance"]["shadow_experiments"]) == 1
    assert s_mid["governance"]["shadow_experiments"][0]["status"] == "observing"

    # Feed 14 more outcomes -> Shadow Mode finishes window ('promoted' or 'rejected')
    for i in range(52, 68):
        v.record_outcome(f"M-{i}", "basketball", pred, actual_home_win=0, explicit_cause="主客場權重過高導致低估客隊")
    s_final = v.get_summary("basketball")
    assert s_final["governance"]["shadow_experiments"][0]["status"] in ("promoted", "rejected")

    # Test distill & JSON export
    distill = v.distill_and_prune(ai_analyst=SportsAIAnalyst())
    assert "report" in distill
    exported = v.export_json()
    assert exported["total_predictions"] > 0


# ---------------------------------------------------------------------------
# 7. Daily Tracker: 30-Min Pre-Tipoff Lock & Zero Substitution + Vault Seeding
# ---------------------------------------------------------------------------
def test_daily_tracker_parlay_immutability_and_zero_duplicates(tmp_path):
    from datetime import datetime, timedelta, timezone

    db_file = tmp_path / "test_daily.db"
    v = KnowledgeVault(db_path=db_file)
    t = DailyPredictionTracker(db_path=db_file, snapshot_path=tmp_path / "test_locked.json")
    local_fetcher = SportsDataFetcher(blocking_startup_sync=False)
    engine = SportsMathEngine()

    now_utc = datetime.now(timezone.utc)
    # 1) Far before tip-off (> 30 min): dynamic pre-game tracking (not yet frozen)
    far_utc = (now_utc + timedelta(hours=6)).isoformat()
    fake_games = [
        {"event_id": "990001", "sport": "basketball", "start_time_utc": far_utc, "start_time_tw": "12/29 08:00 (台北)", "day_tag": "12/29", "status": "Scheduled", "venue": "TD Garden", "market_line": "BOS -8.5", "market_home_prob": 75.0, "home_id": "BOS", "home_zh": "波士頓塞爾提克", "home_record": "24-7", "away_id": "LAL", "away_zh": "洛杉磯湖人", "away_record": "18-13"},
        {"event_id": "990002", "sport": "basketball", "start_time_utc": far_utc, "start_time_tw": "12/29 09:00 (台北)", "day_tag": "12/29", "status": "Scheduled", "venue": "Paycom Center", "market_line": "OKC -7.5", "market_home_prob": 72.0, "home_id": "OKC", "home_zh": "奧克拉荷馬雷霆", "home_record": "25-6", "away_id": "GSW", "away_zh": "金州勇士", "away_record": "19-12"},
        {"event_id": "990003", "sport": "basketball", "start_time_utc": far_utc, "start_time_tw": "12/29 10:00 (台北)", "day_tag": "12/29", "status": "Scheduled", "venue": "Ball Arena", "market_line": "DEN -5.5", "market_home_prob": 66.0, "home_id": "DEN", "home_zh": "丹佛金塊", "home_record": "20-11", "away_id": "MIL", "away_zh": "密爾瓦基公鹿", "away_record": "19-12"},
        {"event_id": "990004", "sport": "basketball", "start_time_utc": far_utc, "start_time_tw": "12/29 11:00 (台北)", "day_tag": "12/29", "status": "Scheduled", "venue": "Chase Center", "market_line": "GSW -1.5", "market_home_prob": 52.0, "home_id": "GSW", "home_zh": "金州勇士", "home_record": "19-12", "away_id": "LAL", "away_zh": "洛杉磯湖人", "away_record": "18-13"},
    ]
    local_fetcher._live_schedules["basketball"] = list(fake_games)
    local_fetcher._schedule_synced_at["basketball"] = now_utc

    board_early = t.generate_tomorrow_board("basketball", local_fetcher, engine, v)
    assert board_early["parlay_3leg"]["locked"] is False

    # 2) Enter 30-min pre-tipoff lock window (15 min before tipoff) -> permanently locks 3 legs!
    soon_utc = (now_utc + timedelta(minutes=15)).isoformat()
    fake_games[0]["start_time_utc"] = soon_utc
    local_fetcher._live_schedules["basketball"] = list(fake_games)

    board1 = t.generate_tomorrow_board("basketball", local_fetcher, engine, v)
    assert board1["parlay_3leg"]["locked"] is True
    legs1 = board1["parlay_3leg"]["legs"]
    assert len(legs1) == 3
    locked_ids = [l["event_id"] for l in legs1]
    assert len({l["game_date"] for l in legs1}) == 1, "Parlay must NEVER mix two different dates!"

    # 3) Simulate Leg 1 finishing (becomes Final and drops out of upcoming schedule!)
    local_fetcher._live_schedules["basketball"] = [
        dict(fake_games[0], status="Final"),
        fake_games[1],
        fake_games[2],
        fake_games[3],
    ]
    board2 = t.generate_tomorrow_board("basketball", local_fetcher, engine, v)
    legs2 = board2["parlay_3leg"]["legs"]
    assert [l["event_id"] for l in legs2] == locked_ids, "Locked 3-leg parlay MUST NEVER substitute a 4th game!"

    g1 = t.auto_grade_yesterday("basketball", local_fetcher, engine, v, force_refresh=False)
    g2 = t.auto_grade_yesterday("basketball", local_fetcher, engine, v, force_refresh=False)
    assert g1["summary"]["total_graded"] == g2["summary"]["total_graded"]


def test_vault_cold_start_no_bas_collision(tmp_path):
    v = KnowledgeVault(db_path=tmp_path / "vault_seed.db")
    local_fetcher = SportsDataFetcher(blocking_startup_sync=False)
    engine = SportsMathEngine()
    inserted = v.seed_initial_records_if_empty(local_fetcher, engine)
    assert inserted >= 60
    sb = v.get_summary("basketball")
    smlb = v.get_summary("baseball")
    ssoc = v.get_summary("soccer")
    assert sb["total_predictions"] >= 50, f"Basketball vault must not be overwritten by Baseball! Got {sb['total_predictions']}"
    assert smlb["total_predictions"] >= 12
    assert ssoc["total_predictions"] >= 12
    # Basketball crossed 50-sample Statistical Brake -> brake unlocked!
    assert sb["governance"]["brake_by_sport"][0]["unlocked"] is True


def test_cross_sport_isolation_no_baseball_in_basketball(client):
    mlb_only_names = ["道奇", "洋基", "費城人", "太空人", "洛磯", "釀酒人", "雙城", "大都會", "藍鳥", "馬林魚", "紅襪", "老虎"]
    endpoints = [
        "/api/teams?sport=basketball",
        "/api/schedule?sport=basketball",
        "/api/daily/tomorrow?sport=basketball",
        "/api/daily/grading?sport=basketball",
        "/api/backtest?sport=basketball&days=30",
        "/api/vault?sport=basketball",
    ]
    for ep in endpoints:
        txt = client.get(ep).text
        for mlb_name in mlb_only_names:
            assert mlb_name not in txt, f"Baseball team '{mlb_name}' leaked into Basketball endpoint {ep}!"


# ---------------------------------------------------------------------------
# 8. AI Analyst & Scheduler
# ---------------------------------------------------------------------------
def test_ai_analyst_and_scheduler(client):
    ai_res = client.post("/api/ai-analyze", json={"sport": "basketball", "home_id": "BOS", "away_id": "DEN"}).json()
    assert ai_res["provider"] == "rule_engine"
    assert "量化核心結論" in ai_res["briefing"]

    cfg = client.post(
        "/api/ai/config",
        json={"provider_mode": "gemini", "gemini_api_key": "AIzaTESTKEY12345678", "test_connection": False},
    ).json()
    assert cfg["status"]["active_provider"] == "gemini"
    assert cfg["status"]["gemini_key_masked"] == "AIza...5678"

    cleared = client.post("/api/ai/config/clear").json()
    assert cleared["status"]["active_provider"] == "rule_engine"

    sched_status = client.get("/api/scheduler/status").json()
    assert sched_status["interval_minutes"] >= 1
    sched_run = client.post("/api/scheduler/trigger").json()
    assert sched_run["run_count"] >= 1
    assert "latest_briefing" in sched_run

    # Vault HTTP endpoints
    v_res = client.get("/api/vault").json()
    assert "governance" in v_res
    v_exp = client.get("/api/vault/export")
    assert v_exp.status_code == 200
    v_dist = client.post("/api/vault/distill").json()
    assert "report" in v_dist

    # Daily endpoints
    tm_res = client.get("/api/daily/tomorrow?sport=basketball").json()
    assert "parlay_3leg" in tm_res
    gr_res = client.get("/api/daily/grading?sport=basketball").json()
    assert "summary" in gr_res


# ---------------------------------------------------------------------------
# 9. Security Module (SQLi/XSS Validation, Admin Guard, Oversize 413)
# ---------------------------------------------------------------------------
def test_security_controls(client):
    # SQLi/XSS rejected with 422
    bad = client.post("/api/predict", json={"sport": "basketball", "home_id": "<script>alert(1)</script>", "away_id": "DEN"})
    assert bad.status_code == 422

    # Admin token guard 401 vs 200
    old_token = sec.ADMIN_ACCESS_TOKEN
    try:
        sec.ADMIN_ACCESS_TOKEN = "pytest-admin-secret-999"
        r401 = client.post("/api/ai/config/clear")
        assert r401.status_code == 401
        r200 = client.post("/api/ai/config/clear", headers={"X-Admin-Token": "pytest-admin-secret-999"})
        assert r200.status_code == 200
    finally:
        sec.ADMIN_ACCESS_TOKEN = old_token

    # Oversized payload > 64KB rejected with 413
    huge = "A" * 70000
    r413 = client.post("/api/predict", content=huge, headers={"Content-Type": "application/json"})
    assert r413.status_code == 413


# ---------------------------------------------------------------------------
# 10. Database Adapter & Presentation PPTX Integrity
# ---------------------------------------------------------------------------
def test_db_adapter_and_pptx_integrity():
    assert DatabaseClient._normalize_turso_url("libsql://demo.turso.io") == "https://demo.turso.io"
    assert _TursoConnection._encode_arg(42) == {"type": "integer", "value": "42"}
    assert _TursoConnection._encode_arg(b"abc")["type"] == "blob"
    assert _TursoConnection._decode_cell({"type": "integer", "value": "7"}) == 7

    pptx_path = Path(__file__).resolve().parent.parent / "docs" / "Sports_WinRate_Analytics_Presentation.pptx"
    assert pptx_path.exists()
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    prs = Presentation(str(pptx_path))
    assert len(prs.slides) == 10
    pics_slide6 = [s for s in prs.slides[5].shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
    assert len(pics_slide6) == 2
