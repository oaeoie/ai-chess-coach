import sqlite3
from app.config import load_settings
from app.db.database import init_db, get_connection, get_app_settings, update_app_settings
from app.chess_core.board_facts import normalize_fen, extract_board_facts


def test_load_settings_defaults(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("MAIA_DEFAULT_ELO", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings = load_settings(env_file=tmp_path / ".env")
    assert settings.gemini_model == "gemini-helium"
    assert settings.maia_default_elo == 1450
    assert settings.maia_device == "cpu"
    assert settings.lichess_stats_enabled is True


def test_init_db_creates_tables_and_root_uniqueness(tmp_db_path):
    init_db(tmp_db_path)
    with get_connection(tmp_db_path) as conn:
        tables = {
            r["name"]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        indexes = {
            r["name"]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")
        }
    assert {"repertoires", "repertoire_chapters", "repertoire_nodes", "opening_stats_cache", "app_settings"}.issubset(tables)
    assert "uq_chapter_root_move" in indexes


def test_app_settings_defaults_and_persistence(tmp_db_path):
    init_db(tmp_db_path)
    defaults = get_app_settings(tmp_db_path)
    assert defaults["skill_tier"] == "intermediate"
    assert defaults["user_rating"] == 1200
    assert defaults["maia_elo"] == 1450

    updated = update_app_settings(tmp_db_path, skill_tier="advanced", user_rating=1750)
    assert updated["skill_tier"] == "advanced"
    assert updated["user_rating"] == 1750
    assert updated["maia_elo"] == 1800  # auto-mapped from rating/tier
    assert get_app_settings(tmp_db_path) == updated


def test_normalize_fen_strips_move_clocks():
    fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1"
    assert normalize_fen(fen) == "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3"


def test_extract_board_facts_detects_pin_hanging_and_pawns():
    # White Bb5 pins Black Nc6 to Ke8; Black Nd5 is attacked by Qc4 and undefended; White has doubled c-pawns and isolated a-pawn
    fen = "4k3/8/2n5/1B1n4/2Q5/2P5/P1P5/4K3 w - - 0 1"
    facts = extract_board_facts(fen)
    assert facts.turn == "white"
    assert facts.in_check is False
    assert any("c6" in p for p in facts.pinned_pieces)
    assert any("d5" in h for h in facts.hanging_pieces)
    assert "d" in facts.open_files
    assert any("c" in p for p in facts.pawn_structure["white_doubled"])
    assert any("a2" in p for p in facts.pawn_structure["white_isolated"])
    assert len(facts.legal_moves_san) > 0
