import { Fragment, useEffect, useRef, useState } from "react";
import { ArrowUp, BookMarked, BookmarkPlus, Download, Pencil, Trash2, Upload } from "lucide-react";
import { apiClient } from "../api/client";
import type { RepertoireChapter, RepertoireNode } from "../types/chess";
import { MarkdownText } from "./MarkdownText";

export interface BookNotationPanelProps {
  repertoireId: number | null;
  activeChapter: RepertoireChapter | null;
  nodes: RepertoireNode[];
  currentMovesUci: string[];
  canSaveToRepertoire: boolean;
  saveDisabledReason?: string;
  onSelectPath: (movesUci: string[], node: RepertoireNode) => void;
  onOpenSaveDialog: () => void;
  onRefresh: () => void;
}

function findActiveNode(roots: RepertoireNode[], pathUci: string[]): RepertoireNode | null {
  if (pathUci.length === 0) return null;
  let list = roots;
  let current: RepertoireNode | null = null;
  for (const uci of pathUci) {
    current = list.find((n) => n.move_uci === uci) ?? null;
    if (!current) return null;
    list = current.children;
  }
  return current;
}

function moveLabel(ply: number, san: string, forceBlackNumber: boolean): string {
  const num = Math.ceil(ply / 2);
  if (ply % 2 === 1) return `${num}. ${san}`;
  return forceBlackNumber ? `${num}... ${san}` : san;
}

interface SequenceRendererProps {
  siblings: RepertoireNode[];
  prefixPath: string[];
  activeNodeId: number | null;
  isVariation: boolean;
  onSelectPath: (movesUci: string[], node: RepertoireNode) => void;
}

function SequenceRenderer({
  siblings,
  prefixPath,
  activeNodeId,
  isVariation,
  onSelectPath,
}: SequenceRendererProps) {
  if (siblings.length === 0) return null;

  // Walk mainline chain linearly while emitting variations inline
  const chain: Array<{
    main: RepertoireNode;
    path: string[];
    variations: Array<{ node: RepertoireNode; path: string[] }>;
  }> = [];

  let currentSiblings = siblings;
  let currentPrefix = prefixPath;
  while (currentSiblings.length > 0) {
    const main = currentSiblings[0];
    const mainPath = [...currentPrefix, main.move_uci];
    const vars = currentSiblings.slice(1).map((v) => ({
      node: v,
      path: [...currentPrefix, v.move_uci],
    }));
    chain.push({ main, path: mainPath, variations: vars });
    currentPrefix = mainPath;
    currentSiblings = main.children;
  }

  return (
    <>
      {chain.map((step, idx) => {
        const hasNote = Boolean(step.main.comment_title || step.main.comment_body);
        const isActive = step.main.id === activeNodeId;
        const needBlackNum =
          step.main.ply % 2 === 0 && (idx === 0 || chain[idx - 1].variations.length > 0);
        return (
          <Fragment key={step.main.id}>
            <button
              type="button"
              className={`book-move ${isActive ? "active" : ""} ${hasNote ? "has-note" : ""} ${isVariation ? "var-move" : ""}`}
              onClick={() => onSelectPath(step.path, step.main)}
              title={step.main.comment_title || `${moveLabel(step.main.ply, step.main.move_san, true)} 포지션으로 이동`}
            >
              {moveLabel(step.main.ply, step.main.move_san, needBlackNum)}
              {hasNote && <span className="note-dot" aria-hidden="true" />}
            </button>{" "}
            {step.variations.length > 0 && (
              <span className="book-variations">
                {step.variations.map((v) => (
                  <span key={v.node.id} className="book-variation">
                    (
                    <SequenceRenderer
                      siblings={[v.node]}
                      prefixPath={v.path.slice(0, -1)}
                      activeNodeId={activeNodeId}
                      isVariation={true}
                      onSelectPath={onSelectPath}
                    />
                    ){" "}
                  </span>
                ))}
              </span>
            )}
          </Fragment>
        );
      })}
    </>
  );
}

