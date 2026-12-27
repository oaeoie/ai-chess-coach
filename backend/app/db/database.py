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

CREATE TABLE IF NOT EXISTS repertoire_chapters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    repertoire_id INTEGER NOT NULL REFERENCES repertoires(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    subtitle TEXT NOT NULL DEFAULT '',
    theme TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_repertoire_chapters_rep
    ON repertoire_chapters(repertoire_id, sort_order, id);

CREATE TABLE IF NOT EXISTS repertoire_nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    repertoire_id INTEGER NOT NULL REFERENCES repertoires(id) ON DELETE CASCADE,
    chapter_id INTEGER NOT NULL REFERENCES repertoire_chapters(id) ON DELETE CASCADE,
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
    UNIQUE(chapter_id, parent_id, move_uci)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_chapter_root_move
    ON repertoire_nodes(chapter_id, move_uci)
    WHERE parent_id IS NULL;

CREATE INDEX IF NOT EXISTS idx_repertoire_nodes_chapter_norm_fen
    ON repertoire_nodes(chapter_id, normalized_fen);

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


def _needs_v2_chapter_migration(conn: sqlite3.Connection) -> bool:
    table = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='repertoire_nodes'"
    ).fetchone()
    if table is None:
        return False
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(repertoire_nodes)").fetchall()}
    return "chapter_id" not in cols


def _migrate_v1_to_v2_chapters(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path), timeout=15.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        if not _needs_v2_chapter_migration(conn):
            return
        conn.execute("PRAGMA foreign_keys = OFF;")
        conn.execute("BEGIN IMMEDIATE;")
        try:
            if not _needs_v2_chapter_migration(conn):
                conn.execute("COMMIT;")
                return
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS repertoire_chapters (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    repertoire_id INTEGER NOT NULL REFERENCES repertoires(id) ON DELETE CASCADE,
                    title TEXT NOT NULL,
                    subtitle TEXT NOT NULL DEFAULT '',
                    theme TEXT NOT NULL DEFAULT '',
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_repertoire_chapters_rep
                    ON repertoire_chapters(repertoire_id, sort_order, id)
                """
            )

            reps = conn.execute("SELECT id, created_at, updated_at FROM repertoires ORDER BY id ASC").fetchall()
            rep_to_chapter: dict[int, int] = {}
            for rep in reps:
                existing_ch = conn.execute(
                    "SELECT id FROM repertoire_chapters WHERE repertoire_id = ? ORDER BY sort_order ASC, id ASC LIMIT 1",
                    (rep["id"],),
                ).fetchone()
                if existing_ch is not None:
                    rep_to_chapter[int(rep["id"])] = int(existing_ch["id"])
                else:
                    cur = conn.execute(
                        """
                        INSERT INTO repertoire_chapters (
                            repertoire_id, title, subtitle, theme, sort_order, created_at, updated_at
                        ) VALUES (?, '기본 챕터', '', '', 0, ?, ?)
                        """,
                        (rep["id"], rep["created_at"], rep["updated_at"]),
                    )
                    rep_to_chapter[int(rep["id"])] = int(cur.lastrowid)

            conn.execute(
                """
                CREATE TABLE repertoire_nodes_v2 (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    repertoire_id INTEGER NOT NULL REFERENCES repertoires(id) ON DELETE CASCADE,
                    chapter_id INTEGER NOT NULL REFERENCES repertoire_chapters(id) ON DELETE CASCADE,
                    parent_id INTEGER REFERENCES repertoire_nodes_v2(id) ON DELETE CASCADE,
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
                    UNIQUE(chapter_id, parent_id, move_uci)
                )
                """
            )

            old_nodes = conn.execute("SELECT * FROM repertoire_nodes ORDER BY id ASC").fetchall()
            for row in old_nodes:
                rep_id = int(row["repertoire_id"])
                ch_id = rep_to_chapter.get(rep_id)
                if ch_id is None:
                    continue
                conn.execute(
                    """
                    INSERT INTO repertoire_nodes_v2 (
                        id, repertoire_id, chapter_id, parent_id, ply, move_san, move_uci, fen, normalized_fen,
                        priority, comment_title, comment_body, arrows_json, highlights_json,
                        sm2_ease, sm2_interval_days, sm2_reps, sm2_lapses, next_due_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        row["id"],
                        rep_id,
                        ch_id,
                        row["parent_id"],
                        row["ply"],
                        row["move_san"],
                        row["move_uci"],
                        row["fen"],
                        row["normalized_fen"],
                        row["priority"],
                        row["comment_title"],
                        row["comment_body"],
                        row["arrows_json"],
                        row["highlights_json"],
                        row["sm2_ease"],
                        row["sm2_interval_days"],
                        row["sm2_reps"],
                        row["sm2_lapses"],
                        row["next_due_at"],
                    ),
                )

            conn.execute("DROP INDEX IF EXISTS uq_repertoire_root_move;")
            conn.execute("DROP TABLE repertoire_nodes;")
            conn.execute("ALTER TABLE repertoire_nodes_v2 RENAME TO repertoire_nodes;")
            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS uq_chapter_root_move
                    ON repertoire_nodes(chapter_id, move_uci)
                    WHERE parent_id IS NULL
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_repertoire_nodes_chapter_norm_fen
                    ON repertoire_nodes(chapter_id, normalized_fen)
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_repertoire_nodes_norm_fen
                    ON repertoire_nodes(repertoire_id, normalized_fen)
                """
            )

            fk_errors = conn.execute("PRAGMA foreign_key_check;").fetchall()
            if fk_errors:
                raise RuntimeError(f"v1->v2 migration foreign key check failed: {fk_errors}")
            conn.execute("COMMIT;")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        finally:
            conn.execute("PRAGMA foreign_keys = ON;")
    finally:
        conn.close()


def init_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        _migrate_v1_to_v2_chapters(db_path)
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
