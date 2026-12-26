import chess
from app.chess_core.maia_worker import MaiaWorker


def test_maia_clamps_elo_and_degrades_gracefully_when_uninstalled():
    def _failing_loader():
        raise ImportError("maia2 not installed")

    worker = MaiaWorker(device="cpu", loader=_failing_loader)
    res = worker.predict(chess.STARTING_FEN, elo=2500)
    assert res.available is False
    assert res.elo == 1900
    assert res.error is not None and "Maia" in res.error


def test_maia_predicts_sorted_legal_moves_and_picks_sparring_move():
    def _fake_predictor(fen: str, elo: int):
        return ({"e2e4": 0.48, "d2d4": 0.31, "g1f3": 0.12, "e1e8": 0.09}, 0.52)

    worker = MaiaWorker(device="cpu", predictor=_fake_predictor)
    res = worker.predict(chess.STARTING_FEN, elo=1450, top_k=5)
    assert res.available is True
    assert res.elo == 1450
    assert res.win_prob_white == 0.52
    # Illegal move e1e8 must be filtered out
    ucis = [p.move_uci for p in res.predictions]
    assert ucis == ["e2e4", "d2d4", "g1f3"]
    assert res.predictions[0].move_san == "e4"

    picked = worker.choose_sparring_move(chess.STARTING_FEN, elo=1450)
    assert picked is not None
    assert picked.move_uci in {"e2e4", "d2d4", "g1f3"}
