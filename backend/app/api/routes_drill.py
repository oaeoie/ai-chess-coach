from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from app.api.schemas import DrillAttemptRequest, DrillNextRequest
from app.chess_core.drill_scheduler import AttemptResult, DrillSessionLine


router = APIRouter(prefix="/api/drill", tags=["drill"])


@router.post("/next", response_model=DrillSessionLine | None)
def api_drill_next(payload: DrillNextRequest, request: Request) -> DrillSessionLine | None:
    return request.app.state.drill_scheduler.select_next_line(
        repertoire_id=payload.repertoire_id,
        chapter_id=payload.chapter_id,
    )


@router.post("/attempt", response_model=AttemptResult)
def api_drill_attempt(payload: DrillAttemptRequest, request: Request) -> AttemptResult:
    try:
        return request.app.state.drill_scheduler.grade_attempt(
            node_id=payload.node_id,
            attempted_move_uci=payload.attempted_move_uci,
            assisted=payload.assisted,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
