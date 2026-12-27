from __future__ import annotations

import re
from typing import Any, Literal

import chess
from pydantic import BaseModel

from app.chess_core.eco_openings import search_openings


_MOVE_NUM_PREFIX_RE = re.compile(r"^\d+\.+")
_ANNOT_SUFFIX_RE = re.compile(r"[!?]+$")


class ExpandedLine(BaseModel):
    moves_uci: list[str]
    moves_san: list[str]
    fen_end: str
    is_mainline: bool
    branch_ply: int = 0
    maia_prob: float | None = None
    eval_cp: int | None = None


def _tokenize_raw_san(seed_moves_san: list[str]) -> list[str]:
    tokens: list[str] = []
    for raw in seed_moves_san:
        if not isinstance(raw, str):
            continue
        for piece in raw.strip().split():
            cleaned = _MOVE_NUM_PREFIX_RE.sub("", piece).strip()
            cleaned = _ANNOT_SUFFIX_RE.sub("", cleaned).strip()
            if cleaned and cleaned not in ("...", "*"):
                tokens.append(cleaned)
    return tokens


def validate_seed_moves(seed_moves_san: list[str]) -> tuple[list[str], list[str]]:
    """Validate SAN moves from move 1, trimming any trailing hallucinated/illegal tokens."""
    board = chess.Board()
    canonical_san: list[str] = []
    moves_uci: list[str] = []

    for token in _tokenize_raw_san(seed_moves_san):
        move: chess.Move | None = None
        try:
            move = board.parse_san(token)
        except ValueError:
            try:
                candidate = chess.Move.from_uci(token.lower())
                if candidate in board.legal_moves:
                    move = candidate
            except ValueError:
                move = None

        if move is None or move not in board.legal_moves:
            break
        canonical_san.append(board.san(move))
        moves_uci.append(move.uci())
        board.push(move)

    if not moves_uci:
        raise ValueError("유효한 오프닝 수순을 1수부터 파싱하지 못했습니다.")
    return canonical_san, moves_uci


def _eco_continuations(moves_uci: list[str]) -> list[str]:
    n = len(moves_uci)
    found: list[str] = []
    for preset in search_openings("", limit=200):
        if len(preset.moves_uci) > n and preset.moves_uci[:n] == moves_uci:
            nxt = preset.moves_uci[n]
            if nxt not in found:
                found.append(nxt)
    return found


def _is_user_turn(board: chess.Board, side: Literal["white", "black"]) -> bool:
    return (board.turn == chess.WHITE) if side == "white" else (board.turn == chess.BLACK)


def _pick_user_move(
    board: chess.Board,
    moves_uci: list[str],
    stockfish: Any | None,
    maia: Any | None,
    elo: int,
    stockfish_time_ms: int,
) -> tuple[chess.Move | None, int | None]:
    if stockfish is not None and getattr(stockfish, "available", False):
        sf = stockfish.analyze(board.fen(), multipv=2, time_limit_ms=stockfish_time_ms)
        if sf.available and sf.lines:
            try:
                mv = chess.Move.from_uci(sf.lines[0].move_uci)
                if mv in board.legal_moves:
                    return mv, sf.lines[0].eval_cp
            except ValueError:
                pass

    for eco_uci in _eco_continuations(moves_uci):
        try:
            mv = chess.Move.from_uci(eco_uci)
            if mv in board.legal_moves:
                return mv, None
        except ValueError:
            continue

    if maia is not None and getattr(maia, "available", False):
        maia_res = maia.predict(board.fen(), elo=elo, top_k=3)
        if maia_res.available and maia_res.predictions:
            try:
                mv = chess.Move.from_uci(maia_res.predictions[0].move_uci)
                if mv in board.legal_moves:
                    return mv, None
            except ValueError:
                pass

    return None, None


def _pick_opponent_moves(
    board: chess.Board,
    moves_uci: list[str],
    stockfish: Any | None,
    maia: Any | None,
    elo: int,
    stockfish_time_ms: int,
) -> tuple[chess.Move | None, float | None, list[tuple[chess.Move, float | None]]]:
    """Return (primary_move, primary_maia_prob, sideline_candidates)."""
    if maia is not None and getattr(maia, "available", False):
        maia_res = maia.predict(board.fen(), elo=elo, top_k=5)
        if maia_res.available and maia_res.predictions:
            valid: list[tuple[chess.Move, float]] = []
            for pred in maia_res.predictions:
                try:
                    mv = chess.Move.from_uci(pred.move_uci)
                except ValueError:
                    continue
                if mv in board.legal_moves:
                    valid.append((mv, float(pred.probability)))
            if valid:
                primary_mv, primary_prob = valid[0]
                sidelines = [(mv, prob) for mv, prob in valid[1:] if prob >= 0.18]
                return primary_mv, primary_prob, sidelines

    eco_nexts = _eco_continuations(moves_uci)
    if eco_nexts:
        valid_eco: list[chess.Move] = []
        for eco_uci in eco_nexts:
            try:
                mv = chess.Move.from_uci(eco_uci)
                if mv in board.legal_moves:
                    valid_eco.append(mv)
            except ValueError:
                continue
        if valid_eco:
            return valid_eco[0], None, [(mv, None) for mv in valid_eco[1:2]]

    if stockfish is not None and getattr(stockfish, "available", False):
        sf = stockfish.analyze(board.fen(), multipv=3, time_limit_ms=stockfish_time_ms)
        if sf.available and sf.lines:
            primary_line = sf.lines[0]
            try:
                primary_mv = chess.Move.from_uci(primary_line.move_uci)
            except ValueError:
                primary_mv = None
            if primary_mv is not None and primary_mv in board.legal_moves:
                sidelines: list[tuple[chess.Move, float | None]] = []
                for alt in sf.lines[1:]:
                    try:
                        alt_mv = chess.Move.from_uci(alt.move_uci)
                    except ValueError:
                        continue
                    if alt_mv not in board.legal_moves:
                        continue
                    if primary_line.eval_cp is not None and alt.eval_cp is not None:
                        if abs(primary_line.eval_cp - alt.eval_cp) > 80:
                            continue
                    sidelines.append((alt_mv, None))
                return primary_mv, None, sidelines

    return None, None, []


