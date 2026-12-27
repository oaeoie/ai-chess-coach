from __future__ import annotations

from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
import sqlite3
from typing import Any, Literal

import chess
import chess.pgn
from pydantic import BaseModel

from app.chess_core.board_facts import normalize_fen
from app.db.database import get_connection


_ENGINE_TAG_RE = re.compile(r"\[%[a-zA-Z]+[^\]]*\]")
_STANDARD_NORM_FEN = normalize_fen(chess.STARTING_FEN)


class Repertoire(BaseModel):
    id: int
    name: str
    side: Literal["white", "black"]
    created_at: str
    updated_at: str
    node_count: int = 0
    chapter_count: int = 0


class RepertoireChapter(BaseModel):
    id: int
    repertoire_id: int
    title: str
    subtitle: str = ""
    theme: str = ""
    sort_order: int = 0
    node_count: int = 0
    due_count: int = 0
    created_at: str
    updated_at: str


class RepertoireNode(BaseModel):
    id: int
    repertoire_id: int
    chapter_id: int
    parent_id: int | None
    ply: int
    move_san: str
    move_uci: str
    fen: str
    normalized_fen: str
    priority: int
    comment_title: str = ""
    comment_body: str = ""
    arrows: list[dict[str, Any]] = []
    highlights: list[str] = []
    sm2_ease: float = 2.5
    sm2_interval_days: float = 0.0
    sm2_reps: int = 0
    sm2_lapses: int = 0
    next_due_at: str | None = None
    transposition_node_ids: list[int] = []
    children: list[RepertoireNode] = []


