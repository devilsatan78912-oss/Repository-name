"""FastAPI entry point for the Sports Win-Rate Analytics Platform."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, Dict, Optional

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.ai_analyst import SportsAIAnalyst
from src.backtester import SportsBacktester
from src.config import ADMIN_ACCESS_TOKEN, APP_HOST, APP_PORT, ENABLE_API_DOCS, SPORT_METADATA, STATIC_DIR
from src.daily_tracker import DailyPredictionTracker
from src.data_fetcher import SportsDataFetcher
from src.knowledge_vault import KnowledgeVault
from src.math_engine import SportsMathEngine
from src.scheduler import WinRateScheduler
from src.security import RateLimitMiddleware, SecurityHeadersMiddleware, verify_admin_token

# Core singletons
fetcher = SportsDataFetcher()
engine = SportsMathEngine()
vault = KnowledgeVault()
analyst = SportsAIAnalyst()
backtester = SportsBacktester(fetcher, engine)
daily_tracker = DailyPredictionTracker()
scheduler = WinRateScheduler(fetcher, engine, vault, analyst, daily_tracker=daily_tracker)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Cold-start seed so Knowledge Vault has initial verified hits & post-mortems
    vault.seed_initial_records_if_empty(fetcher, engine)
    scheduler.start()
    yield
    scheduler.stop()


app = FastAPI(
    title="Sports Win-Rate Analytics Platform",
    description="多運動勝率數據分析與預測系統（離散數學 + 知識寶庫 + 30 分鐘排程 + AI 簡報）",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if ENABLE_API_DOCS else None,
    redoc_url="/redoc" if ENABLE_API_DOCS else None,
    openapi_url="/openapi.json" if ENABLE_API_DOCS else None,
)

# Security middlewares (OWASP HTTP headers, payload cap, per-IP sliding-window rate limiter)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RateLimitMiddleware)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ---------------------------------------------------------------------------
# Request Schemas (strict input validation)
# ---------------------------------------------------------------------------

class PredictRequest(BaseModel):
    sport: str = Field(..., pattern="^(basketball|baseball|soccer)$")
    home_id: str = Field(..., pattern="^[A-Za-z0-9_-]{2,12}$")
    away_id: str = Field(..., pattern="^[A-Za-z0-9_-]{2,12}$")
    use_vault_adaptive: bool = True


class RecordOutcomeRequest(BaseModel):
    sport: str = Field(..., pattern="^(basketball|baseball|soccer)$")
    home_id: str = Field(..., pattern="^[A-Za-z0-9_-]{2,12}$")
    away_id: str = Field(..., pattern="^[A-Za-z0-9_-]{2,12}$")
    actual_home_win: int = Field(..., ge=0, le=1)
    explicit_cause: Optional[str] = Field(default=None, max_length=120)


class AIConfigRequest(BaseModel):
    provider_mode: Optional[str] = Field(default="auto", pattern="^(auto|gemini|openai|rule_engine)$")
    gemini_api_key: Optional[str] = Field(default=None, max_length=256)
    gemini_model: Optional[str] = Field(default=None, max_length=64)
    openai_api_key: Optional[str] = Field(default=None, max_length=256)
    openai_model: Optional[str] = Field(default=None, max_length=64)
    test_connection: bool = True


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/meta")
def get_meta() -> Dict[str, Any]:
    return {
        "sports": SPORT_METADATA,
        "ai_status": analyst.get_provider_status(),
        "sync_meta": fetcher.get_sync_meta(),
        "scheduler": scheduler.get_status(),
        "security": {
            "admin_guard_enabled": bool(ADMIN_ACCESS_TOKEN),
            "csp_enabled": True,
            "rate_limit_enabled": True,
        },
        "database": vault.db.get_backend_info(),
    }


@app.get("/api/teams")
def list_teams(sport: str = Query("basketball", pattern="^(basketball|baseball|soccer)$")) -> Dict[str, Any]:
    try:
        teams = fetcher.list_teams(sport)
        return {"sport": sport, "teams": teams}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/schedule")
def get_live_schedule(sport: str = Query("basketball", pattern="^(basketball|baseball|soccer)$")) -> Dict[str, Any]:
    return {
        "sport": sport,
        "source": fetcher.get_sync_meta()["sources"].get(sport, "local_fallback"),
        "games": fetcher.get_live_schedule(sport),
    }


@app.get("/api/daily/tomorrow")
def get_tomorrow_predictions(
    sport: str = Query("basketball", pattern="^(basketball|baseball|soccer)$"),
) -> Dict[str, Any]:
    return daily_tracker.generate_tomorrow_board(sport, fetcher, engine, vault)


@app.get("/api/daily/grading")
def get_daily_grading(
    sport: str = Query("basketball", pattern="^(basketball|baseball|soccer)$"),
) -> Dict[str, Any]:
    return daily_tracker.auto_grade_yesterday(sport, fetcher, engine, vault)


@app.post("/api/daily/sync-grade")
def sync_daily_grading(
    sport: str = Query("basketball", pattern="^(basketball|baseball|soccer)$"),
) -> Dict[str, Any]:
    fetcher.fetch_public_api_snapshot(sport, timeout=4.0)
    return daily_tracker.auto_grade_yesterday(sport, fetcher, engine, vault, force_refresh=True)


@app.post("/api/predict")
def predict_match(req: PredictRequest) -> Dict[str, Any]:
    if req.home_id.upper() == req.away_id.upper():
        raise HTTPException(status_code=400, detail="主隊與客隊不能相同，請選擇不同隊伍。")
    try:
        home = fetcher.get_team(req.sport, req.home_id)
        away = fetcher.get_team(req.sport, req.away_id)
        edges = fetcher.get_matchup_edges(req.sport)
        adjustments = vault.get_adaptive_adjustments(req.sport) if req.use_vault_adaptive else None
        return engine.predict_match(req.sport, home, away, edges, vault_adjustments=adjustments)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/ai-analyze")
def ai_analyze(req: PredictRequest) -> Dict[str, Any]:
    pred = predict_match(req)
    vault_summary = vault.get_summary(req.sport)
    return analyst.generate_pregame_briefing(pred, vault_summary)


@app.get("/api/ai/config")
def get_ai_config() -> Dict[str, Any]:
    return analyst.get_provider_status()


@app.post("/api/ai/config", dependencies=[Depends(verify_admin_token)])
def update_ai_config(req: AIConfigRequest) -> Dict[str, Any]:
    status = analyst.update_config(
        provider_mode=req.provider_mode,
        gemini_api_key=req.gemini_api_key,
        gemini_model=req.gemini_model,
        openai_api_key=req.openai_api_key,
        openai_model=req.openai_model,
    )
    test_result = analyst.test_connection() if req.test_connection else None
    return {"status": status, "test": test_result}


@app.post("/api/ai/config/clear", dependencies=[Depends(verify_admin_token)])
def clear_ai_config() -> Dict[str, Any]:
    return {"status": analyst.clear_keys()}


@app.get("/api/backtest")
def run_backtest(
    sport: str = Query("basketball", pattern="^(basketball|baseball|soccer)$"),
    days: int = Query(30, ge=14, le=180),
) -> Dict[str, Any]:
    adjustments = vault.get_adaptive_adjustments(sport)
    return backtester.run_backtest(sport=sport, days=days, vault_adjustments=adjustments)


@app.get("/api/vault")
def get_vault_summary(sport: Optional[str] = Query(None)) -> Dict[str, Any]:
    if sport and sport not in ("basketball", "baseball", "soccer"):
        raise HTTPException(status_code=400, detail="Invalid sport filter")
    return vault.get_summary(sport)


@app.post("/api/vault/record", dependencies=[Depends(verify_admin_token)])
def record_vault_outcome(req: RecordOutcomeRequest) -> Dict[str, Any]:
    pred = predict_match(
        PredictRequest(sport=req.sport, home_id=req.home_id, away_id=req.away_id, use_vault_adaptive=True)
    )
    sp_code = {"basketball": "NBA", "baseball": "MLB", "soccer": "EPL"}.get(req.sport, req.sport.upper())
    match_id = f"MANUAL-{sp_code}-{req.home_id}-{req.away_id}-{vault.get_summary(req.sport)['total_predictions'] + 1}"
    res = vault.record_outcome(
        match_id=match_id,
        sport=req.sport,
        prediction=pred,
        actual_home_win=req.actual_home_win,
        explicit_cause=req.explicit_cause,
    )
    return {"recorded": res, "updated_weights": engine.get_effective_weights(req.sport, vault.get_adaptive_adjustments(req.sport))}


@app.post("/api/vault/distill", dependencies=[Depends(verify_admin_token)])
def distill_vault() -> Dict[str, Any]:
    return vault.distill_and_prune(ai_analyst=analyst)


@app.get("/api/vault/export")
def export_vault() -> JSONResponse:
    data = vault.export_json()
    return JSONResponse(
        content=data,
        headers={"Content-Disposition": 'attachment; filename="knowledge_vault_export.json"'},
    )


@app.get("/api/scheduler/status")
def get_scheduler_status() -> Dict[str, Any]:
    return scheduler.get_status()


@app.post("/api/scheduler/trigger", dependencies=[Depends(verify_admin_token)])
def trigger_scheduler_now() -> Dict[str, Any]:
    return scheduler.run_update_cycle(simulate_shift=False)


if __name__ == "__main__":
    uvicorn.run("app:app", host=APP_HOST, port=APP_PORT, reload=False)
