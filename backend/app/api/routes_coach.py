from __future__ import annotations

import chess
from fastapi import APIRouter, HTTPException, Request

from app.api.schemas import CoachAskRequest
from app.coach.coach_service import CoachResponse
from app.coach.gemini_provider import CoachUnavailableError


router = APIRouter(prefix="/api/coach", tags=["coach"])


@router.post("/ask", response_model=CoachResponse)
def api_coach_ask(payload: CoachAskRequest, request: Request) -> CoachResponse:
    try:
        chess.Board(payload.fen)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"잘못된 FEN입니다: {exc}") from exc

    coach_service = request.app.state.coach_service
    try:
        return coach_service.ask(
            fen=payload.fen,
            moves_uci=payload.moves_uci,
            mode=payload.mode,
            elo=payload.elo,
            user_rating=payload.user_rating,
            skill_tier=payload.skill_tier,
            question=payload.question,
            candidate_move_uci=payload.candidate_move_uci,
            expected_move_uci=payload.expected_move_uci,
            history=payload.history,
        )
    except CoachUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