def _clean_pgn_comment(raw: str) -> str:
    cleaned = _ENGINE_TAG_RE.sub("", raw or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _row_to_node(row: Any) -> RepertoireNode:
    return RepertoireNode(
        id=int(row["id"]),
        repertoire_id=int(row["repertoire_id"]),
        chapter_id=int(row["chapter_id"]),
        parent_id=int(row["parent_id"]) if row["parent_id"] is not None else None,
        ply=int(row["ply"]),
        move_san=str(row["move_san"]),
        move_uci=str(row["move_uci"]),
        fen=str(row["fen"]),
        normalized_fen=str(row["normalized_fen"]),
        priority=int(row["priority"]),
        comment_title=str(row["comment_title"] or ""),
        comment_body=str(row["comment_body"] or ""),
        arrows=json.loads(row["arrows_json"] or "[]"),
        highlights=json.loads(row["highlights_json"] or "[]"),
        sm2_ease=float(row["sm2_ease"]),
        sm2_interval_days=float(row["sm2_interval_days"]),
        sm2_reps=int(row["sm2_reps"]),
        sm2_lapses=int(row["sm2_lapses"]),
        next_due_at=row["next_due_at"],
    )


def _row_to_chapter(row: Any) -> RepertoireChapter:
    return RepertoireChapter(
        id=int(row["id"]),
        repertoire_id=int(row["repertoire_id"]),
        title=str(row["title"]),
        subtitle=str(row["subtitle"] or ""),
        theme=str(row["theme"] or ""),
        sort_order=int(row["sort_order"]),
        node_count=int(row["node_count"]) if "node_count" in row.keys() else 0,
        due_count=int(row["due_count"]) if "due_count" in row.keys() else 0,
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


class RepertoireRepository:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def _resolve_chapter_id(
        self,
        conn: sqlite3.Connection,
        repertoire_id: int,
        chapter_id: int | None,
        *,
        create_if_missing: bool,
    ) -> int | None:
        if chapter_id is not None:
            ch = conn.execute(
                "SELECT id FROM repertoire_chapters WHERE id = ? AND repertoire_id = ?",
                (chapter_id, repertoire_id),
            ).fetchone()
            if ch is None:
                raise ValueError(f"챕터(id={chapter_id})를 레퍼토리(id={repertoire_id})에서 찾을 수 없습니다.")
            return int(ch["id"])

        first = conn.execute(
            "SELECT id FROM repertoire_chapters WHERE repertoire_id = ? ORDER BY sort_order ASC, id ASC LIMIT 1",
            (repertoire_id,),
        ).fetchone()
        if first is not None:
            return int(first["id"])

        if not create_if_missing:
            return None

        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            """
            INSERT INTO repertoire_chapters (
                repertoire_id, title, subtitle, theme, sort_order, created_at, updated_at
            ) VALUES (?, '기본 챕터', '', '', 0, ?, ?)
            """,
            (repertoire_id, now, now),
        )
        return int(cur.lastrowid)

    def create_repertoire(self, name: str, side: Literal["white", "black"]) -> Repertoire:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("레퍼토리 이름을 입력해 주세요.")
        if side not in ("white", "black"):
            raise ValueError("side는 'white' 또는 'black'이어야 합니다.")
        now = datetime.now(timezone.utc).isoformat()
        with get_connection(self.db_path) as conn:
            cur = conn.execute(
                "INSERT INTO repertoires (name, side, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (clean_name, side, now, now),
            )
            rep_id = int(cur.lastrowid)
        return Repertoire(
            id=rep_id,
            name=clean_name,
            side=side,
            created_at=now,
            updated_at=now,
            node_count=0,
            chapter_count=0,
        )

    def get_repertoire(self, repertoire_id: int) -> Repertoire | None:
        with get_connection(self.db_path) as conn:
            row = conn.execute(
                """
                SELECT
                    r.*,
                    (SELECT COUNT(*) FROM repertoire_nodes n WHERE n.repertoire_id = r.id) AS node_count,
                    (SELECT COUNT(*) FROM repertoire_chapters c WHERE c.repertoire_id = r.id) AS chapter_count
                FROM repertoires r
                WHERE r.id = ?
                """,
                (repertoire_id,),
            ).fetchone()
        if row is None:
            return None
        return Repertoire(
            id=int(row["id"]),
            name=str(row["name"]),
            side=row["side"],
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
            node_count=int(row["node_count"]),
            chapter_count=int(row["chapter_count"]),
        )

    def list_repertoires(self) -> list[Repertoire]:
        with get_connection(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT
                    r.*,
                    (SELECT COUNT(*) FROM repertoire_nodes n WHERE n.repertoire_id = r.id) AS node_count,
                    (SELECT COUNT(*) FROM repertoire_chapters c WHERE c.repertoire_id = r.id) AS chapter_count
                FROM repertoires r
                ORDER BY r.id ASC
                """
            ).fetchall()
        return [
            Repertoire(
                id=int(row["id"]),
                name=str(row["name"]),
                side=row["side"],
                created_at=str(row["created_at"]),
                updated_at=str(row["updated_at"]),
                node_count=int(row["node_count"]),
                chapter_count=int(row["chapter_count"]),
            )
            for row in rows
        ]

    def delete_repertoire(self, repertoire_id: int) -> bool:
        with get_connection(self.db_path) as conn:
            cur = conn.execute("DELETE FROM repertoires WHERE id = ?", (repertoire_id,))
            return cur.rowcount > 0

    def list_chapters(self, repertoire_id: int, now: datetime | None = None) -> list[RepertoireChapter]:
        now_iso = (now or datetime.now(timezone.utc)).isoformat()
        with get_connection(self.db_path) as conn:
            rep = conn.execute("SELECT side FROM repertoires WHERE id = ?", (repertoire_id,)).fetchone()
            if rep is None:
                return []
            target_mod = 1 if rep["side"] == "white" else 0
            rows = conn.execute(
                """
                SELECT
                    c.*,
                    (SELECT COUNT(*) FROM repertoire_nodes n WHERE n.chapter_id = c.id) AS node_count,
                    (
                        SELECT COUNT(*)
                        FROM repertoire_nodes n
                        WHERE n.chapter_id = c.id
                          AND (n.ply % 2) = ?
                          AND (n.next_due_at IS NULL OR n.next_due_at <= ?)
                    ) AS due_count
                FROM repertoire_chapters c
                WHERE c.repertoire_id = ?
                ORDER BY c.sort_order ASC, c.id ASC
                """,
                (target_mod, now_iso, repertoire_id),
            ).fetchall()
        return [_row_to_chapter(row) for row in rows]

    def get_chapter(self, chapter_id: int, now: datetime | None = None) -> RepertoireChapter | None:
        now_iso = (now or datetime.now(timezone.utc)).isoformat()
        with get_connection(self.db_path) as conn:
            row = conn.execute(
                """
                SELECT
                    c.*,
                    r.side AS rep_side,
                    (SELECT COUNT(*) FROM repertoire_nodes n WHERE n.chapter_id = c.id) AS node_count,
                    (
                        SELECT COUNT(*)
                        FROM repertoire_nodes n
                        WHERE n.chapter_id = c.id
                          AND (n.ply % 2) = (CASE WHEN r.side = 'white' THEN 1 ELSE 0 END)
                          AND (n.next_due_at IS NULL OR n.next_due_at <= ?)
                    ) AS due_count
                FROM repertoire_chapters c
                JOIN repertoires r ON r.id = c.repertoire_id
                WHERE c.id = ?
                """,
                (now_iso, chapter_id),
            ).fetchone()
        if row is None:
            return None
        return _row_to_chapter(row)

    def create_chapter(
        self,
        repertoire_id: int,
        title: str,
        subtitle: str = "",
        theme: str = "",
    ) -> RepertoireChapter:
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("챕터 제목을 입력해 주세요.")
        now = datetime.now(timezone.utc).isoformat()
        with get_connection(self.db_path) as conn:
            rep = conn.execute("SELECT id FROM repertoires WHERE id = ?", (repertoire_id,)).fetchone()
            if rep is None:
                raise ValueError(f"레퍼토리(id={repertoire_id})를 찾을 수 없습니다.")
            next_order = conn.execute(
                "SELECT COALESCE(MAX(sort_order) + 1, 0) AS ord FROM repertoire_chapters WHERE repertoire_id = ?",
                (repertoire_id,),
            ).fetchone()["ord"]
            cur = conn.execute(
                """
                INSERT INTO repertoire_chapters (
                    repertoire_id, title, subtitle, theme, sort_order, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (repertoire_id, clean_title, subtitle.strip(), theme.strip(), int(next_order), now, now),
            )
            ch_id = int(cur.lastrowid)
            conn.execute("UPDATE repertoires SET updated_at = ? WHERE id = ?", (now, repertoire_id))
        return RepertoireChapter(
            id=ch_id,
            repertoire_id=repertoire_id,
            title=clean_title,
            subtitle=subtitle.strip(),
            theme=theme.strip(),
            sort_order=int(next_order),
            node_count=0,
            due_count=0,
            created_at=now,
            updated_at=now,
        )

    def update_chapter(
        self,
        chapter_id: int,
        title: str | None = None,
        subtitle: str | None = None,
        theme: str | None = None,
    ) -> RepertoireChapter:
        now = datetime.now(timezone.utc).isoformat()
        with get_connection(self.db_path) as conn:
            row = conn.execute("SELECT * FROM repertoire_chapters WHERE id = ?", (chapter_id,)).fetchone()
            if row is None:
                raise ValueError(f"챕터(id={chapter_id})를 찾을 수 없습니다.")
            next_title = row["title"]
            if title is not None:
                clean = title.strip()
                if not clean:
                    raise ValueError("챕터 제목은 비워 둘 수 없습니다.")
                next_title = clean
            next_subtitle = subtitle.strip() if subtitle is not None else row["subtitle"]
            next_theme = theme.strip() if theme is not None else row["theme"]
            conn.execute(
                """
                UPDATE repertoire_chapters
                SET title = ?, subtitle = ?, theme = ?, updated_at = ?
                WHERE id = ?
                """,
                (next_title, next_subtitle, next_theme, now, chapter_id),
            )
            conn.execute("UPDATE repertoires SET updated_at = ? WHERE id = ?", (now, int(row["repertoire_id"])))
        updated = self.get_chapter(chapter_id)
        assert updated is not None
        return updated

    def reorder_chapter(self, chapter_id: int, new_order: int) -> list[RepertoireChapter]:
        with get_connection(self.db_path) as conn:
            target = conn.execute("SELECT * FROM repertoire_chapters WHERE id = ?", (chapter_id,)).fetchone()
            if target is None:
                raise ValueError(f"챕터(id={chapter_id})를 찾을 수 없습니다.")
            rep_id = int(target["repertoire_id"])
            siblings = conn.execute(
                "SELECT id FROM repertoire_chapters WHERE repertoire_id = ? ORDER BY sort_order ASC, id ASC",
                (rep_id,),
            ).fetchall()
            ids = [int(s["id"]) for s in siblings]
            ids.remove(chapter_id)
            clamped = max(0, min(len(ids), int(new_order)))
            ids.insert(clamped, chapter_id)
            for idx, cid in enumerate(ids):
                conn.execute("UPDATE repertoire_chapters SET sort_order = ? WHERE id = ?", (idx, cid))
        return self.list_chapters(rep_id)

    def delete_chapter(self, chapter_id: int) -> bool:
        now = datetime.now(timezone.utc).isoformat()
        with get_connection(self.db_path) as conn:
            target = conn.execute("SELECT repertoire_id FROM repertoire_chapters WHERE id = ?", (chapter_id,)).fetchone()
            if target is None:
                return False
            rep_id = int(target["repertoire_id"])
            cur = conn.execute("DELETE FROM repertoire_chapters WHERE id = ?", (chapter_id,))
            if cur.rowcount == 0:
                return False
            remaining = conn.execute(
                "SELECT id FROM repertoire_chapters WHERE repertoire_id = ? ORDER BY sort_order ASC, id ASC",
                (rep_id,),
            ).fetchall()
            for idx, row in enumerate(remaining):
                conn.execute("UPDATE repertoire_chapters SET sort_order = ? WHERE id = ?", (idx, int(row["id"])))
            conn.execute("UPDATE repertoires SET updated_at = ? WHERE id = ?", (now, rep_id))
            return True

    def get_tree(self, repertoire_id: int, chapter_id: int | None = None) -> list[RepertoireNode]:
        with get_connection(self.db_path) as conn:
            resolved_ch = self._resolve_chapter_id(conn, repertoire_id, chapter_id, create_if_missing=False)
            if resolved_ch is None:
                return []
            rows = conn.execute(
                """
                SELECT * FROM repertoire_nodes
                WHERE repertoire_id = ? AND chapter_id = ?
                ORDER BY ply ASC, priority ASC, id ASC
                """,
                (repertoire_id, resolved_ch),
            ).fetchall()

        nodes_by_id: dict[int, RepertoireNode] = {}
        by_norm_fen: dict[str, list[int]] = {}
        for row in rows:
            node = _row_to_node(row)
            nodes_by_id[node.id] = node
            by_norm_fen.setdefault(node.normalized_fen, []).append(node.id)

        roots: list[RepertoireNode] = []
        for node in nodes_by_id.values():
            peers = by_norm_fen.get(node.normalized_fen, [])
            node.transposition_node_ids = [pid for pid in peers if pid != node.id]
            if node.parent_id is None:
                roots.append(node)
            else:
                parent = nodes_by_id.get(node.parent_id)
                if parent is not None:
                    parent.children.append(node)

        def _sort_recursive(items: list[RepertoireNode]) -> None:
            items.sort(key=lambda n: (n.priority, n.id))
            for item in items:
                _sort_recursive(item.children)

        _sort_recursive(roots)
        return roots

    def save_line(
        self,
        repertoire_id: int,
        moves_uci: list[str],
        comment_title: str = "",
        comment_body: str = "",
        arrows: list[dict[str, Any]] | None = None,
        highlights: list[str] | None = None,
        start_fen: str | None = None,
        chapter_id: int | None = None,
    ) -> RepertoireNode:
        if start_fen is not None and normalize_fen(start_fen) != _STANDARD_NORM_FEN:
            raise ValueError("레퍼토리는 1수(표준 초기 포지션)부터 시작하는 오프닝 라인만 저장할 수 있습니다.")
        if not moves_uci:
            raise ValueError("저장할 수순이 비어 있습니다.")

        board = chess.Board()
        validated: list[tuple[int, str, str, str, str]] = []
        for idx, raw_uci in enumerate(moves_uci, start=1):
            uci = raw_uci.strip().lower()
            try:
                move = chess.Move.from_uci(uci)
            except ValueError as exc:
                raise ValueError(f"잘못된 수 표기입니다: {raw_uci}") from exc
            if move not in board.legal_moves:
                raise ValueError(f"{idx}번째 수({raw_uci})가 현재 보드에서 합법 수가 아닙니다.")
            san = board.san(move)
            board.push(move)
            fen = board.fen()
            validated.append((idx, san, move.uci(), fen, normalize_fen(fen)))

        now = datetime.now(timezone.utc).isoformat()
        with get_connection(self.db_path) as conn:
            rep = conn.execute("SELECT id FROM repertoires WHERE id = ?", (repertoire_id,)).fetchone()
            if rep is None:
                raise ValueError(f"레퍼토리(id={repertoire_id})를 찾을 수 없습니다.")
            resolved_ch = self._resolve_chapter_id(conn, repertoire_id, chapter_id, create_if_missing=True)
            assert resolved_ch is not None

            parent_id: int | None = None
            last_row: Any = None
            for idx, (ply, san, uci, fen, norm_fen) in enumerate(validated):
                is_leaf = idx == len(validated) - 1
                if parent_id is None:
                    existing = conn.execute(
                        "SELECT * FROM repertoire_nodes WHERE chapter_id = ? AND parent_id IS NULL AND move_uci = ?",
                        (resolved_ch, uci),
                    ).fetchone()
                else:
                    existing = conn.execute(
                        "SELECT * FROM repertoire_nodes WHERE chapter_id = ? AND parent_id = ? AND move_uci = ?",
                        (resolved_ch, parent_id, uci),
                    ).fetchone()

                if existing is not None:
                    node_id = int(existing["id"])
                    if is_leaf and (comment_title or comment_body or arrows is not None or highlights is not None):
                        conn.execute(
                            """
                            UPDATE repertoire_nodes
                            SET comment_title = ?, comment_body = ?, arrows_json = ?, highlights_json = ?
                            WHERE id = ?
                            """,
                            (
                                comment_title if comment_title else existing["comment_title"],
                                comment_body if comment_body else existing["comment_body"],
                                json.dumps(arrows) if arrows is not None else existing["arrows_json"],
                                json.dumps(highlights) if highlights is not None else existing["highlights_json"],
                                node_id,
                            ),
                        )
                        existing = conn.execute(
                            "SELECT * FROM repertoire_nodes WHERE id = ?", (node_id,)
                        ).fetchone()
                    parent_id = node_id
                    last_row = existing
                else:
                    if parent_id is None:
                        next_prio = conn.execute(
                            "SELECT COALESCE(MAX(priority) + 1, 0) AS p FROM repertoire_nodes WHERE chapter_id = ? AND parent_id IS NULL",
                            (resolved_ch,),
                        ).fetchone()["p"]
                    else:
                        next_prio = conn.execute(
                            "SELECT COALESCE(MAX(priority) + 1, 0) AS p FROM repertoire_nodes WHERE chapter_id = ? AND parent_id = ?",
                            (resolved_ch, parent_id),
                        ).fetchone()["p"]

                    cur = conn.execute(
                        """
                        INSERT INTO repertoire_nodes (
                            repertoire_id, chapter_id, parent_id, ply, move_san, move_uci, fen, normalized_fen,
                            priority, comment_title, comment_body, arrows_json, highlights_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            repertoire_id,
                            resolved_ch,
                            parent_id,
                            ply,
                            san,
                            uci,
                            fen,
                            norm_fen,
                            int(next_prio),
                            comment_title if is_leaf else "",
                            comment_body if is_leaf else "",
                            json.dumps(arrows or []) if is_leaf else "[]",
                            json.dumps(highlights or []) if is_leaf else "[]",
                        ),
                    )
                    node_id = int(cur.lastrowid)
                    parent_id = node_id
                    last_row = conn.execute(
                        "SELECT * FROM repertoire_nodes WHERE id = ?", (node_id,)
                    ).fetchone()

            conn.execute("UPDATE repertoire_chapters SET updated_at = ? WHERE id = ?", (now, resolved_ch))
            conn.execute("UPDATE repertoires SET updated_at = ? WHERE id = ?", (now, repertoire_id))

        return _row_to_node(last_row)

    def update_node(
        self,
        node_id: int,
        comment_title: str | None = None,
        comment_body: str | None = None,
        arrows: list[dict[str, Any]] | None = None,
        highlights: list[str] | None = None,
    ) -> RepertoireNode:
        with get_connection(self.db_path) as conn:
            row = conn.execute("SELECT * FROM repertoire_nodes WHERE id = ?", (node_id,)).fetchone()
            if row is None:
                raise ValueError(f"노드(id={node_id})를 찾을 수 없습니다.")
            conn.execute(
                """
                UPDATE repertoire_nodes
                SET comment_title = ?, comment_body = ?, arrows_json = ?, highlights_json = ?
                WHERE id = ?
                """,
                (
                    comment_title if comment_title is not None else row["comment_title"],
                    comment_body if comment_body is not None else row["comment_body"],
                    json.dumps(arrows) if arrows is not None else row["arrows_json"],
                    json.dumps(highlights) if highlights is not None else row["highlights_json"],
                    node_id,
                ),
            )
            updated = conn.execute("SELECT * FROM repertoire_nodes WHERE id = ?", (node_id,)).fetchone()
        return _row_to_node(updated)

    def reorder_node(self, node_id: int, new_priority: int) -> list[RepertoireNode]:
        with get_connection(self.db_path) as conn:
            target = conn.execute("SELECT * FROM repertoire_nodes WHERE id = ?", (node_id,)).fetchone()
            if target is None:
                raise ValueError(f"노드(id={node_id})를 찾을 수 없습니다.")
            ch_id = int(target["chapter_id"])
            parent_id = target["parent_id"]
            if parent_id is None:
                siblings = conn.execute(
                    "SELECT * FROM repertoire_nodes WHERE chapter_id = ? AND parent_id IS NULL ORDER BY priority ASC, id ASC",
                    (ch_id,),
                ).fetchall()
            else:
                siblings = conn.execute(
                    "SELECT * FROM repertoire_nodes WHERE chapter_id = ? AND parent_id = ? ORDER BY priority ASC, id ASC",
                    (ch_id, parent_id),
                ).fetchall()

            ids = [int(s["id"]) for s in siblings]
            ids.remove(node_id)
            clamped = max(0, min(len(ids), int(new_priority)))
            ids.insert(clamped, node_id)
            for idx, sid in enumerate(ids):
                conn.execute("UPDATE repertoire_nodes SET priority = ? WHERE id = ?", (idx, sid))

            refreshed = [
                _row_to_node(conn.execute("SELECT * FROM repertoire_nodes WHERE id = ?", (sid,)).fetchone())
                for sid in ids
            ]
        return refreshed

    def delete_node(self, node_id: int) -> bool:
        with get_connection(self.db_path) as conn:
            target = conn.execute(
                "SELECT chapter_id, parent_id FROM repertoire_nodes WHERE id = ?",
                (node_id,),
            ).fetchone()
            if target is None:
                return False
            ch_id = int(target["chapter_id"])
            parent_id = target["parent_id"]
            cur = conn.execute("DELETE FROM repertoire_nodes WHERE id = ?", (node_id,))
            if cur.rowcount == 0:
                return False
            if parent_id is None:
                remaining = conn.execute(
                    "SELECT id FROM repertoire_nodes WHERE chapter_id = ? AND parent_id IS NULL ORDER BY priority ASC, id ASC",
                    (ch_id,),
                ).fetchall()
            else:
                remaining = conn.execute(
                    "SELECT id FROM repertoire_nodes WHERE chapter_id = ? AND parent_id = ? ORDER BY priority ASC, id ASC",
                    (ch_id, parent_id),
                ).fetchall()
            for idx, row in enumerate(remaining):
                conn.execute("UPDATE repertoire_nodes SET priority = ? WHERE id = ?", (idx, int(row["id"])))
            return True

    def export_pgn(self, repertoire_id: int, chapter_id: int | None = None) -> str:
        rep = self.get_repertoire(repertoire_id)
        if rep is None:
            raise ValueError(f"레퍼토리(id={repertoire_id})를 찾을 수 없습니다.")
        chapter_label = ""
        if chapter_id is not None:
            ch = self.get_chapter(chapter_id)
            if ch is None or ch.repertoire_id != repertoire_id:
                raise ValueError(f"챕터(id={chapter_id})를 레퍼토리(id={repertoire_id})에서 찾을 수 없습니다.")
            chapter_label = f" / {ch.title}"
        tree = self.get_tree(repertoire_id, chapter_id=chapter_id)
        game = chess.pgn.Game()
        game.headers["Event"] = f"AI Chess Coach Repertoire - {rep.name}{chapter_label}"
        game.headers["White"] = "Me" if rep.side == "white" else "Opponent"
        game.headers["Black"] = "Me" if rep.side == "black" else "Opponent"
        game.headers["Result"] = "*"

        def _attach(pgn_parent: chess.pgn.GameNode, nodes: list[RepertoireNode]) -> None:
            for node in nodes:
                mv = chess.Move.from_uci(node.move_uci)
                child_pgn = pgn_parent.add_variation(mv)
                parts = [p for p in (node.comment_title.strip(), node.comment_body.strip()) if p]
                if parts:
                    child_pgn.comment = " - ".join(parts)
                _attach(child_pgn, node.children)

        _attach(game, tree)
        exporter = chess.pgn.StringExporter(headers=True, variations=True, comments=True)
        return game.accept(exporter)

    def import_pgn(self, repertoire_id: int, pgn_text: str, chapter_id: int | None = None) -> int:
        text = pgn_text.strip()
        if not text:
            raise ValueError("PGN 내용이 비어 있습니다.")

        stream = io.StringIO(text)
        games: list[chess.pgn.Game] = []
        while True:
            game = chess.pgn.read_game(stream)
            if game is None:
                break
            header_fen = game.headers.get("FEN")
            if game.headers.get("SetUp") == "1" or (
                header_fen and normalize_fen(header_fen) != _STANDARD_NORM_FEN
            ):
                raise ValueError("표준 초기 포지션(1수)에서 시작하는 PGN만 레퍼토리로 가져올 수 있습니다.")
            games.append(game)

        if not games:
            raise ValueError("가져올 수 있는 유효한 PGN 수순을 찾지 못했습니다.")

        now = datetime.now(timezone.utc).isoformat()
        added_nodes = 0
        total_visited = 0

        with get_connection(self.db_path) as conn:
            rep = conn.execute("SELECT id FROM repertoires WHERE id = ?", (repertoire_id,)).fetchone()
            if rep is None:
                raise ValueError(f"레퍼토리(id={repertoire_id})를 찾을 수 없습니다.")
            resolved_ch = self._resolve_chapter_id(conn, repertoire_id, chapter_id, create_if_missing=True)
            assert resolved_ch is not None

            def _walk(pgn_node: chess.pgn.GameNode, board: chess.Board, parent_id: int | None, ply: int) -> None:
                nonlocal added_nodes, total_visited
                for child in pgn_node.variations:
                    move = child.move
                    if move not in board.legal_moves:
                        continue
                    total_visited += 1
                    san = board.san(move)
                    uci = move.uci()
                    next_board = board.copy()
                    next_board.push(move)
                    fen = next_board.fen()
                    norm_fen = normalize_fen(fen)

                    comment = _clean_pgn_comment(child.comment)
                    title = ""
                    body = ""
                    if comment:
                        if " - " in comment:
                            title, body = comment.split(" - ", 1)
                        elif len(comment) <= 40:
                            title = comment
                        else:
                            body = comment

                    if parent_id is None:
                        existing = conn.execute(
                            "SELECT * FROM repertoire_nodes WHERE chapter_id = ? AND parent_id IS NULL AND move_uci = ?",
                            (resolved_ch, uci),
                        ).fetchone()
                    else:
                        existing = conn.execute(
                            "SELECT * FROM repertoire_nodes WHERE chapter_id = ? AND parent_id = ? AND move_uci = ?",
                            (resolved_ch, parent_id, uci),
                        ).fetchone()

                    if existing is not None:
                        node_id = int(existing["id"])
                        if title or body:
                            conn.execute(
                                "UPDATE repertoire_nodes SET comment_title = ?, comment_body = ? WHERE id = ?",
                                (
                                    title if title else existing["comment_title"],
                                    body if body else existing["comment_body"],
                                    node_id,
                                ),
                            )
                    else:
                        if parent_id is None:
                            next_prio = conn.execute(
                                "SELECT COALESCE(MAX(priority) + 1, 0) AS p FROM repertoire_nodes WHERE chapter_id = ? AND parent_id IS NULL",
                                (resolved_ch,),
                            ).fetchone()["p"]
                        else:
                            next_prio = conn.execute(
                                "SELECT COALESCE(MAX(priority) + 1, 0) AS p FROM repertoire_nodes WHERE chapter_id = ? AND parent_id = ?",
                                (resolved_ch, parent_id),
                            ).fetchone()["p"]
                        cur = conn.execute(
                            """
                            INSERT INTO repertoire_nodes (
                                repertoire_id, chapter_id, parent_id, ply, move_san, move_uci, fen, normalized_fen,
                                priority, comment_title, comment_body
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                repertoire_id,
                                resolved_ch,
                                parent_id,
                                ply,
                                san,
                                uci,
                                fen,
                                norm_fen,
                                int(next_prio),
                                title,
                                body,
                            ),
                        )
                        node_id = int(cur.lastrowid)
                        added_nodes += 1

                    _walk(child, next_board, node_id, ply + 1)

            for game in games:
                _walk(game, chess.Board(), None, 1)

            if total_visited == 0:
                raise ValueError("가져올 수 있는 유효한 PGN 수순을 찾지 못했습니다.")

            conn.execute("UPDATE repertoire_chapters SET updated_at = ? WHERE id = ?", (now, resolved_ch))
            conn.execute("UPDATE repertoires SET updated_at = ? WHERE id = ?", (now, repertoire_id))

        return added_nodes

    def save_chapters_bundle_atomic(
        self,
        *,
        repertoire_id: int | None,
        repertoire_name: str | None,
        side: Literal["white", "black"],
        chapters_payload: list[dict[str, Any]],
    ) -> tuple[Repertoire, list[tuple[RepertoireChapter, int, int]]]:
        """Atomically persist repertoire (if new), all chapters, expanded lines, and node annotations in one transaction."""
        if not chapters_payload:
            raise ValueError("저장할 챕터가 비어 있습니다.")

        # Pre-validate all titles and move legality before opening the write transaction
        prepared_items: list[tuple[str, str, str, list[list[tuple[int, str, str, str, str]]], dict[tuple[str, ...], dict[str, Any]]]] = []
        for item in chapters_payload:
            clean_title = str(item.get("title", "")).strip()
            if not clean_title:
                raise ValueError("챕터 제목을 입력해 주세요.")
            clean_subtitle = str(item.get("subtitle", "")).strip()
            clean_theme = str(item.get("theme", "")).strip()
            lines_uci: list[list[str]] = item.get("lines_uci") or []
            if not lines_uci:
                raise ValueError(f"챕터 '{clean_title}'에 저장할 수순이 없습니다.")

            validated_lines: list[list[tuple[int, str, str, str, str]]] = []
            for moves_uci in lines_uci:
                board = chess.Board()
                v_line: list[tuple[int, str, str, str, str]] = []
                for idx, raw_uci in enumerate(moves_uci, start=1):
                    uci = raw_uci.strip().lower()
                    mv = chess.Move.from_uci(uci)
                    if mv not in board.legal_moves:
                        raise ValueError(f"{idx}번째 수({raw_uci})가 현재 보드에서 합법 수가 아닙니다.")
                    san = board.san(mv)
                    board.push(mv)
                    fen = board.fen()
                    v_line.append((idx, san, mv.uci(), fen, normalize_fen(fen)))
                validated_lines.append(v_line)

            annotations_by_path: dict[tuple[str, ...], dict[str, Any]] = item.get("annotations_by_path") or {}
            prepared_items.append((clean_title, clean_subtitle, clean_theme, validated_lines, annotations_by_path))

        now = datetime.now(timezone.utc).isoformat()
        created_chapter_meta: list[tuple[int, int, int]] = []
        target_rep_id: int

        with get_connection(self.db_path) as conn:
            if repertoire_id is not None:
                rep_row = conn.execute("SELECT id FROM repertoires WHERE id = ?", (repertoire_id,)).fetchone()
                if rep_row is None:
                    raise ValueError(f"레퍼토리(id={repertoire_id})를 찾을 수 없습니다.")
                target_rep_id = int(rep_row["id"])
            else:
                clean_rep_name = (repertoire_name or "").strip()
                if not clean_rep_name:
                    raise ValueError("레퍼토리 이름을 입력해 주세요.")
                cur = conn.execute(
                    "INSERT INTO repertoires (name, side, created_at, updated_at) VALUES (?, ?, ?, ?)",
                    (clean_rep_name, side, now, now),
                )
                target_rep_id = int(cur.lastrowid)

            next_order = int(
                conn.execute(
                    "SELECT COALESCE(MAX(sort_order) + 1, 0) AS ord FROM repertoire_chapters WHERE repertoire_id = ?",
                    (target_rep_id,),
                ).fetchone()["ord"]
            )

            for title, subtitle, theme, validated_lines, annotations_by_path in prepared_items:
                ch_cur = conn.execute(
                    """
                    INSERT INTO repertoire_chapters (
                        repertoire_id, title, subtitle, theme, sort_order, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (target_rep_id, title, subtitle, theme, next_order, now, now),
                )
                ch_id = int(ch_cur.lastrowid)
                next_order += 1

                path_to_node_id: dict[tuple[str, ...], int] = {}
                for v_line in validated_lines:
                    parent_id: int | None = None
                    prefix: list[str] = []
                    for ply, san, uci, fen, norm_fen in v_line:
                        prefix.append(uci)
                        path_key = tuple(prefix)
                        if path_key in path_to_node_id:
                            parent_id = path_to_node_id[path_key]
                            continue

                        if parent_id is None:
                            existing = conn.execute(
                                "SELECT id FROM repertoire_nodes WHERE chapter_id = ? AND parent_id IS NULL AND move_uci = ?",
                                (ch_id, uci),
                            ).fetchone()
                        else:
                            existing = conn.execute(
                                "SELECT id FROM repertoire_nodes WHERE chapter_id = ? AND parent_id = ? AND move_uci = ?",
                                (ch_id, parent_id, uci),
                            ).fetchone()

                        if existing is not None:
                            node_id = int(existing["id"])
                        else:
                            if parent_id is None:
                                next_prio = conn.execute(
                                    "SELECT COALESCE(MAX(priority) + 1, 0) AS p FROM repertoire_nodes WHERE chapter_id = ? AND parent_id IS NULL",
                                    (ch_id,),
                                ).fetchone()["p"]
                            else:
                                next_prio = conn.execute(
                                    "SELECT COALESCE(MAX(priority) + 1, 0) AS p FROM repertoire_nodes WHERE chapter_id = ? AND parent_id = ?",
                                    (ch_id, parent_id),
                                ).fetchone()["p"]
                            node_cur = conn.execute(
                                """
                                INSERT INTO repertoire_nodes (
                                    repertoire_id, chapter_id, parent_id, ply, move_san, move_uci, fen, normalized_fen,
                                    priority, comment_title, comment_body, arrows_json, highlights_json
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '', '', '[]', '[]')
                                """,
                                (target_rep_id, ch_id, parent_id, ply, san, uci, fen, norm_fen, int(next_prio)),
                            )
                            node_id = int(node_cur.lastrowid)

                        path_to_node_id[path_key] = node_id
                        parent_id = node_id

                annotated_ids: set[int] = set()
                for path_key, ann in annotations_by_path.items():
                    node_id = path_to_node_id.get(path_key)
                    if node_id is None:
                        continue
                    conn.execute(
                        """
                        UPDATE repertoire_nodes
                        SET comment_title = ?, comment_body = ?, arrows_json = ?, highlights_json = ?
                        WHERE id = ?
                        """,
                        (
                            ann["comment_title"],
                            ann["comment_body"],
                            json.dumps(ann["arrows"]),
                            json.dumps(ann["highlights"]),
                            node_id,
                        ),
                    )
                    annotated_ids.add(node_id)

                created_chapter_meta.append((ch_id, len(validated_lines), len(annotated_ids)))

            conn.execute("UPDATE repertoires SET updated_at = ? WHERE id = ?", (now, target_rep_id))

        refreshed_rep = self.get_repertoire(target_rep_id)
        if refreshed_rep is None:
            raise ValueError(f"레퍼토리(id={target_rep_id})를 찾을 수 없습니다.")
        chapter_results: list[tuple[RepertoireChapter, int, int]] = []
        for ch_id, lines_saved, nodes_annotated in created_chapter_meta:
            ch = self.get_chapter(ch_id)
            if ch is not None:
                chapter_results.append((ch, lines_saved, nodes_annotated))
        return refreshed_rep, chapter_results
