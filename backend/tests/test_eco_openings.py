import chess
from app.chess_core.eco_openings import search_openings, match_opening


def test_search_openings_korean_and_english():
    ko_hits = search_openings("이탈리안")
    en_hits = search_openings("Caro-Kann")
    assert any(o.eco.startswith("C5") for o in ko_hits)
    assert any(o.eco.startswith("B1") for o in en_hits)


def test_match_opening_returns_longest_prefix():
    # 1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5 4.c3 -> Giuoco Piano (more specific than Italian Game)
    hit = match_opening(["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5", "c2c3"])
    assert hit is not None
    assert "Giuoco Piano" in hit.name_en or "주오코" in hit.name_ko
    assert len(hit.moves_uci) >= 6


def test_all_presets_have_valid_legal_moves():
    presets = search_openings("", limit=100)
    assert len(presets) >= 20
    for preset in presets:
        board = chess.Board()
        for uci in preset.moves_uci:
            move = chess.Move.from_uci(uci)
            assert move in board.legal_moves
            board.push(move)
        assert board.fen() == preset.fen
