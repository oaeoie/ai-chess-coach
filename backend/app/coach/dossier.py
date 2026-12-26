from __future__ import annotations

import re
from typing import Any

import chess
from pydantic import BaseModel

from app.chess_core.analysis_service import AnalysisService, PositionAnalysis
from app.chess_core.board_facts import BoardFacts, extract_board_facts
from app.chess_core.stockfish_worker import EngineLine


_TOKEN_RE = re.compile(r"[A-Za-z0-9=+#\-]+")


class PositionDossier(BaseModel):
    fen: str
    moves_san_history: list[str]
    opening_name_ko: str | None = None
    opening_name_en: str | None = None
    opening_eco: str | None = None
    board_facts: BoardFacts
    analysis: PositionAnalysis
    evaluated_candidate: EngineLine | None = None
    evaluated_expected: EngineLine | None = None


def _uci_history_to_san(moves_uci: list[str]) -> list[str]:
    board = chess.Board()
    san_list: list[str] = []
    for raw in moves_uci:
        try:
            mv = chess.Move.from_uci(raw.strip().lower())
        except ValueError:
            break
        if mv not in board.legal_moves:
            break
        san_list.append(board.san(mv))
        board.push(mv)
    return san_list


def extract_mentioned_legal_move(fen: str, text: str | None) -> chess.Move | None:
    if not text:
        return None
    board = chess.Board(fen)
    legal_by_san: dict[str, chess.Move] = {}
    legal_by_uci: dict[str, chess.Move] = {}
    for mv in board.legal_moves:
        san = board.san(mv)
        legal_by_san[san] = mv
        legal_by_san[san.rstrip("+#")] = mv
        legal_by_uci[mv.uci().lower()] = mv

    # Check tokens in order (skip tiny non-move ASCII noise)
    for token in _TOKEN_RE.findall(text):
        cleaned = token.strip()
        if cleaned in legal_by_san:
            return legal_by_san[cleaned]
        low = cleaned.lower()
        if low in legal_by_uci:
            return legal_by_uci[low]
        # Strip leading move numbers like "5.c3" or "5...Bc5"
        stripped = re.sub(r"^\d+\.+", "", cleaned)
        if stripped in legal_by_san:
            return legal_by_san[stripped]
    return None


def build_dossier(
    fen: str,
    moves_uci: list[str],
    analysis_service: AnalysisService,
    stockfish: Any,
    elo: int = 1450,
    skill_tier: str = "intermediate",
    mode: str = "plan",
    question: str | None = None,
    candidate_move_uci: str | None = None,
    expected_move_uci: str | None = None,
) -> PositionDossier:
    board = chess.Board(fen)
    canonical_fen = board.fen()
    facts = extract_board_facts(canonical_fen)
    analysis = analysis_service.analyze_position(
        fen=canonical_fen,
        moves_uci=moves_uci,
        elo=elo,
        multipv=3,
        skill_tier=skill_tier,
    )

    target_cand_uci = candidate_move_uci
    if not target_cand_uci and question:
        mentioned = extract_mentioned_legal_move(canonical_fen, question)
        if mentioned is not None:
            target_cand_uci = mentioned.uci()
    if not target_cand_uci and mode == "compare" and analysis.maia.available and analysis.maia.predictions:
        sf_top_ucis = {line.move_uci for line in analysis.stockfish.lines}
        for pred in analysis.maia.predictions:
            if pred.move_uci not in sf_top_ucis:
                target_cand_uci = pred.move_uci
                break

    eval_candidate: EngineLine | None = None
    if target_cand_uci and getattr(stockfish, "available", False):
        eval_candidate = stockfish.evaluate_move(canonical_fen, target_cand_uci, time_limit_ms=350)

    eval_expected: EngineLine | None = None
    if expected_move_uci and getattr(stockfish, "available", False):
        eval_expected = stockfish.evaluate_move(canonical_fen, expected_move_uci, time_limit_ms=350)

    return PositionDossier(
        fen=canonical_fen,
        moves_san_history=_uci_history_to_san(moves_uci),
        opening_name_ko=analysis.opening.name_ko if analysis.opening else None,
        opening_name_en=analysis.opening.name_en if analysis.opening else None,
        opening_eco=analysis.opening.eco if analysis.opening else None,
        board_facts=facts,
        analysis=analysis,
        evaluated_candidate=eval_candidate,
        evaluated_expected=eval_expected,
    )
