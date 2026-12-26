from __future__ import annotations

import io
import chess
import chess.pgn
from fastapi import APIRouter, HTTPException, Request

from app.api.schemas import (
    AnalyzePositionRequest,
    MaiaPlayRequest,
    MaiaPlayResponse,
    ParseInputRequest,
    ParseInputResponse,
)
from app.chess_core.analysis_service import PositionAnalysis
from app.chess_core.board_facts import normalize_fen
from app.chess_core.eco_openings import OpeningPreset, search_openings


router = APIRouter(prefix="/api", tags=["analysis"])
_STANDARD_NORM = normalize_fen(chess.STARTING_FEN)


@router.get("/openings/search", response_model=list[OpeningPreset])
def api_search_openings(q: str = "", limit: int = 20) -> list[OpeningPreset]:
    return search_openings(query=q, limit=max(1, min(100, limit)))


@router.post("/analysis/position", response_model=PositionAnalysis)
def api_analyze_position(payload: AnalyzePositionRequest, request: Request) -> PositionAnalysis:
    try:
        chess.Board(payload.fen)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"잘못된 FEN입니다: {exc}") from exc

    analysis_service = request.app.state.analysis_service
    return analysis_service.analyze_position(
        fen=payload.fen,
        moves_uci=payload.moves_uci,
        elo=payload.elo,
        multipv=payload.multipv,
        skill_tier=payload.skill_tier,
    )


@router.post("/analysis/parse-input", response_model=ParseInputResponse)
def api_parse_input(payload: ParseInputRequest) -> ParseInputResponse:
    raw = payload.text.strip()
    if not raw:
        raise HTTPException(status_code=400, detail="PGN 또는 FEN을 입력해 주세요.")

    # Try bare FEN first (single line with 4-6 space-separated fields)
    if "\n" not in raw and len(raw.split()) in (4, 5, 6):
        try:
            board = chess.Board(raw)
            is_std = normalize_fen(board.fen()) == _STANDARD_NORM
            return ParseInputResponse(
                kind="fen",
                start_fen=board.fen(),
                is_standard_start=is_std,
                moves_uci=[],
                moves_san=[],
                current_fen=board.fen(),
            )
        except ValueError:
            pass

    # Try PGN
    game = chess.pgn.read_game(io.StringIO(raw))
    if game is None:
        raise HTTPException(status_code=400, detail="유효한 PGN 또는 FEN 형식이 아닙니다.")

    try:
        start_board = game.board()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"PGN의 FEN 헤더가 올바르지 않습니다: {exc}") from exc
    start_fen = start_board.fen()
    is_std = normalize_fen(start_fen) == _STANDARD_NORM

    moves_uci: list[str] = []
    moves_san: list[str] = []
    cur_board = start_board.copy()
    for move in game.mainline_moves():
        if move not in cur_board.legal_moves:
            break
        moves_san.append(cur_board.san(move))
        moves_uci.append(move.uci())
        cur_board.push(move)

    if not moves_uci and is_std and raw != chess.STARTING_FEN:
        raise HTTPException(status_code=400, detail="PGN에서 유효한 수순을 찾지 못했습니다.")

    return ParseInputResponse(
        kind="pgn",
        start_fen=start_fen,
        is_standard_start=is_std,
        moves_uci=moves_uci,
        moves_san=moves_san,
        current_fen=cur_board.fen(),
    )


@router.post("/maia/play", response_model=MaiaPlayResponse)
def api_maia_play(payload: MaiaPlayRequest, request: Request) -> MaiaPlayResponse:
    try:
        board = chess.Board(payload.fen)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"잘못된 FEN입니다: {exc}") from exc

    if board.is_game_over():
        return MaiaPlayResponse(available=True, error="게임이 이미 종료된 포지션입니다.")

    maia = request.app.state.maia
    picked = maia.choose_sparring_move(
        fen=board.fen(), elo=payload.elo, temperature=payload.temperature
    )
    if picked is None:
        return MaiaPlayResponse(
            available=False,
            error=maia.error or "Maia-2 엔진이 준비되지 않았습니다.",
        )
    return MaiaPlayResponse(
        available=True,
        move_uci=picked.move_uci,
        move_san=picked.move_san,
        probability=picked.probability,
    )
