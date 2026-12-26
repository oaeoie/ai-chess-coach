from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Iterator, Literal

SkillTier = Literal["beginner", "intermediate", "advanced"]

TIER_PRESETS: dict[SkillTier, dict[str, int]] = {
    "beginner": {"user_rating": 900, "maia_elo": 1150},
    "intermediate": {"user_rating": 1200, "maia_elo": 1450},
    "advanced": {"user_rating": 1700, "maia_elo": 1800},
}


def map_chesscom_rating_to_maia_elo(user_rating: int) -> int:
    """Approximate Lichess/Maia-2 Elo from a Chess.com rating, clamped to [1100, 1900]."""
    clamped_rating = max(600, min(2200, int(user_rating)))
    if clamped_rating <= 1000:
        mapped = clamped_rating + 250
    elif clamped_rating <= 1500:
        mapped = clamped_rating + 250
    elif clamped_rating <= 1800:
        mapped = 1750 + int((clamped_rating - 1500) * 0.25)
    else:
        mapped = 1825 + int((clamped_rating - 1800) * 0.2)
    rounded = int(round(mapped / 50.0) * 50)
    return max(1100, min(1900, rounded))


def infer_skill_tier(user_rating: int) -> SkillTier:
    if user_rating < 1050:
        return "beginner"
    if user_rating < 1550:
        return "intermediate"
    return "advanced"


@contextmanager
def get_connection(db_path: Path) -> Iterator[sqlite3.Connection]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS repertoires (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    side TEXT NOT NULL CHECK(side IN ('white', 'black')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS repertoire_nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    repertoire_id INTEGER NOT NULL REFERENCES repertoires(id) ON DELETE CASCADE,
    parent_id INTEGER REFERENCES repertoire_nodes(id) ON DELETE CASCADE,
    ply INTEGER NOT NULL,
    move_san TEXT NOT NULL,
    move_uci TEXT NOT NULL,
    fen TEXT NOT NULL,
    normalized_fen TEXT NOT NULL,
    priority INTEGER NOT NULL DEFAULT 0,
    comment_title TEXT NOT NULL DEFAULT '',
    comment_body TEXT NOT NULL DEFAULT '',
    arrows_json TEXT NOT NULL DEFAULT '[]',
    highlights_json TEXT NOT NULL DEFAULT '[]',
    sm2_ease REAL NOT NULL DEFAULT 2.5,
    sm2_interval_days REAL NOT NULL DEFAULT 0.0,
    sm2_reps INTEGER NOT NULL DEFAULT 0,
    sm2_lapses INTEGER NOT NULL DEFAULT 0,
    next_due_at TEXT,
    UNIQUE(repertoire_id, parent_id, move_uci)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_repertoire_root_move
    ON repertoire_nodes(repertoire_id, move_uci)
    WHERE parent_id IS NULL;

CREATE INDEX IF NOT EXISTS idx_repertoire_nodes_norm_fen
    ON repertoire_nodes(repertoire_id, normalized_fen);

CREATE TABLE IF NOT EXISTS opening_stats_cache (
    normalized_fen TEXT PRIMARY KEY,
    payload_json TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def init_db(db_path: Path) -> None:
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        defaults = {
            "skill_tier": "intermediate",
            "user_rating": "1200",
            "maia_elo": "1450",
        }
        for key, value in defaults.items():
            conn.execute(
                "INSERT OR IGNORE INTO app_settings (key, value) VALUES (?, ?)",
                (key, value),
            )


def get_app_settings(db_path: Path) -> dict[str, str | int]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
    data = {row["key"]: row["value"] for row in rows}
    tier = data.get("skill_tier", "intermediate")
    if tier not in TIER_PRESETS:
        tier = "intermediate"
    user_rating = max(600, min(2200, int(data.get("user_rating", "1200"))))
    maia_elo = max(1100, min(1900, int(data.get("maia_elo", "1450"))))
    return {
        "skill_tier": tier,
        "user_rating": user_rating,
        "maia_elo": maia_elo,
    }


def update_app_settings(
    db_path: Path,
    *,
    skill_tier: SkillTier | None = None,
    user_rating: int | None = None,
    maia_elo: int | None = None,
) -> dict[str, str | int]:
    current = get_app_settings(db_path)
    next_tier = str(current["skill_tier"])
    next_rating = int(current["user_rating"])
    next_maia = int(current["maia_elo"])

    if skill_tier is not None and skill_tier in TIER_PRESETS:
        next_tier = skill_tier
        if user_rating is None:
            next_rating = TIER_PRESETS[skill_tier]["user_rating"]
        if maia_elo is None:
            next_maia = TIER_PRESETS[skill_tier]["maia_elo"]

    if user_rating is not None:
        next_rating = max(600, min(2200, int(user_rating)))
        if skill_tier is None:
            next_tier = infer_skill_tier(next_rating)
        if maia_elo is None:
            next_maia = map_chesscom_rating_to_maia_elo(next_rating)

    if maia_elo is not None:
        next_maia = max(1100, min(1900, int(maia_elo)))

    with get_connection(db_path) as conn:
        for key, value in (
            ("skill_tier", next_tier),
            ("user_rating", str(next_rating)),
            ("maia_elo", str(next_maia)),
        ):
            conn.execute(
                "INSERT INTO app_settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    return {
        "skill_tier": next_tier,
        "user_rating": next_rating,
        "maia_elo": next_maia,
    }
