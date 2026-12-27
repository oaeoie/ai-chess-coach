from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from app.api.schemas import (
    CreateChapterRequest,
    CreateRepertoireRequest,
    ImportPgnRequest,
    ReorderChapterRequest,
    ReorderNodeRequest,
    SaveLineRequest,
    UpdateChapterRequest,
    UpdateNodeRequest,
)
from app.db.repertoire_repo import Repertoire, RepertoireChapter, RepertoireNode


router = APIRouter(prefix="/api/repertoires", tags=["repertoires"])


@router.get("", response_model=list[Repertoire])
def api_list_repertoires(request: Request) -> list[Repertoire]:
    return request.app.state.repertoire_repo.list_repertoires()


@router.post("", response_model=Repertoire)
def api_create_repertoire(payload: CreateRepertoireRequest, request: Request) -> Repertoire:
    try:
        return request.app.state.repertoire_repo.create_repertoire(payload.name, payload.side)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/{repertoire_id}")
def api_delete_repertoire(repertoire_id: int, request: Request) -> dict[str, bool]:
    deleted = request.app.state.repertoire_repo.delete_repertoire(repertoire_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="레퍼토리를 찾을 수 없습니다.")
    return {"deleted": True}


@router.get("/{repertoire_id}/chapters", response_model=list[RepertoireChapter])
def api_list_chapters(repertoire_id: int, request: Request) -> list[RepertoireChapter]:
    repo = request.app.state.repertoire_repo
    if repo.get_repertoire(repertoire_id) is None:
        raise HTTPException(status_code=404, detail="레퍼토리를 찾을 수 없습니다.")
    return repo.list_chapters(repertoire_id)


@router.post("/{repertoire_id}/chapters", response_model=RepertoireChapter)
def api_create_chapter(
    repertoire_id: int,
    payload: CreateChapterRequest,
    request: Request,
) -> RepertoireChapter:
    try:
        return request.app.state.repertoire_repo.create_chapter(
            repertoire_id=repertoire_id,
            title=payload.title,
            subtitle=payload.subtitle,
            theme=payload.theme,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/chapters/{chapter_id}", response_model=RepertoireChapter)
def api_update_chapter(
    chapter_id: int,
    payload: UpdateChapterRequest,
    request: Request,
) -> RepertoireChapter:
    repo = request.app.state.repertoire_repo
    if repo.get_chapter(chapter_id) is None:
        raise HTTPException(status_code=404, detail=f"챕터(id={chapter_id})를 찾을 수 없습니다.")
    try:
        return repo.update_chapter(
            chapter_id=chapter_id,
            title=payload.title,
            subtitle=payload.subtitle,
            theme=payload.theme,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/chapters/{chapter_id}/reorder", response_model=list[RepertoireChapter])
def api_reorder_chapter(
    chapter_id: int,
    payload: ReorderChapterRequest,
    request: Request,
) -> list[RepertoireChapter]:
    try:
        return request.app.state.repertoire_repo.reorder_chapter(chapter_id, payload.new_order)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/chapters/{chapter_id}")
def api_delete_chapter(chapter_id: int, request: Request) -> dict[str, bool]:
    deleted = request.app.state.repertoire_repo.delete_chapter(chapter_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="챕터를 찾을 수 없습니다.")
    return {"deleted": True}


@router.get("/{repertoire_id}/tree", response_model=list[RepertoireNode])
def api_get_repertoire_tree(
    repertoire_id: int,
    request: Request,
    chapter_id: int | None = Query(default=None),
) -> list[RepertoireNode]:
    repo = request.app.state.repertoire_repo
    if repo.get_repertoire(repertoire_id) is None:
        raise HTTPException(status_code=404, detail="레퍼토리를 찾을 수 없습니다.")
    try:
        return repo.get_tree(repertoire_id, chapter_id=chapter_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{repertoire_id}/save-line", response_model=RepertoireNode)
def api_save_line(repertoire_id: int, payload: SaveLineRequest, request: Request) -> RepertoireNode:
    try:
        return request.app.state.repertoire_repo.save_line(
            repertoire_id=repertoire_id,
            moves_uci=payload.moves_uci,
            comment_title=payload.comment_title,
            comment_body=payload.comment_body,
            arrows=payload.arrows,
            highlights=payload.highlights,
            start_fen=payload.start_fen,
            chapter_id=payload.chapter_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/nodes/{node_id}", response_model=RepertoireNode)
def api_update_node(node_id: int, payload: UpdateNodeRequest, request: Request) -> RepertoireNode:
    try:
        return request.app.state.repertoire_repo.update_node(
            node_id=node_id,
            comment_title=payload.comment_title,
            comment_body=payload.comment_body,
            arrows=payload.arrows,
            highlights=payload.highlights,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/nodes/{node_id}/reorder", response_model=list[RepertoireNode])
def api_reorder_node(node_id: int, payload: ReorderNodeRequest, request: Request) -> list[RepertoireNode]:
    try:
        return request.app.state.repertoire_repo.reorder_node(node_id, payload.new_priority)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/nodes/{node_id}")
def api_delete_node(node_id: int, request: Request) -> dict[str, bool]:
    deleted = request.app.state.repertoire_repo.delete_node(node_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="노드를 찾을 수 없습니다.")
    return {"deleted": True}


@router.get("/{repertoire_id}/export-pgn")
def api_export_pgn(
    repertoire_id: int,
    request: Request,
    chapter_id: int | None = Query(default=None),
) -> dict[str, str]:
    try:
        pgn = request.app.state.repertoire_repo.export_pgn(repertoire_id, chapter_id=chapter_id)
        return {"pgn": pgn}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{repertoire_id}/import-pgn")
def api_import_pgn(repertoire_id: int, payload: ImportPgnRequest, request: Request) -> dict[str, int]:
    try:
        added = request.app.state.repertoire_repo.import_pgn(
            repertoire_id,
            payload.pgn,
            chapter_id=payload.chapter_id,
        )
        return {"added_nodes": added}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
