from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from app.api.schemas import (
    CreateRepertoireRequest,
    ImportPgnRequest,
    ReorderNodeRequest,
    SaveLineRequest,
    UpdateNodeRequest,
)
from app.db.repertoire_repo import Repertoire, RepertoireNode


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


@router.get("/{repertoire_id}/tree", response_model=list[RepertoireNode])
def api_get_repertoire_tree(repertoire_id: int, request: Request) -> list[RepertoireNode]:
    repo = request.app.state.repertoire_repo
    if repo.get_repertoire(repertoire_id) is None:
        raise HTTPException(status_code=404, detail="레퍼토리를 찾을 수 없습니다.")
    return repo.get_tree(repertoire_id)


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
def api_export_pgn(repertoire_id: int, request: Request) -> dict[str, str]:
    try:
        pgn = request.app.state.repertoire_repo.export_pgn(repertoire_id)
        return {"pgn": pgn}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{repertoire_id}/import-pgn")
def api_import_pgn(repertoire_id: int, payload: ImportPgnRequest, request: Request) -> dict[str, int]:
    try:
        added = request.app.state.repertoire_repo.import_pgn(repertoire_id, payload.pgn)
        return {"added_nodes": added}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
