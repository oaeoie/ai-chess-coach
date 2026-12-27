from __future__ import annotations

import chess
import pytest

from app.chess_core.maia_worker import MaiaAnalysis, MaiaPrediction
from app.chess_core.stockfish_worker import EngineLine, StockfishAnalysis
from app.coach.chapter_builder import expand_chapter_lines, validate_seed_moves


class _FakeStockfish:
    available = True

    def __init__(self, responses: dict[str, list[tuple[str, int]]]):
        self._responses = responses

    def analyze(self, fen: str, multipv: int = 3, time_limit_ms: int = 400) -> StockfishAnalysis:
        board = chess.Board(fen)
        key = " ".join(fen.split(" ")[:4])
        choices = self._responses.get(key)
        if not choices:
            legal = list(board.legal_moves)[:multipv]
            choices = [(m.uci(), 20 - i * 10) for i, m in enumerate(legal)]
        lines: list[EngineLine] = []
        for idx, (uci, cp) in enumerate(choices[:multipv], start=1):
            mv = chess.Move.from_uci(uci)
            if mv not in board.legal_moves:
                continue
            san = board.san(mv)
            lines.append(EngineLine(rank=idx, move_uci=uci, move_san=san, eval_cp=cp, pv_san=[san], pv_uci=[uci]))
        return StockfishAnalysis(available=True, lines=lines)


class _FakeMaia:
    available = True

    def __init__(self, responses: dict[str, list[tuple[str, float]]]):
        self._responses = responses

    def predict(self, fen: str, elo: int = 1450, top_k: int = 5) -> MaiaAnalysis:
        board = chess.Board(fen)
        key = " ".join(fen.split(" ")[:4])
        choices = self._responses.get(key)
        if not choices:
            legal = list(board.legal_moves)[:2]
            choices = [(m.uci(), 0.5 / (i + 1)) for i, m in enumerate(legal)]
        preds: list[MaiaPrediction] = []
        for uci, prob in choices[:top_k]:
            mv = chess.Move.from_uci(uci)
            if mv not in board.legal_moves:
                continue
            preds.append(MaiaPrediction(move_uci=uci, move_san=board.san(mv), probability=prob))
        return MaiaAnalysis(available=True, elo=elo, predictions=preds)


class _UnavailableEngine:
    available = False


def test_validate_seed_moves_parses_numbered_san_and_trims_hallucinated_suffix():
    sans, ucis = validate_seed_moves(["1.e4", "1...e5", "2. Nf3!", "Nc6", "3.Bc4", "Qh9", "Bc5"])
    assert sans == ["e4", "e5", "Nf3", "Nc6", "Bc4"]
    assert ucis == ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"]

    with pytest.raises(ValueError):
        validate_seed_moves(["Zz9", "Ke9"])


def test_expand_chapter_lines_builds_legal_mainline_and_maia_sidelines():
    # Italian Game seed: 1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5 (6 plies)
    seed_uci = ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5"]
    board = chess.Board()
    for u in seed_uci:
        board.push_uci(u)
    after_bc5 = " ".join(board.fen().split(" ")[:4])

    board_after_c3 = board.copy()
    board_after_c3.push_uci("c2c3")
    after_c3 = " ".join(board_after_c3.fen().split(" ")[:4])

    sf = _FakeStockfish(
        {
            after_bc5: [("c2c3", 25), ("d2d3", 15)],
        }
    )
    maia = _FakeMaia(
        {
            after_c3: [("g8f6", 0.58), ("d7d6", 0.27), ("d8e7", 0.08)],
        }
    )

    lines = expand_chapter_lines(
        seed_moves_uci=seed_uci,
        side="white",
        stockfish=sf,
        maia=maia,
        elo=1450,
        target_plies=10,
        max_sidelines=2,
    )

    assert len(lines) >= 2
    mainline = lines[0]
    assert mainline.is_mainline is True
    assert mainline.moves_uci[:6] == seed_uci
    assert mainline.moves_uci[6] == "c2c3"
    assert mainline.moves_uci[7] == "g8f6"
    assert len(mainline.moves_uci) == 10

    sidelines = [l for l in lines if not l.is_mainline]
    assert any(l.moves_uci[7] == "d7d6" for l in sidelines)
    # Low-probability 0.08 move should NOT become a sideline
    assert not any(l.moves_uci[7] == "d8e7" for l in sidelines)

    # Verify every single move in every generated line is 100% legal from move 1
    for line in lines:
        verify = chess.Board()
        for uci in line.moves_uci:
            mv = chess.Move.from_uci(uci)
            assert mv in verify.legal_moves
            verify.push(mv)
        assert verify.fen() == line.fen_end


def test_expand_chapter_lines_degrades_cleanly_without_engines():
    # Known ECO seed can still expand cleanly via ECO catalog fallback
    seed_uci = ["e2e4", "c7c6", "d2d4", "d7d5"]
    lines = expand_chapter_lines(
        seed_moves_uci=seed_uci,
        side="black",
        stockfish=_UnavailableEngine(),
        maia=_UnavailableEngine(),
        elo=1450,
        target_plies=8,
        max_sidelines=2,
    )
    assert len(lines) >= 1
    assert lines[0].is_mainline is True
    assert lines[0].moves_uci[:4] == seed_uci
    for line in lines:
        verify = chess.Board()
        for uci in line.moves_uci:
            mv = chess.Move.from_uci(uci)
            assert mv in verify.legal_moves
            verify.push(mv)

    # Off-book seed with no engines still returns exact seed line without crashing
    offbook = expand_chapter_lines(
        seed_moves_uci=["a2a3", "h7h6"],
        side="white",
        stockfish=_UnavailableEngine(),
        maia=_UnavailableEngine(),
        target_plies=8,
    )
    assert len(offbook) == 1
    assert offbook[0].moves_uci == ["a2a3", "h7h6"]


def test_final_ply_opponent_sideline_still_gets_user_response():
    # White repertoire with target_plies=8: ply 8 is Black's turn.
    # A Black sideline at ply 8 must still receive White's reply at ply 9.
    seed_uci = ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5", "c2c3"]  # 7 plies
    board = chess.Board()
    for u in seed_uci:
        board.push_uci(u)
    after_c3 = " ".join(board.fen().split(" ")[:4])

    sf = _FakeStockfish({})
    maia = _FakeMaia({after_c3: [("g8f6", 0.6), ("d7d6", 0.28)]})

    lines = expand_chapter_lines(
        seed_moves_uci=seed_uci,
        side="white",
        stockfish=sf,
        maia=maia,
        target_plies=8,
        max_sidelines=1,
    )
    sidelines = [l for l in lines if not l.is_mainline]
    assert len(sidelines) == 1
    assert sidelines[0].branch_ply == 8
    # Must have at least ply 9 (White's response to 4...d6)
    assert len(sidelines[0].moves_uci) >= 9
