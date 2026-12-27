import { useState } from "react";
import { BookOpen, Check, Pencil, Plus, Sparkles, Swords, Trash2, X } from "lucide-react";
import { apiClient } from "../api/client";
import type { Repertoire, RepertoireChapter } from "../types/chess";

export interface ChapterSidebarProps {
  activeRepertoire: Repertoire | null;
  chapters: RepertoireChapter[];
  activeChapterId: number | null;
  onSelectChapter: (chapterId: number) => void;
  onChaptersChanged: (preferredChapterId?: number | null) => void;
  onOpenArchitect: () => void;
  onDrillChapter?: (repertoireId: number, chapterId: number) => void;
  onOpenNewStudy?: () => void;
}

export function ChapterSidebar({
  activeRepertoire,
  chapters,
  activeChapterId,
  onSelectChapter,
  onChaptersChanged,
  onOpenArchitect,
  onDrillChapter,
  onOpenNewStudy,
}: ChapterSidebarProps) {
  const [adding, setAdding] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const activeChapter = chapters.find((c) => c.id === activeChapterId) ?? null;

  async function handleCreateChapter(e: React.FormEvent) {
    e.preventDefault();
    if (!activeRepertoire || !newTitle.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const created = await apiClient.createChapter(activeRepertoire.id, {
        title: newTitle.trim(),
      });
      setNewTitle("");
      setAdding(false);
      onChaptersChanged(created.id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveRename(chapterId: number) {
    if (!editTitle.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await apiClient.updateChapter(chapterId, { title: editTitle.trim() });
      setEditingId(null);
      onChaptersChanged(chapterId);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteChapter(ch: RepertoireChapter) {
    if (
      typeof window !== "undefined" &&
      !window.confirm(`'${ch.title}' 챕터를 삭제할까요? 이 챕터의 모든 수순과 복습 기록이 삭제됩니다.`)
    ) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await apiClient.deleteChapter(ch.id);
      const remaining = chapters.filter((c) => c.id !== ch.id);
      onChaptersChanged(ch.id === activeChapterId ? (remaining[0]?.id ?? null) : activeChapterId);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <aside className="card chapter-sidebar" aria-label="연구 챕터 목록">
      <div className="card-header" style={{ marginBottom: 8 }}>
        <h2 className="card-title">
          <BookOpen size={15} color="var(--accent)" />
          챕터 목록
        </h2>
        {activeRepertoire && (
          <span className="tag main">
            {activeRepertoire.side === "white" ? "♔ 백" : "♚ 흑"}
          </span>
        )}
      </div>

      {!activeRepertoire ? (
        <div className="empty-sidebar">
          <p className="muted" style={{ margin: "0 0 10px" }}>
            아직 선택한 연구가 없습니다. 오른쪽 <strong>AI 레퍼토리 설계</strong>에서 대화를 시작하면 연구와 챕터를 자동으로 만들어 드립니다.
          </p>
          <div className="btn-row" style={{ flexDirection: "column", alignItems: "stretch" }}>
            <button type="button" className="primary" onClick={onOpenArchitect}>
              <Sparkles size={14} /> AI로 레퍼토리 설계하기
            </button>
            {onOpenNewStudy && (
              <button type="button" onClick={onOpenNewStudy}>
                <Plus size={14} /> 빈 연구 직접 만들기
              </button>
            )}
          </div>
        </div>
      ) : (
        <>
          <div className="study-meta-line" title={activeRepertoire.name}>
            <strong>{activeRepertoire.name}</strong>
            <span className="muted">{chapters.length}개 챕터</span>
          </div>

          {error && <div className="blunder-alert" style={{ marginTop: 0, marginBottom: 8 }}>{error}</div>}

          <div className="chapter-list" role="list">
            {chapters.length === 0 ? (
              <p className="muted" style={{ margin: "8px 0" }}>
                아직 챕터가 없습니다. AI 설계로 챕터를 자동 생성하거나 빈 챕터를 추가해 보세요.
              </p>
            ) : (
              chapters.map((ch, idx) => {
                const isActive = ch.id === activeChapterId;
                const isEditing = editingId === ch.id;
                return (
                  <div
                    key={ch.id}
                    role="listitem"
                    className={`chapter-item ${isActive ? "active" : ""}`}
                  >
                    {isEditing ? (
                      <form
                        className="chapter-edit-form"
                        onSubmit={(e) => {
                          e.preventDefault();
                          void handleSaveRename(ch.id);
                        }}
                      >
                        <input
                          type="text"
                          value={editTitle}
                          onChange={(e) => setEditTitle(e.target.value)}
                          autoFocus
                          aria-label="챕터 이름 수정"
                        />
                        <button type="submit" className="icon-btn" title="저장" disabled={busy}>
                          <Check size={13} />
                        </button>
                        <button
                          type="button"
                          className="icon-btn"
                          title="취소"
                          onClick={() => setEditingId(null)}
                        >
                          <X size={13} />
                        </button>
                      </form>
                    ) : (
                      <>
                        <button
                          type="button"
                          className="chapter-select-btn"
                          onClick={() => onSelectChapter(ch.id)}
                        >
                          <span className="chapter-num">{idx + 1}</span>
                          <span className="chapter-text">
                            <span className="chapter-title">{ch.title}</span>
                            {ch.subtitle && <span className="chapter-sub">{ch.subtitle}</span>}
                            <span className="chapter-stats">
                              <span>{ch.node_count}수</span>
                              {ch.due_count > 0 && (
                                <span className="due-pill">복습 {ch.due_count}</span>
                              )}
                            </span>
                          </span>
                        </button>
                        <div className="chapter-actions">
                          <button
                            type="button"
                            className="icon-btn"
                            title="챕터 이름 수정"
                            onClick={() => {
                              setEditingId(ch.id);
                              setEditTitle(ch.title);
                            }}
                          >
                            <Pencil size={12} />
                          </button>
                          <button
                            type="button"
                            className="icon-btn danger"
                            title="챕터 삭제"
                            disabled={busy}
                            onClick={() => void handleDeleteChapter(ch)}
                          >
                            <Trash2 size={12} />
                          </button>
                        </div>
                      </>
                    )}
                  </div>
                );
              })
            )}
          </div>

          {adding ? (
            <form className="chapter-add-form" onSubmit={handleCreateChapter}>
              <input
                type="text"
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                placeholder="새 챕터 제목..."
                autoFocus
              />
              <div className="btn-row">
                <button type="submit" className="primary" disabled={busy || !newTitle.trim()}>
                  추가
                </button>
                <button type="button" onClick={() => setAdding(false)}>
                  취소
                </button>
              </div>
            </form>
          ) : (
            <div className="sidebar-footer">
              <button type="button" onClick={() => setAdding(true)}>
                <Plus size={14} /> 빈 챕터 추가
              </button>
              <button type="button" onClick={onOpenArchitect}>
                <Sparkles size={14} /> AI로 챕터 추가 설계
              </button>
              {onDrillChapter && activeChapter && (
                <button
                  type="button"
                  className="primary"
                  disabled={activeChapter.node_count === 0}
                  title={
                    activeChapter.node_count === 0
                      ? "수순이 저장된 챕터만 드릴할 수 있습니다."
                      : `'${activeChapter.title}' 챕터만 집중 드릴합니다.`
                  }
                  onClick={() => onDrillChapter(activeRepertoire.id, activeChapter.id)}
                >
                  <Swords size={14} /> 이 챕터 드릴하기
                </button>
              )}
            </div>
          )}
        </>
      )}
    </aside>
  );
}
