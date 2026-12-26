import { useRef, useState } from "react";
import { ArrowUp, Download, Edit3, Trash2, Upload } from "lucide-react";
import { apiClient } from "../api/client";
import type { RepertoireNode } from "../types/chess";

export interface RepertoireTreeProps {
  repertoireId: number | null;
  nodes: RepertoireNode[];
  onSelectPath: (movesUci: string[], node: RepertoireNode) => void;
  onRefresh: () => void;
}

export function RepertoireTree({
  repertoireId,
  nodes,
  onSelectPath,
  onRefresh,
}: RepertoireTreeProps) {
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editBody, setEditBody] = useState("");
  const [pgnText, setPgnText] = useState("");
  const [pgnMode, setPgnMode] = useState<"import" | "export">("import");
  const [pgnError, setPgnError] = useState<string | null>(null);
  const dialogRef = useRef<HTMLDialogElement | null>(null);

  function openDialog() {
    const el = dialogRef.current;
    if (!el) return;
    if (typeof el.showModal === "function") el.showModal();
    else el.setAttribute("open", "");
  }

  function closeDialog() {
    const el = dialogRef.current;
    if (!el) return;
    if (typeof el.close === "function") el.close();
    else el.removeAttribute("open");
  }

  async function handleExportPgn() {
    if (!repertoireId) return;
    setPgnError(null);
    setPgnMode("export");
    try {
      const res = await apiClient.exportPgn(repertoireId);
      setPgnText(res.pgn);
      openDialog();
    } catch (err) {
      setPgnError((err as Error).message);
    }
  }

  function handleOpenImportPgn() {
    setPgnError(null);
    setPgnMode("import");
    setPgnText("");
    openDialog();
  }

  async function handleImportSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!repertoireId || !pgnText.trim()) return;
    setPgnError(null);
    try {
      await apiClient.importPgn(repertoireId, pgnText);
      closeDialog();
      onRefresh();
    } catch (err) {
      setPgnError((err as Error).message);
    }
  }

  const [treeError, setTreeError] = useState<string | null>(null);

  async function handleSaveEdit(nodeId: number) {
    setTreeError(null);
    try {
      await apiClient.updateNode(nodeId, { comment_title: editTitle, comment_body: editBody });
      setEditingId(null);
      onRefresh();
    } catch (err) {
      setTreeError((err as Error).message);
    }
  }

  async function handlePromote(nodeId: number) {
    setTreeError(null);
    try {
      await apiClient.reorderNode(nodeId, 0);
      onRefresh();
    } catch (err) {
      setTreeError((err as Error).message);
    }
  }

  async function handleDelete(node: RepertoireNode) {
    const childWarn =
      node.children.length > 0 ? " (하위 분기 라인과 복습 기록도 함께 삭제됩니다)" : "";
    if (typeof window !== "undefined" && !window.confirm(`${node.move_san} 라인을 삭제할까요?${childWarn}`)) {
      return;
    }
    setTreeError(null);
    try {
      await apiClient.deleteNode(node.id);
      onRefresh();
    } catch (err) {
      setTreeError((err as Error).message);
    }
  }

  function renderNodes(items: RepertoireNode[], prefixUci: string[]) {
    return items.map((node) => {
      const pathUci = [...prefixUci, node.move_uci];
      const moveNum = Math.ceil(node.ply / 2);
      const label = node.ply % 2 === 1 ? `${moveNum}.${node.move_san}` : `${moveNum}...${node.move_san}`;
      const isEditing = editingId === node.id;

      return (
        <div key={node.id} className="tree-node">
          <div className="tree-node-row">
            <button
              type="button"
              style={{ padding: "2px 7px", fontWeight: 700 }}
              onClick={() => onSelectPath(pathUci, node)}
            >
              {label}
            </button>

            {items.length > 1 && (
              <span className={`tag ${node.priority === 0 ? "main" : "alt"}`}>
                {node.priority === 0 ? "주 라인" : `대안 ${node.priority}`}
              </span>
            )}

            {node.transposition_node_ids.length > 0 && (
              <span className="tag trans" title="이 레퍼토리의 다른 라인에서도 도달하는 같은 포지션입니다">
                같은 포지션 ({node.transposition_node_ids.length})
              </span>
            )}

            {node.comment_title && <span style={{ fontWeight: 600 }}>{node.comment_title}</span>}
            {node.comment_body && <span className="muted">{node.comment_body.slice(0, 60)}</span>}

            <div className="btn-row" style={{ marginLeft: "auto" }}>
              {node.priority > 0 && (
                <button
                  type="button"
                  style={{ padding: "2px 5px" }}
                  title="주 라인으로 올리기"
                  onClick={() => handlePromote(node.id)}
                >
                  <ArrowUp size={13} />
                </button>
              )}
              <button
                type="button"
                style={{ padding: "2px 5px" }}
                title="노트 편집"
                onClick={() => {
                  setEditingId(node.id);
                  setEditTitle(node.comment_title);
                  setEditBody(node.comment_body);
                }}
              >
                <Edit3 size={13} />
              </button>
              <button
                type="button"
                className="danger"
                style={{ padding: "2px 5px" }}
                title="라인 삭제"
                onClick={() => void handleDelete(node)}
              >
                <Trash2 size={13} />
              </button>
            </div>
          </div>

          {isEditing && (
            <div style={{ padding: "8px", background: "var(--bg)", borderRadius: 6, margin: "4px 0" }}>
              <input
                type="text"
                value={editTitle}
                onChange={(e) => setEditTitle(e.target.value)}
                placeholder="핵심 아이디어 제목"
                style={{ width: "100%", marginBottom: 6, padding: "4px 8px", background: "var(--panel)", border: "1px solid var(--border)", borderRadius: 5 }}
              />
              <textarea
                className="textarea-full"
                style={{ minHeight: 64 }}
                value={editBody}
                onChange={(e) => setEditBody(e.target.value)}
                placeholder="상세 설명 노트"
              />
              <div className="btn-row" style={{ marginTop: 6 }}>
                <button type="button" className="primary" onClick={() => void handleSaveEdit(node.id)}>
                  저장
                </button>
                <button type="button" onClick={() => setEditingId(null)}>
                  취소
                </button>
              </div>
            </div>
          )}

          {node.children.length > 0 && renderNodes(node.children, pathUci)}
        </div>
      );
    });
  }

  return (
    <section className="card">
      <div className="card-header">
        <h2 className="card-title">레퍼토리 트리 & 노트</h2>
        <div className="btn-row">
          <button type="button" disabled={!repertoireId} onClick={handleOpenImportPgn}>
            <Upload size={14} /> PGN 가져오기
          </button>
          <button type="button" disabled={!repertoireId} onClick={() => void handleExportPgn()}>
            <Download size={14} /> PGN 내보내기
          </button>
        </div>
      </div>

      {treeError && <div className="blunder-alert" style={{ marginBottom: 8 }}>{treeError}</div>}

      {!repertoireId ? (
        <div className="muted">상단에서 레퍼토리를 선택하거나 새로 만들어 주세요.</div>
      ) : nodes.length === 0 ? (
        <div className="muted">
          아직 저장된 라인이 없습니다. 보드에서 수를 두고 오른쪽의 &ldquo;현재 라인 + 설명 레퍼토리에 저장&rdquo;을 눌러 보세요.
        </div>
      ) : (
        <div style={{ maxHeight: 300, overflowY: "auto" }}>{renderNodes(nodes, [])}</div>
      )}

      <dialog ref={dialogRef} aria-labelledby="pgn-dialog-title">
        <h1 id="pgn-dialog-title" style={{ margin: 0, fontSize: "1.05rem" }}>
          {pgnMode === "import" ? "레퍼토리에 PGN 가져오기" : "레퍼토리 PGN 내보내기"}
        </h1>
        {pgnMode === "import" ? (
          <form onSubmit={handleImportSubmit} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <textarea
              className="textarea-full"
              value={pgnText}
              onChange={(e) => setPgnText(e.target.value)}
              placeholder="1수부터 시작하는 표준 PGN을 붙여넣으세요..."
            />
            {pgnError && <div className="blunder-alert">{pgnError}</div>}
            <div className="btn-row" style={{ justifyContent: "flex-end" }}>
              <button type="button" onClick={closeDialog}>
                닫기
              </button>
              <button type="submit" className="primary">
                가져오기
              </button>
            </div>
          </form>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <textarea className="textarea-full" readOnly value={pgnText} />
            <div className="btn-row" style={{ justifyContent: "flex-end" }}>
              <button type="button" onClick={() => navigator.clipboard?.writeText(pgnText)}>
                복사
              </button>
              <button type="button" className="primary" onClick={closeDialog}>
                닫기
              </button>
            </div>
          </div>
        )}
      </dialog>
    </section>
  );
}
