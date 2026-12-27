import sqlite3
from datetime import datetime, timezone

import pytest

from app.db.database import init_db
from app.db.repertoire_repo import RepertoireRepository


V1_SCHEMA_SQL = """
CREATE TABLE repertoires (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    side TEXT NOT NULL CHECK(side IN ('white', 'black')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE repertoire_nodes (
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

CREATE UNIQUE INDEX uq_repertoire_root_move
    ON repertoire_nodes(repertoire_id, move_uci)
    WHERE parent_id IS NULL;

CREATE INDEX idx_repertoire_nodes_norm_fen
    ON repertoire_nodes(repertoire_id, normalized_fen);

CREATE TABLE app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def test_v1_to_v2_migration_preserves_nodes_and_sm2_and_is_idempotent(tmp_db_path):
    now = datetime.now(timezone.utc).isoformat()
    conn = sqlite3.connect(str(tmp_db_path))
    conn.executescript(V1_SCHEMA_SQL)
    conn.execute(
        "INSERT INTO repertoires (id, name, side, created_at, updated_at) VALUES (1, '기존 이탈리안', 'white', ?, ?)",
        (now, now),
    )
    conn.execute(
        """
        INSERT INTO repertoire_nodes (
            id, repertoire_id, parent_id, ply, move_san, move_uci, fen, normalized_fen,
            priority, comment_title, comment_body, sm2_ease, sm2_interval_days, sm2_reps, sm2_lapses, next_due_at
        ) VALUES
        (10, 1, NULL, 1, 'e4', 'e2e4', 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1', 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq -', 0, '킹스 폰', '중앙 점유', 1.9, 6.0, 2, 2, '2026-12-30T00:00:00+00:00'),
        (11, 1, 10, 2, 'e5', 'e7e5', 'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2', 'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq -', 0, '', '', 2.5, 0.0, 0, 0, NULL),
        (12, 1, 11, 3, 'Nf3', 'g1f3', 'rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2', 'rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq -', 0, 'e5 압박', '나이트 전개', 2.2, 3.0, 1, 1, '2026-12-28T00:00:00+00:00')
        """
    )
    conn.commit()
    conn.close()

    # Run migration twice to verify idempotency
    init_db(tmp_db_path)
    init_db(tmp_db_path)

    repo = RepertoireRepository(tmp_db_path)
    chapters = repo.list_chapters(1)
    assert len(chapters) == 1
    assert chapters[0].title == "기본 챕터"
    assert chapters[0].node_count == 3

    tree = repo.get_tree(1, chapter_id=chapters[0].id)
    assert len(tree) == 1
    root = tree[0]
    assert root.id == 10
    assert root.chapter_id == chapters[0].id
    assert root.comment_title == "킹스 폰"
    assert root.sm2_ease == pytest.approx(1.9)
    assert root.sm2_lapses == 2
    assert root.next_due_at == "2026-12-30T00:00:00+00:00"
    assert root.children[0].children[0].id == 12
    assert root.children[0].children[0].sm2_lapses == 1


def test_multiple_chapters_share_identical_opening_prefix_without_conflict(tmp_db_path):
    init_db(tmp_db_path)
    repo = RepertoireRepository(tmp_db_path)
    rep = repo.create_repertoire("이탈리안 연구", "white")
    ch1 = repo.create_chapter(rep.id, "Ch.1 지우코 피아노 (3...Bc5)", subtitle="안정적인 중앙 전개")
    ch2 = repo.create_chapter(rep.id, "Ch.2 투 나이츠 (3...Nf6)", subtitle="날카로운 공격 대응")

    leaf1 = repo.save_line(
        rep.id,
        ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5"],
        comment_title="Bc5 핵심",
        comment_body="c3-d4 준비",
        chapter_id=ch1.id,
    )
    leaf2 = repo.save_line(
        rep.id,
        ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "g8f6"],
        comment_title="Nf6 핵심",
        comment_body="Ng5 또는 d3 선택",
        chapter_id=ch2.id,
    )

    assert leaf1.chapter_id == ch1.id
    assert leaf2.chapter_id == ch2.id
    assert leaf1.id != leaf2.id

    tree1 = repo.get_tree(rep.id, chapter_id=ch1.id)
    tree2 = repo.get_tree(rep.id, chapter_id=ch2.id)
    assert len(tree1) == 1
    assert len(tree2) == 1
    assert tree1[0].id != tree2[0].id

    # Verify Ch.1 tree ends with Bc5 and does NOT leak Ch.2's Nf6
    node = tree1[0]
    sans1 = [node.move_san]
    while node.children:
        node = node.children[0]
        sans1.append(node.move_san)
    assert sans1 == ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"]

    node = tree2[0]
    sans2 = [node.move_san]
    while node.children:
        node = node.children[0]
        sans2.append(node.move_san)
    assert sans2 == ["e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6"]


def test_chapter_crud_update_reorder_and_delete(tmp_db_path):
    init_db(tmp_db_path)
    repo = RepertoireRepository(tmp_db_path)
    rep = repo.create_repertoire("카로칸", "black")
    c1 = repo.create_chapter(rep.id, "어드밴스 대응", theme="advance")
    c2 = repo.create_chapter(rep.id, "클래시컬 대응", theme="classical")
    c3 = repo.create_chapter(rep.id, "익스체인지 대응", theme="exchange")

    assert [c.sort_order for c in repo.list_chapters(rep.id)] == [0, 1, 2]

    updated = repo.update_chapter(c2.id, title="클래시컬 (3.Nc3) 대응", subtitle="Bf5 전개")
    assert updated.title == "클래시컬 (3.Nc3) 대응"
    assert updated.subtitle == "Bf5 전개"

    reordered = repo.reorder_chapter(c3.id, 0)
    assert [c.id for c in reordered] == [c3.id, c1.id, c2.id]
    assert [c.sort_order for c in reordered] == [0, 1, 2]

    repo.save_line(rep.id, ["e2e4", "c7c6", "d2d4", "d7d5"], chapter_id=c1.id)
    assert repo.delete_chapter(c1.id) is True
    remaining = repo.list_chapters(rep.id)
    assert [c.id for c in remaining] == [c3.id, c2.id]
    assert [c.sort_order for c in remaining] == [0, 1]
    assert repo.get_chapter(c1.id) is None
