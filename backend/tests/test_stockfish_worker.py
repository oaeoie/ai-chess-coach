from concurrent.futures import ThreadPoolExecutor
import threading
import time
import chess
import chess.engine
from app.chess_core.stockfish_worker import StockfishWorker, resolve_stockfish_binary


class _FakeSimpleEngine:
    def __init__(self) -> None:
        self.active_calls = 0
        self.overlap_detected = False
        self.closed = False

    def analyse(self, board: chess.Board, limit: chess.engine.Limit, multipv: int = 1):
        if self.active_calls > 0:
            self.overlap_detected = True
        self.active_calls += 1
        try:
            time.sleep(0.01)
            legal = list(board.legal_moves)
            infos = []
            for idx, mv in enumerate(legal[:multipv]):
                score_cp = 45 - idx * 20
                infos.append(
                    {
                        "multipv": idx + 1,
                        "score": chess.engine.PovScore(chess.engine.Cp(score_cp), chess.WHITE),
                        "pv": [mv],
                    }
                )
            return infos if multipv > 1 else infos[0]
        finally:
            self.active_calls -= 1

    def quit(self) -> None:
        self.closed = True


def test_missing_binary_degrades_gracefully(tmp_path):
    worker = StockfishWorker(configured_path=str(tmp_path / "missing.exe"), project_root=tmp_path)
    assert worker.available is False
    result = worker.analyze(chess.STARTING_FEN)
    assert result.available is False
    assert result.error is not None and "Stockfish" in result.error
    worker.close()


def test_resolve_stockfish_prefers_configured_path(tmp_path):
    fake_bin = tmp_path / "stockfish.exe"
    fake_bin.write_text("dummy")
    assert resolve_stockfish_binary(str(fake_bin), tmp_path) == fake_bin

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    local_bin = bin_dir / "stockfish.exe"
    local_bin.write_text("dummy")
    assert resolve_stockfish_binary(None, tmp_path) == local_bin


def test_concurrent_calls_serialize_without_deadlock(tmp_path):
    fake = _FakeSimpleEngine()
    worker = StockfishWorker(
        configured_path=None,
        project_root=tmp_path,
        engine_factory=lambda _: fake,
    )
    assert worker.available is True

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda _: worker.analyze(chess.STARTING_FEN, multipv=3), range(10)))

    assert fake.overlap_detected is False
    assert all(r.available and len(r.lines) == 3 for r in results)

    cand = worker.evaluate_move(chess.STARTING_FEN, "e2e4")
    assert cand is not None
    assert cand.move_uci == "e2e4"
    assert cand.move_san == "e4"

    worker.close()
    assert fake.closed is True