def expand_chapter_lines(
    seed_moves_uci: list[str],
    side: Literal["white", "black"],
    stockfish: Any | None,
    maia: Any | None,
    elo: int = 1450,
    target_plies: int = 10,
    max_sidelines: int = 2,
    stockfish_time_ms: int = 180,
) -> list[ExpandedLine]:
    if not seed_moves_uci:
        raise ValueError("seed_moves_uci가 비어 있습니다.")

    board = chess.Board()
    main_uci: list[str] = []
    main_san: list[str] = []
    for raw_uci in seed_moves_uci:
        try:
            mv = chess.Move.from_uci(raw_uci.strip().lower())
        except ValueError as exc:
            raise ValueError(f"잘못된 UCI 수입니다: {raw_uci}") from exc
        if mv not in board.legal_moves:
            raise ValueError(f"합법 수가 아닙니다: {raw_uci}")
        main_san.append(board.san(mv))
        main_uci.append(mv.uci())
        board.push(mv)

    clamped_target = max(len(main_uci), min(16, int(target_plies)))
    clamped_sidelines = max(0, min(3, int(max_sidelines)))

    # Track opponent sideline candidates discovered while expanding mainline:
    # (prefix_uci, prefix_san, alt_move, alt_maia_prob, branch_ply)
    branch_candidates: list[tuple[list[str], list[str], chess.Move, float | None, int]] = []
    last_eval_cp: int | None = None

    while len(main_uci) < clamped_target and not board.is_game_over():
        if _is_user_turn(board, side):
            mv, eval_cp = _pick_user_move(board, main_uci, stockfish, maia, elo, stockfish_time_ms)
            if mv is None:
                break
            if eval_cp is not None:
                last_eval_cp = eval_cp
            main_san.append(board.san(mv))
            main_uci.append(mv.uci())
            board.push(mv)
        else:
            mv, _prob, alt_candidates = _pick_opponent_moves(
                board, main_uci, stockfish, maia, elo, stockfish_time_ms
            )
            if mv is None:
                break
            branch_ply = len(main_uci) + 1
            for alt_mv, alt_prob in alt_candidates:
                branch_candidates.append(
                    (list(main_uci), list(main_san), alt_mv, alt_prob, branch_ply)
                )
            main_san.append(board.san(mv))
            main_uci.append(mv.uci())
            board.push(mv)

    results: list[ExpandedLine] = [
        ExpandedLine(
            moves_uci=main_uci,
            moves_san=main_san,
            fen_end=board.fen(),
            is_mainline=True,
            branch_ply=0,
            maia_prob=None,
            eval_cp=last_eval_cp,
        )
    ]

    if clamped_sidelines == 0 or not branch_candidates:
        return results

    # Prefer highest Maia probability first, then earliest branch ply
    branch_candidates.sort(
        key=lambda item: (
            1 if item[3] is not None else 0,
            item[3] if item[3] is not None else 0.0,
            -item[4],
        ),
        reverse=True,
    )

    seen_signatures: set[tuple[str, ...]] = {tuple(main_uci)}
    added_sidelines = 0
    for prefix_uci, prefix_san, alt_mv, alt_prob, branch_ply in branch_candidates:
        if added_sidelines >= clamped_sidelines:
            break
        side_board = chess.Board()
        for u in prefix_uci:
            side_board.push_uci(u)
        if alt_mv not in side_board.legal_moves:
            continue

        line_uci = list(prefix_uci)
        line_san = list(prefix_san)
        line_san.append(side_board.san(alt_mv))
        line_uci.append(alt_mv.uci())
        side_board.push(alt_mv)

        # Extend 1-3 plies so the user always gets at least one concrete response
        side_target = min(16, max(branch_ply + 1, min(clamped_target, branch_ply + 3)))
        side_eval_cp: int | None = None
        while len(line_uci) < side_target and not side_board.is_game_over():
            if _is_user_turn(side_board, side):
                mv, eval_cp = _pick_user_move(side_board, line_uci, stockfish, maia, elo, stockfish_time_ms)
                if mv is None:
                    break
                if eval_cp is not None:
                    side_eval_cp = eval_cp
                line_san.append(side_board.san(mv))
                line_uci.append(mv.uci())
                side_board.push(mv)
                # If we already answered the opponent's sideline and reached >= branch_ply + 1,
                # stop cleanly on user move once near target
                if len(line_uci) >= side_target - 1:
                    break
            else:
                mv, _p, _alts = _pick_opponent_moves(
                    side_board, line_uci, stockfish, maia, elo, stockfish_time_ms
                )
                if mv is None:
                    break
                line_san.append(side_board.san(mv))
                line_uci.append(mv.uci())
                side_board.push(mv)

        sig = tuple(line_uci)
        if sig in seen_signatures:
            continue
        seen_signatures.add(sig)
        results.append(
            ExpandedLine(
                moves_uci=line_uci,
                moves_san=line_san,
                fen_end=side_board.fen(),
                is_mainline=False,
                branch_ply=branch_ply,
                maia_prob=round(alt_prob, 4) if alt_prob is not None else None,
                eval_cp=side_eval_cp,
            )
        )
        added_sidelines += 1

    return results
