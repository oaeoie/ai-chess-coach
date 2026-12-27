from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

import chess
from pydantic import BaseModel

from app.db.database import get_connection
from app.db.repertoire_repo import RepertoireNode, RepertoireRepository


class DrillStep(BaseModel):
    node_id: int
    parent_node_id: int | None
    ply: int
    fen_before: str
    fen_after: str
    expected_move_uci: str
    expected_move_san: str
    alternative_moves_uci: list[str] = []
    comment_title: str = ""
    comment_body: str = ""
    opponent_auto_moves: list[dict[str, str]] = []


class DrillSessionLine(BaseModel):
    repertoire_id: int
    repertoire_name: str
    chapter_id: int | None = None
    chapter_title: str = ""
    side: Literal["white", "black"]
    line_node_ids: list[int]
    moves_uci: list[str]
    steps: list[DrillStep]
    due_count: int


class AttemptResult(BaseModel):
    outcome: Literal["correct", "alternative_saved", "wrong"]
    message_ko: str
    expected_move_san: str | None = None
    expected_move_uci: str | None = None
    hint_title: str = ""
    hint_body: str = ""
    sm2_updated: bool = False
    next_due_at: str | None = None


def _is_user_ply(ply: int, side: Literal["white", "black"]) -> bool:
    return (ply % 2 == 1) if side == "white" else (ply % 2 == 0)


def _is_due(node: RepertoireNode, now: datetime) -> bool:
    if node.next_due_at is None:
        return True
    try:
        due_dt = datetime.fromisoformat(node.next_due_at)
        if due_dt.tzinfo is None:
            due_dt = due_dt.replace(tzinfo=timezone.utc)
        return due_dt <= now
    except ValueError:
        return True


def _extract_root_to_leaf_paths(roots: list[RepertoireNode]) -> list[list[RepertoireNode]]:
    paths: list[list[RepertoireNode]] = []

    def _dfs(node: RepertoireNode, current: list[RepertoireNode]) -> None:
        next_path = [*current, node]
        if not node.children:
            paths.append(next_path)
            return
        for child in node.children:
            _dfs(child, next_path)

    for root in roots:
        _dfs(root, [])
    return paths


def _siblings_map(roots: list[RepertoireNode]) -> dict[int | None, list[RepertoireNode]]:
    mapping: dict[int | None, list[RepertoireNode]] = {None: list(roots)}

    def _walk(nodes: list[RepertoireNode]) -> None:
        for n in nodes:
            mapping[n.id] = list(n.children)
            _walk(n.children)

    _walk(roots)
    return mapping


def _compute_sm2(
    ease: float,
    interval_days: float,
    reps: int,
    lapses: int,
    quality: int,
    now: datetime,
) -> tuple[float, float, int, int, str]:
    new_ease = max(1.3, ease + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02)))
    if quality >= 3:
        new_reps = reps + 1
        if new_reps == 1:
            new_interval = 1.0
        elif new_reps == 2:
            new_interval = 6.0
        else:
            new_interval = round(interval_days * new_ease, 2)
        new_lapses = lapses
        next_due = (now + timedelta(days=new_interval)).isoformat()
    else:
        new_reps = 0
        new_lapses = lapses + 1
        new_interval = 0.0
        next_due = now.isoformat()
    return round(new_ease, 3), new_interval, new_reps, new_lapses, next_due


