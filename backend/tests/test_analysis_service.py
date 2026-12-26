import chess
from app.db.database import init_db
from app.chess_core.stockfish_worker import EngineLine, StockfishAnalysis
from app.chess_core.maia_worker import MaiaAnalysis, MaiaPrediction
from app.chess_core.analysis_service import AnalysisService


class _FakeStockfish:
    available = True

    def __init__(self, best_cp: int, eval_by_move: dict[str, int]):
        self._best_cp = best_cp
        self._eval_by_move = eval_by_move

    def analyze(self, fen: str, multipv: int = 3, time_limit_ms: int = 400) -> StockfishAnalysis:
        board = chess.Board(fen)
        best_uci = next(iter(self._eval_by_move))
        mv = chess.Move.from_uci(best_uci)
        return StockfishAnalysis(
            available=True,
            lines=[
                EngineLine(
                    rank=1,
                    move_uci=best_uci,
                    move_san=board.san(mv),
                    eval_cp=self._best_cp,
                    pv_san=[board.san(mv)],
                    pv_uci=[best_uci],
                )
            ],
        )

    def evaluate_move(self, fen: str, move_uci: str, time_limit_ms: int = 400) -> EngineLine | None:
        if move_uci not in self._eval_by_move:
            return None
        board = chess.Board(fen)
        mv = chess.Move.from_uci(move_uci)
        return EngineLine(
            rank=1,
            move_uci=move_uci,
            move_san=board.san(mv),
            eval_cp=self._eval_by_move[move_uci],
            pv_san=[board.san(mv)],
            pv_uci=[move_uci],
        )


class _FakeMaia:
    available = True

    def __init__(self, preds: list[MaiaPrediction]):
        self._preds = preds

    def predict(self, fen: str, elo: int = 1450, top_k: int = 5) -> MaiaAnalysis:
        return MaiaAnalysis(available=True, elo=elo, win_prob_white=0.5, predictions=self._preds[:top_k])


def test_detects_tempting_blunder_at_spec_thresholds(tmp_db_path):
    init_db(tmp_db_path)
    fen = chess.STARTING_FEN
    # Best move e2e4 (+120cp); tempting move g1f3 (prob 0.32 >= 0.15, eval -80cp -> drop 200cp >= 150cp)
    # Rare blunder a2a3 (prob 0.10 < 0.15, eval -300cp) must NOT be flagged
    sf = _FakeStockfish(best_cp=120, eval_by_move={"e2e4": 120, "g1f3": -80, "a2a3": -300})
    maia = _FakeMaia(
        [
            MaiaPrediction(move_uci="g1f3", move_san="Nf3", probability=0.32),
            MaiaPrediction(move_uci="a2a3", move_san="a3", probability=0.10),
        ]
    )
    svc = AnalysisService(db_path=tmp_db_path, stockfish=sf, maia=maia, lichess_enabled=False)
    result = svc.analyze_position(fen=fen, moves_uci=[], elo=1450, skill_tier="intermediate")
    assert len(result.tempting_blunders) == 1
    assert result.tempting_blunders[0].move_uci == "g1f3"
    assert result.tempting_blunders[0].eval_drop_cp == 200
    assert result.tempting_blunders[0].maia_probability == 0.32


def test_detects_tempting_blunder_from_black_perspective(tmp_db_path):
    init_db(tmp_db_path)
    # Black to move after 1.e4
    fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
    # Best for Black is c7c5 (+20cp White); tempting blunder f7f6 (+250cp White -> drops Black by 230cp)
    sf = _FakeStockfish(best_cp=20, eval_by_move={"c7c5": 20, "f7f6": 250})
    maia = _FakeMaia([MaiaPrediction(move_uci="f7f6", move_san="f6", probability=0.22)])
    svc = AnalysisService(db_path=tmp_db_path, stockfish=sf, maia=maia, lichess_enabled=False)
    result = svc.analyze_position(fen=fen, moves_uci=["e2e4"], elo=1450, skill_tier="beginner")
    assert len(result.tempting_blunders) == 1
    assert result.tempting_blunders[0].move_uci == "f7f6"
    assert result.tempting_blunders[0].eval_drop_cp == 230


def test_lichess_stats_offline_failure_is_non_blocking_and_uses_tier_buckets(tmp_db_path):
    init_db(tmp_db_path)
    seen_buckets: list[str] = []

    def _failing_fetcher(fen: str, ratings_param: str):
        seen_buckets.append(ratings_param)
        raise ConnectionError("offline")

    sf = _FakeStockfish(best_cp=30, eval_by_move={"e2e4": 30})
    maia = _FakeMaia([MaiaPrediction(move_uci="e2e4", move_san="e4", probability=0.5)])
    svc = AnalysisService(
        db_path=tmp_db_path,
        stockfish=sf,
        maia=maia,
        lichess_enabled=True,
        lichess_fetcher=_failing_fetcher,
    )
    result = svc.analyze_position(fen=chess.STARTING_FEN, moves_uci=[], elo=1800, skill_tier="advanced")
    assert result.lichess_stats == []
    assert result.stockfish.available is True
    assert seen_buckets == ["1600,1800,2000"]
