from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from app.api.schemas import ArchitectChatRequest, GenerateChaptersRequest
from app.coach.architect_service import (
    ArchitectChatResponse,
    GenerateChapterInput,
    GenerateChaptersResponse,
)
from app.coach.gemini_provider import CoachUnavailableError


router = APIRouter(prefix="/api/architect", tags=["architect"])


@router.post("/chat", response_model=ArchitectChatResponse)
def api_architect_chat(payload: ArchitectChatRequest, request: Request) -> ArchitectChatResponse:
    try:
        return request.app.state.architect_service.chat(
            message=payload.message,
            side=payload.side,
            repertoire_id=payload.repertoire_id,
            history=payload.history,
            user_rating=payload.user_rating,
            skill_tier=payload.skill_tier,
            maia_elo=payload.maia_elo,
        )
    except CoachUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/generate-chapters", response_model=GenerateChaptersResponse)
def api_architect_generate_chapters(
    payload: GenerateChaptersRequest,
    request: Request,
) -> GenerateChaptersResponse:
    try:
        chapter_inputs = [
            GenerateChapterInput(
                title=ch.title,
                subtitle=ch.subtitle,
                theme=ch.theme,
                seed_moves_san=ch.seed_moves_san,
                target_plies=ch.target_plies,
            )
            for ch in payload.chapters
        ]
        return request.app.state.architect_service.generate_chapters(
            chapters=chapter_inputs,
            side=payload.side,
            repertoire_id=payload.repertoire_id,
            repertoire_name=payload.repertoire_name,
            elo=payload.elo,
            user_rating=payload.user_rating,
            skill_tier=payload.skill_tier,
        )
    except CoachUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