class DrillScheduler:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.repo = RepertoireRepository(db_path)

    def select_next_line(
        self,
        repertoire_id: int | None = None,
        chapter_id: int | None = None,
        now: datetime | None = None,
    ) -> DrillSessionLine | None:
        ref_now = now or datetime.now(timezone.utc)
        target_pairs: list[tuple[Any, Any]] = []

        if chapter_id is not None:
            chapter = self.repo.get_chapter(chapter_id, now=ref_now)
            if chapter is None:
                return None
            if repertoire_id is not None and chapter.repertoire_id != repertoire_id:
                return None
            rep = self.repo.get_repertoire(chapter.repertoire_id)
            if rep is None:
                return None
            target_pairs.append((rep, chapter))
        else:
            repertoires = (
                [r for r in [self.repo.get_repertoire(repertoire_id)] if r is not None]
                if repertoire_id is not None
                else self.repo.list_repertoires()
            )
            if not repertoires:
                return None
            for rep in repertoires:
                for ch in self.repo.list_chapters(rep.id, now=ref_now):
                    target_pairs.append((rep, ch))

        if not target_pairs:
            return None

        best_score: tuple[int, int, float, int] | None = None
        best_session: DrillSessionLine | None = None
        total_due_nodes = 0

        for rep, ch in target_pairs:
            roots = self.repo.get_tree(rep.id, chapter_id=ch.id)
            if not roots:
                continue
            sibs = _siblings_map(roots)
            paths = _extract_root_to_leaf_paths(roots)

            seen_due_ids: set[int] = set()
            for path in paths:
                user_nodes = [n for n in path if _is_user_ply(n.ply, rep.side)]
                if not user_nodes:
                    continue
                due_nodes = [n for n in user_nodes if _is_due(n, ref_now)]
                for dn in due_nodes:
                    seen_due_ids.add(dn.id)

                has_due = 1 if due_nodes else 0
                lapses_sum = sum(n.sm2_lapses for n in user_nodes)
                min_ease = min(n.sm2_ease for n in user_nodes)
                # Higher priority tuple wins
                score = (has_due, len(due_nodes) + lapses_sum, -min_ease, -path[-1].id)

                if best_score is None or score > best_score:
                    steps = self._build_steps(path, rep.side, sibs)
                    best_score = score
                    best_session = DrillSessionLine(
                        repertoire_id=rep.id,
                        repertoire_name=rep.name,
                        chapter_id=ch.id,
                        chapter_title=ch.title,
                        side=rep.side,
                        line_node_ids=[n.id for n in path],
                        moves_uci=[n.move_uci for n in path],
                        steps=steps,
                        due_count=0,
                    )
            total_due_nodes += len(seen_due_ids)

        if best_session is not None:
            best_session.due_count = total_due_nodes
        return best_session

    def _build_steps(
        self,
        path: list[RepertoireNode],
        side: Literal["white", "black"],
        sibs: dict[int | None, list[RepertoireNode]],
    ) -> list[DrillStep]:
        steps: list[DrillStep] = []
        pending_opp: list[dict[str, str]] = []
        prev_fen = chess.STARTING_FEN

        for node in path:
            if _is_user_ply(node.ply, side):
                siblings = sibs.get(node.parent_id, [])
                alt_ucis = [s.move_uci for s in siblings if s.id != node.id]
                steps.append(
                    DrillStep(
                        node_id=node.id,
                        parent_node_id=node.parent_id,
                        ply=node.ply,
                        fen_before=prev_fen,
                        fen_after=node.fen,
                        expected_move_uci=node.move_uci,
                        expected_move_san=node.move_san,
                        alternative_moves_uci=alt_ucis,
                        comment_title=node.comment_title,
                        comment_body=node.comment_body,
                        opponent_auto_moves=list(pending_opp),
                    )
                )
                pending_opp = []
            else:
                pending_opp.append(
                    {
                        "move_uci": node.move_uci,
                        "move_san": node.move_san,
                        "fen": node.fen,
                    }
                )
            prev_fen = node.fen
        return steps

    def grade_attempt(
        self,
        node_id: int,
        attempted_move_uci: str,
        now: datetime | None = None,
        assisted: bool = False,
    ) -> AttemptResult:
        ref_now = now or datetime.now(timezone.utc)
        attempt_norm = attempted_move_uci.strip().lower()

        with get_connection(self.db_path) as conn:
            row = conn.execute("SELECT * FROM repertoire_nodes WHERE id = ?", (node_id,)).fetchone()
            if row is None:
                raise ValueError(f"드릴 노드(id={node_id})를 찾을 수 없습니다.")

            target_uci = str(row["move_uci"]).lower()
            target_san = str(row["move_san"])
            hint_title = str(row["comment_title"] or "")
            hint_body = str(row["comment_body"] or "")

            if attempt_norm == target_uci:
                if assisted:
                    return AttemptResult(
                        outcome="correct",
                        message_ko=f"정답 수({target_san})를 확인했습니다! 이 라인은 곧 다시 복습하게 유지할게요.",
                        expected_move_san=target_san,
                        expected_move_uci=target_uci,
                        hint_title=hint_title,
                        hint_body=hint_body,
                        sm2_updated=False,
                        next_due_at=row["next_due_at"],
                    )
                ease, interval, reps, lapses, next_due = _compute_sm2(
                    float(row["sm2_ease"]),
                    float(row["sm2_interval_days"]),
                    int(row["sm2_reps"]),
                    int(row["sm2_lapses"]),
                    quality=4,
                    now=ref_now,
                )
                conn.execute(
                    """
                    UPDATE repertoire_nodes
                    SET sm2_ease = ?, sm2_interval_days = ?, sm2_reps = ?, sm2_lapses = ?, next_due_at = ?
                    WHERE id = ?
                    """,
                    (ease, interval, reps, lapses, next_due, node_id),
                )
                return AttemptResult(
                    outcome="correct",
                    message_ko=f"정확합니다! ({target_san})",
                    expected_move_san=target_san,
                    expected_move_uci=target_uci,
                    hint_title=hint_title,
                    hint_body=hint_body,
                    sm2_updated=True,
                    next_due_at=next_due,
                )

            # Check whether attempted move matches another saved user move under the same parent in this chapter
            parent_id = row["parent_id"]
            ch_id = int(row["chapter_id"])
            if parent_id is None:
                alt = conn.execute(
                    "SELECT * FROM repertoire_nodes WHERE chapter_id = ? AND parent_id IS NULL AND LOWER(move_uci) = ?",
                    (ch_id, attempt_norm),
                ).fetchone()
            else:
                alt = conn.execute(
                    "SELECT * FROM repertoire_nodes WHERE chapter_id = ? AND parent_id = ? AND LOWER(move_uci) = ?",
                    (ch_id, parent_id, attempt_norm),
                ).fetchone()

            if alt is not None:
                alt_san = str(alt["move_san"])
                return AttemptResult(
                    outcome="alternative_saved",
                    message_ko=f"{alt_san}도 저장해 둔 대안 수입니다! 감점 없이 넘어갈게요 — 이번에는 목표 라인의 수를 찾아볼까요?",
                    expected_move_san=None,
                    expected_move_uci=None,
                    hint_title=hint_title,
                    hint_body=hint_body,
                    sm2_updated=False,
                    next_due_at=row["next_due_at"],
                )

            # Wrong move -> penalize SM-2 and return saved idea hint
            ease, interval, reps, lapses, next_due = _compute_sm2(
                float(row["sm2_ease"]),
                float(row["sm2_interval_days"]),
                int(row["sm2_reps"]),
                int(row["sm2_lapses"]),
                quality=1,
                now=ref_now,
            )
            conn.execute(
                """
                UPDATE repertoire_nodes
                SET sm2_ease = ?, sm2_interval_days = ?, sm2_reps = ?, sm2_lapses = ?, next_due_at = ?
                WHERE id = ?
                """,
                (ease, interval, reps, lapses, next_due, node_id),
            )
            return AttemptResult(
                outcome="wrong",
                message_ko="저장된 레퍼토리 수와 다릅니다. 아래 아이디어를 참고해 다시 두어보거나 AI에게 비교 설명을 물어보세요.",
                expected_move_san=target_san,
                expected_move_uci=target_uci,
                hint_title=hint_title,
                hint_body=hint_body,
                sm2_updated=True,
                next_due_at=next_due,
            )