export function BookNotationPanel({
  repertoireId,
  activeChapter,
  nodes,
  currentMovesUci,
  canSaveToRepertoire,
  saveDisabledReason,
  onSelectPath,
  onOpenSaveDialog,
  onRefresh,
}: BookNotationPanelProps) {
  const activeNode = findActiveNode(nodes, currentMovesUci);
  const [editing, setEditing] = useState(false);
  const [titleDraft, setTitleDraft] = useState("");
  const [bodyDraft, setBodyDraft] = useState("");
  const [pgnDialogMode, setPgnDialogMode] = useState<"import" | "export" | null>(null);
  const [pgnText, setPgnText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const dialogRef = useRef<HTMLDialogElement | null>(null);

  useEffect(() => {
    setEditing(false);
  }, [activeNode?.id]);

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
    setPgnDialogMode(null);
    setError(null);
  }

  async function handleSaveEdit() {
    if (!activeNode) return;
    setError(null);
    try {
      await apiClient.updateNode(activeNode.id, {
        comment_title: titleDraft,
        comment_body: bodyDraft,
      });
      setEditing(false);
      onRefresh();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function handlePromote() {
    if (!activeNode) return;
    setError(null);
    try {
      await apiClient.reorderNode(activeNode.id, 0);
      onRefresh();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function handleDeleteNode() {
    if (!activeNode) return;
    if (
      typeof window !== "undefined" &&
      !window.confirm(`'${activeNode.move_san}' 수와 하위 수순을 삭제할까요?`)
    ) {
      return;
    }
    setError(null);
    try {
      await apiClient.deleteNode(activeNode.id);
      onRefresh();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function handleOpenExport() {
    if (!repertoireId) return;
    setError(null);
    try {
      const res = await apiClient.exportPgn(repertoireId, activeChapter?.id ?? null);
      setPgnText(res.pgn);
      setPgnDialogMode("export");
      openDialog();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function handleSubmitImport(e: React.FormEvent) {
    e.preventDefault();
    if (!repertoireId) return;
    setError(null);
    try {
      await apiClient.importPgn(repertoireId, pgnText, activeChapter?.id ?? null);
      closeDialog();
      onRefresh();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <section className="card book-panel">
      <div className="card-header">
        <div>
          <h3 className="card-title">
            <BookMarked size={15} color="var(--accent)" />
            {activeChapter ? activeChapter.title : "챕터 기보 & 책 노트"}
          </h3>
          {activeChapter?.subtitle && (
            <div className="muted" style={{ marginTop: 2 }}>{activeChapter.subtitle}</div>
          )}
        </div>
        <div className="btn-row">
          <button
            type="button"
            className="primary"
            disabled={!canSaveToRepertoire}
            title={saveDisabledReason}
            onClick={onOpenSaveDialog}
          >
            <BookmarkPlus size={14} /> 레퍼토리에 저장
          </button>
          {repertoireId && (
            <>
              <button
                type="button"
                title="이 챕터로 PGN 가져오기"
                onClick={() => {
                  setPgnText("");
                  setError(null);
                  setPgnDialogMode("import");
                  openDialog();
                }}
              >
                <Upload size={13} /> PGN
              </button>
              <button type="button" title="이 챕터 PGN 내보내기" onClick={() => void handleOpenExport()}>
                <Download size={13} />
              </button>
            </>
          )}
        </div>
      </div>

      {error && <div className="blunder-alert" style={{ marginTop: 0, marginBottom: 8 }}>{error}</div>}

      {/* Inline Chess-Book Notation */}
      <div className="book-notation-box" aria-label="챕터 기보">
        {nodes.length === 0 ? (
          <span className="muted">
            아직 저장된 수순이 없습니다. 보드에서 수를 두고 <strong>레퍼토리에 저장</strong>하거나, 오른쪽 <strong>레퍼토리 설계</strong>에서 AI로 챕터를 자동 생성해 보세요.
          </span>
        ) : (
          <SequenceRenderer
            siblings={nodes}
            prefixPath={[]}
            activeNodeId={activeNode?.id ?? null}
            isVariation={false}
            onSelectPath={onSelectPath}
          />
        )}
      </div>

      {/* Active Move Book Note Card */}
      <div className="book-note-card">
        {activeNode ? (
          editing ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <input
                type="text"
                value={titleDraft}
                onChange={(e) => setTitleDraft(e.target.value)}
                placeholder="핵심 아이디어 제목 (예: c3로 d4 중앙 돌파 준비)"
                style={{
                  background: "var(--bg)",
                  border: "1px solid var(--border)",
                  borderRadius: 6,
                  padding: "6px 8px",
                }}
              />
              <textarea
                className="textarea-full"
                style={{ minHeight: 80 }}
                value={bodyDraft}
                onChange={(e) => setBodyDraft(e.target.value)}
                placeholder="체스 책 해설 노트..."
              />
              <div className="btn-row">
                <button type="button" className="primary" onClick={() => void handleSaveEdit()}>
                  저장
                </button>
                <button type="button" onClick={() => setEditing(false)}>
                  취소
                </button>
              </div>
            </div>
          ) : (
            <>
              <div className="book-note-header">
                <div className="btn-row">
                  <span className="tag main">
                    {moveLabel(activeNode.ply, activeNode.move_san, true)}
                  </span>
                  {activeNode.priority > 0 && <span className="tag alt">대안 수</span>}
                  {activeNode.transposition_node_ids.length > 0 && (
                    <span className="tag trans">트랜스포지션</span>
                  )}
                  <strong>{activeNode.comment_title || "메모 없음"}</strong>
                </div>
                <div className="btn-row">
                  {activeNode.priority > 0 && (
                    <button type="button" className="icon-btn" title="메인 라인으로 올리기" onClick={() => void handlePromote()}>
                      <ArrowUp size={13} />
                    </button>
                  )}
                  <button
                    type="button"
                    className="icon-btn"
                    title="노트 편집"
                    onClick={() => {
                      setTitleDraft(activeNode.comment_title);
                      setBodyDraft(activeNode.comment_body);
                      setEditing(true);
                    }}
                  >
                    <Pencil size={13} />
                  </button>
                  <button type="button" className="icon-btn danger" title="이 수순 삭제" onClick={() => void handleDeleteNode()}>
                    <Trash2 size={13} />
                  </button>
                </div>
              </div>
              {activeNode.comment_body ? (
                <div className="book-note-body">
                  <MarkdownText content={activeNode.comment_body} />
                </div>
              ) : (
                <div className="muted" style={{ marginTop: 4 }}>
                  아직 해설 노트가 없습니다. 오른쪽 <strong>포지션 코치</strong>에서 설명을 물어보거나 편집 버튼으로 직접 메모를 남겨보세요.
                </div>
              )}
            </>
          )
        ) : (
          <div className="muted">
            {currentMovesUci.length === 0
              ? "기보에서 수를 클릭하거나 키보드 ← / → 로 챕터 해설을 책처럼 넘겨볼 수 있습니다."
              : "현재 보드 수순은 이 챕터에 아직 저장되지 않았습니다. '레퍼토리에 저장'으로 현재 라인에 추가할 수 있습니다."}
          </div>
        )}
      </div>

      <dialog ref={dialogRef} aria-labelledby="book-pgn-dialog-title">
        <h1 id="book-pgn-dialog-title" style={{ margin: 0, fontSize: "1.05rem" }}>
          {pgnDialogMode === "export" ? "챕터 PGN 내보내기" : "챕터로 PGN 가져오기"}
        </h1>
        {pgnDialogMode === "export" ? (
          <>
            <textarea className="textarea-full" readOnly value={pgnText} />
            <div className="btn-row" style={{ justifyContent: "flex-end" }}>
              <button
                type="button"
                onClick={() => {
                  void navigator.clipboard?.writeText(pgnText);
                }}
              >
                클립보드 복사
              </button>
              <button type="button" className="primary" onClick={closeDialog}>
                닫기
              </button>
            </div>
          </>
        ) : (
          <form onSubmit={handleSubmitImport} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <textarea
              className="textarea-full"
              value={pgnText}
              onChange={(e) => setPgnText(e.target.value)}
              placeholder="1수부터 시작하는 PGN을 붙여넣으세요..."
            />
            {error && <div className="blunder-alert">{error}</div>}
            <div className="btn-row" style={{ justifyContent: "flex-end" }}>
              <button type="button" onClick={closeDialog}>
                닫기
              </button>
              <button type="submit" className="primary">
                가져오기
              </button>
            </div>
          </form>
        )}
      </dialog>
    </section>
  );
}
