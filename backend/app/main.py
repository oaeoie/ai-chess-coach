from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes_analysis import router as analysis_router
from app.api.routes_architect import router as architect_router
from app.api.routes_coach import router as coach_router
from app.api.routes_drill import router as drill_router
from app.api.routes_repertoire import router as repertoire_router
from app.api.schemas import AppSettingsResponse, HealthResponse, UpdateSettingsRequest
from app.chess_core.analysis_service import AnalysisService
from app.chess_core.drill_scheduler import DrillScheduler
from app.chess_core.maia_worker import MaiaWorker
from app.chess_core.stockfish_worker import StockfishWorker
from app.coach.architect_service import ArchitectService
from app.coach.coach_service import CoachService
from app.coach.gemini_provider import GeminiProvider, LLMProvider
from app.config import Settings, load_settings
from app.db.database import get_app_settings, init_db, update_app_settings
from app.db.repertoire_repo import RepertoireRepository
from app.update_checker import UpdateChecker, UpdateStatusResponse


def create_app(
    settings: Settings | None = None,
    stockfish: Any = None,
    maia: Any = None,
    llm_provider: LLMProvider | None = None,
    static_dir: Path | None = None,
) -> FastAPI:
    cfg = settings or load_settings()
    init_db(cfg.db_path)

    owns_stockfish = stockfish is None
    sf_worker = stockfish if stockfish is not None else StockfishWorker(cfg.stockfish_path, cfg.project_root)
    maia_worker = maia if maia is not None else MaiaWorker(device=cfg.maia_device)

    provider: LLMProvider | None
    if llm_provider is not None:
        provider = llm_provider
    elif cfg.gemini_api_key:
        provider = GeminiProvider(api_key=cfg.gemini_api_key, model=cfg.gemini_model)
    else:
        provider = None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        if owns_stockfish:
            sf_worker.close()

    app = FastAPI(title="AI Chess Coach", version="0.2.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173", "http://127.0.0.1:8000", "http://localhost:8000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    analysis_service = AnalysisService(
        db_path=cfg.db_path,
        stockfish=sf_worker,
        maia=maia_worker,
        lichess_enabled=cfg.lichess_stats_enabled,
    )
    repertoire_repo = RepertoireRepository(cfg.db_path)
    app.state.settings = cfg
    app.state.stockfish = sf_worker
    app.state.maia = maia_worker
    app.state.analysis_service = analysis_service
    app.state.coach_service = CoachService(
        analysis_service=analysis_service,
        stockfish=sf_worker,
        provider=provider,
    )
    app.state.repertoire_repo = repertoire_repo
    app.state.drill_scheduler = DrillScheduler(cfg.db_path)
    app.state.architect_service = ArchitectService(
        repo=repertoire_repo,
        stockfish=sf_worker,
        maia=maia_worker,
        provider=provider,
    )
    app.state.update_checker = UpdateChecker(
        project_root=cfg.project_root,
        auto_update_enabled=cfg.auto_update_enabled,
    )

    @app.get("/api/health", response_model=HealthResponse)
    def api_health(request: Request) -> HealthResponse:
        sf = request.app.state.stockfish
        m = request.app.state.maia
        return HealthResponse(
            status="ok",
            stockfish_available=bool(sf.available),
            stockfish_error=getattr(sf, "error", None),
            maia_available=bool(m.available),
            maia_error=getattr(m, "error", None),
            gemini_configured=request.app.state.coach_service.provider is not None,
            gemini_model=request.app.state.settings.gemini_model,
            default_elo=request.app.state.settings.maia_default_elo,
        )

    @app.get("/api/update/status", response_model=UpdateStatusResponse)
    def api_update_status(request: Request, force: bool = False) -> UpdateStatusResponse:
        return request.app.state.update_checker.check(force=force)

    @app.get("/api/settings", response_model=AppSettingsResponse)
    def api_get_settings(request: Request) -> AppSettingsResponse:
        data = get_app_settings(request.app.state.settings.db_path)
        return AppSettingsResponse(**data)  # type: ignore[arg-type]

    @app.patch("/api/settings", response_model=AppSettingsResponse)
    def api_patch_settings(payload: UpdateSettingsRequest, request: Request) -> AppSettingsResponse:
        data = update_app_settings(
            request.app.state.settings.db_path,
            skill_tier=payload.skill_tier,
            user_rating=payload.user_rating,
            maia_elo=payload.maia_elo,
        )
        return AppSettingsResponse(**data)  # type: ignore[arg-type]

    app.include_router(analysis_router)
    app.include_router(coach_router)
    app.include_router(architect_router)
    app.include_router(repertoire_router)
    app.include_router(drill_router)

    resolved_static = (static_dir or (Path(__file__).resolve().parents[1] / "static")).resolve()
    index_html = resolved_static / "index.html"
    if resolved_static.is_dir() and index_html.is_file():
        assets_dir = resolved_static / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str):
            if full_path == "api" or full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not found")
            if full_path:
                try:
                    candidate = (resolved_static / full_path).resolve()
                except (OSError, ValueError):
                    candidate = None
                if candidate is not None and candidate.is_relative_to(resolved_static) and candidate.is_file():
                    return FileResponse(str(candidate))
            return FileResponse(str(index_html))

    return app
