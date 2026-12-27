import { useEffect, useRef, useState } from "react";
import { CheckSquare, Loader2, Send, Sparkles, Wand2 } from "lucide-react";
import { apiClient } from "../api/client";
import type {
  BlueprintChapter,
  ChapterBlueprint,
  GenerateChaptersResponse,
  Repertoire,
  Side,
  SkillTier,
} from "../types/chess";
import { MarkdownText } from "./MarkdownText";

interface ArchitectMessage {
  role: "user" | "assistant";
  content: string;
}

interface EditableBlueprintChapter extends BlueprintChapter {
  selected: boolean;
}

export interface ArchitectPanelProps {
  activeRepertoire: Repertoire | null;
  existingChapterCount?: number;
  focusSignal?: number;
  userRating: number;
  skillTier: SkillTier;
  maiaElo: number;
  onChaptersGenerated: (result: GenerateChaptersResponse) => void;
}

const DEFAULT_STARTER_PROMPTS = [
  "백으로 이탈리안 레퍼토리 짜고 싶어",
  "흑으로 카로칸 디펜스 설계해줘",
  "1200대 실전용 백 오프닝 추천·비교해줘",
  "런던 시스템 핵심 챕터 구성해줘",
];

function formatSeedPgn(movesSan: string[]): string {
  return movesSan
    .map((san, idx) => (idx % 2 === 0 ? `${idx / 2 + 1}.${san}` : san))
    .join(" ");
}

export function ArchitectPanel({
  activeRepertoire,
  existingChapterCount = 0,
  focusSignal = 0,
  userRating,
  skillTier,
  maiaElo,
  onChaptersGenerated,
}: ArchitectPanelProps) {
  const [side, setSide] = useState<Side>(activeRepertoire?.side ?? "white");
  const [messages, setMessages] = useState<ArchitectMessage[]>([]);
  const [choices, setChoices] = useState<string[]>([]);
  const [input, setInput] = useState("");
  const [chatLoading, setChatLoading] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);

  const [blueprint, setBlueprint] = useState<ChapterBlueprint | null>(null);
  const [studyNameDraft, setStudyNameDraft] = useState("");
  const [targetMode, setTargetMode] = useState<"new" | "append">(activeRepertoire ? "append" : "new");
  const [editableChapters, setEditableChapters] = useState<EditableBlueprintChapter[]>([]);
  const [generating, setGenerating] = useState(false);
  const [genError, setGenError] = useState<string | null>(null);
  const [genSuccess, setGenSuccess] = useState<string | null>(null);
  const [highlighted, setHighlighted] = useState(false);
  const chatEpochRef = useRef(0);
  const sectionRef = useRef<HTMLElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (activeRepertoire) {
      setSide(activeRepertoire.side);
    } else {
      setTargetMode("new");
    }
  }, [activeRepertoire?.id, activeRepertoire?.side]);

  // Respond visibly whenever user clicks "AI로 챕터 추가 설계" from the left sidebar
  useEffect(() => {
    if (!focusSignal) return;
    if (activeRepertoire) {
      setSide(activeRepertoire.side);
      setTargetMode("append");
      setInput((prev) => {
        if (prev.trim()) return prev;
        return existingChapterCount > 0
          ? `'${activeRepertoire.name}' 연구에 빠진 상대 대응 챕터를 추가로 설계해줘`
          : `'${activeRepertoire.name}' 오프닝의 핵심 챕터를 설계해줘`;
      });
    }
    setHighlighted(true);
    const el = sectionRef.current;
    if (el && typeof el.scrollIntoView === "function") {
      el.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
    const focusTimer = window.setTimeout(() => {
      inputRef.current?.focus();
      inputRef.current?.select();
    }, 50);
    const glowTimer = window.setTimeout(() => setHighlighted(false), 1400);
    return () => {
      window.clearTimeout(focusTimer);
      window.clearTimeout(glowTimer);
    };
  }, [focusSignal, activeRepertoire?.id, activeRepertoire?.name, activeRepertoire?.side, existingChapterCount]);

  const starterPrompts = activeRepertoire
    ? existingChapterCount > 0
      ? [
          `'${activeRepertoire.name}'에 빠진 상대 대응 챕터 추가해줘`,
          `'${activeRepertoire.name}' 자주 나오는 함정·전술 챕터 만들어줘`,
          "새 오프닝으로 다른 연구도 추천해줘",
        ]
      : [
          `'${activeRepertoire.name}' 핵심 챕터 구성해줘`,
          ...DEFAULT_STARTER_PROMPTS.slice(0, 3),
        ]
    : DEFAULT_STARTER_PROMPTS;

  const canAppend = Boolean(
    activeRepertoire && blueprint && activeRepertoire.side === blueprint.side,
  );
  const effectiveTargetMode: "new" | "append" = canAppend ? targetMode : "new";

  async function sendPrompt(text: string) {
    const trimmed = text.trim();
    if (!trimmed || chatLoading || generating) return;
    const epoch = ++chatEpochRef.current;
    setInput("");
    setChatError(null);
    setGenError(null);
    setGenSuccess(null);

    const nextHistory: ArchitectMessage[] = [...messages, { role: "user", content: trimmed }];
    setMessages(nextHistory);
    setChatLoading(true);

    try {
      const resp = await apiClient.architectChat({
        message: trimmed,
        side,
        repertoire_id: activeRepertoire?.id ?? null,
        history: messages.slice(-8),
        user_rating: userRating,
        skill_tier: skillTier,
        maia_elo: maiaElo,
      });
      if (chatEpochRef.current !== epoch) return;
      setMessages((prev) => [...prev, { role: "assistant", content: resp.reply_markdown_ko }]);
      setChoices(resp.suggested_choices || []);
      if (resp.blueprint && resp.blueprint.chapters.length > 0) {
        setBlueprint(resp.blueprint);
        setStudyNameDraft(resp.blueprint.repertoire_name);
        setEditableChapters(resp.blueprint.chapters.map((ch) => ({ ...ch, selected: true })));
        if (activeRepertoire && activeRepertoire.side === resp.blueprint.side) {
          setTargetMode("append");
        } else {
          setTargetMode("new");
        }
      }
    } catch (err) {
      if (chatEpochRef.current !== epoch) return;
      setChatError((err as Error).message);
    } finally {
      if (chatEpochRef.current === epoch) {
        setChatLoading(false);
      }
    }
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    void sendPrompt(input);
  }

  const selectedChapters = editableChapters.filter((ch) => ch.selected);

  async function handleGenerateChapters() {
    if (!blueprint || selectedChapters.length === 0 || generating) return;
    setGenerating(true);
    setGenError(null);
    setGenSuccess(null);
    try {
      const useAppend = effectiveTargetMode === "append" && activeRepertoire !== null;
      const result = await apiClient.generateChapters({
        repertoire_id: useAppend ? activeRepertoire.id : null,
        repertoire_name: useAppend ? null : studyNameDraft.trim() || blueprint.repertoire_name,
        side: blueprint.side,
        elo: maiaElo,
        user_rating: userRating,
        skill_tier: skillTier,
        chapters: selectedChapters.map((ch) => ({
          title: ch.title.trim() || "새 챕터",
          subtitle: ch.subtitle,
          theme: ch.theme,
          seed_moves_san: ch.seed_moves_san,
          target_plies: ch.target_plies,
        })),
      });
      setGenSuccess(
        `${result.chapters.length}개 챕터가 생성되어 '${result.repertoire.name}'에 저장되었습니다! 왼쪽 챕터 목록에서 바로 열어보세요.`,
      );
      onChaptersGenerated(result);
    } catch (err) {
      setGenError((err as Error).message);
    } finally {
      setGenerating(false);
    }
  }

  return (
    <section ref={sectionRef} className={`architect-panel ${highlighted ? "architect-highlight" : ""}`}>
      <div className="architect-top">
        <div className="architect-steps-hint">
          <span>① 오프닝·스타일 대화</span>
          <span>→</span>
          <span>② 챕터 설계안 선택</span>
          <span>→</span>
          <span>③ 자동 생성</span>
        </div>
        <div className="btn-row" style={{ marginTop: 6 }}>
          <span className="muted">설계 진영:</span>
          <button
            type="button"
            className={`tier-btn ${side === "white" ? "active" : ""}`}
            onClick={() => setSide("white")}
          >
            ♔ 백
          </button>
          <button
            type="button"
            className={`tier-btn ${side === "black" ? "active" : ""}`}
            onClick={() => setSide("black")}
          >
            ♚ 흑
          </button>
          {messages.length > 0 && (
            <button
              type="button"
              disabled={chatLoading || generating}
              style={{ marginLeft: "auto", fontSize: "0.78rem", padding: "3px 8px" }}
              onClick={() => {
                chatEpochRef.current += 1;
                setMessages([]);
                setChoices([]);
                setBlueprint(null);
                setEditableChapters([]);
                setGenSuccess(null);
                setChatError(null);
                setGenError(null);
              }}
            >
              새 대화
            </button>
          )}
        </div>
      </div>

      <div className="coach-messages architect-messages" aria-live="polite">
        {messages.length === 0 ? (
          <div className="architect-welcome">
            <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 600, marginBottom: 8 }}>
              <Sparkles size={15} color="var(--accent)" />
              아래 예시를 클릭하거나 직접 입력해 보세요
            </div>
            <div className="starter-chips">
              {starterPrompts.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  className="chip-btn"
                  disabled={chatLoading}
                  onClick={() => void sendPrompt(prompt)}
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((m, idx) => (
            <div key={idx} className={`msg ${m.role === "user" ? "user" : "coach"}`}>
              {m.role === "assistant" ? <MarkdownText content={m.content} /> : m.content}
            </div>
          ))
        )}
        {chatLoading && (
          <div className="muted" style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <Loader2 size={14} className="spin" />
            AI 코치가 레퍼토리 선택지와 챕터 구성을 정리하고 있습니다...
          </div>
        )}
      </div>

      {choices.length > 0 && !chatLoading && (
        <div className="choice-chips">
          {choices.map((choice) => (
            <button
              key={choice}
              type="button"
              className="chip-btn"
              disabled={generating}
              onClick={() => void sendPrompt(choice)}
            >
              {choice}
            </button>
          ))}
        </div>
      )}

      {chatError && <div className="blunder-alert">{chatError}</div>}

      {blueprint && editableChapters.length > 0 && (
        <div className="blueprint-card" aria-label="제안된 챕터 설계안">
          <div className="card-header" style={{ marginBottom: 8 }}>
            <h4 className="card-title" style={{ fontSize: "0.9rem" }}>
              <CheckSquare size={15} color="var(--accent)" />
              제안된 챕터 설계안 ({blueprint.side === "white" ? "♔ 백" : "♚ 흑"})
            </h4>
            {canAppend && (
              <div className="btn-row">
                <button
                  type="button"
                  className={`tier-btn ${effectiveTargetMode === "append" ? "active" : ""}`}
                  onClick={() => setTargetMode("append")}
                >
                  현재 연구에 추가
                </button>
                <button
                  type="button"
                  className={`tier-btn ${effectiveTargetMode === "new" ? "active" : ""}`}
                  onClick={() => setTargetMode("new")}
                >
                  새 연구로 만들기
                </button>
              </div>
            )}
          </div>

          {effectiveTargetMode === "new" ? (
            <label style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 8 }}>
              <span className="muted" style={{ whiteSpace: "nowrap" }}>연구 이름</span>
              <input
                type="text"
                maxLength={120}
                value={studyNameDraft}
                onChange={(e) => setStudyNameDraft(e.target.value)}
                style={{
                  flex: 1,
                  background: "var(--bg)",
                  border: "1px solid var(--border)",
                  borderRadius: 6,
                  padding: "4px 8px",
                  fontSize: "0.86rem",
                }}
              />
            </label>
          ) : (
            <div className="muted" style={{ marginBottom: 8 }}>
              대상 연구: <strong>{activeRepertoire?.name}</strong>
            </div>
          )}

          <div className="blueprint-list">
            {editableChapters.map((ch, idx) => (
              <div key={`${ch.theme}-${idx}`} className={`blueprint-row ${ch.selected ? "" : "muted-row"}`}>
                <input
                  type="checkbox"
                  checked={ch.selected}
                  aria-label={`${ch.title} 포함`}
                  onChange={() =>
                    setEditableChapters((prev) =>
                      prev.map((item, i) => (i === idx ? { ...item, selected: !item.selected } : item)),
                    )
                  }
                />
                <div className="blueprint-row-body">
                  <input
                    type="text"
                    maxLength={140}
                    className="blueprint-title-input"
                    value={ch.title}
                    onChange={(e) =>
                      setEditableChapters((prev) =>
                        prev.map((item, i) => (i === idx ? { ...item, title: e.target.value } : item)),
                      )
                    }
                  />
                  <div className="blueprint-meta">
                    <code className="seed-pgn">{formatSeedPgn(ch.seed_moves_san)}</code>
                    {ch.expected_frequency_note && (
                      <span className="tag alt">{ch.expected_frequency_note}</span>
                    )}
                  </div>
                  {ch.subtitle && <div className="muted">{ch.subtitle}</div>}
                </div>
              </div>
            ))}
          </div>

          {genError && <div className="blunder-alert">{genError}</div>}
          {genSuccess && <div className="feedback-box correct">{genSuccess}</div>}

          <button
            type="button"
            className="primary"
            style={{ width: "100%", marginTop: 10 }}
            disabled={generating || selectedChapters.length === 0}
            onClick={() => void handleGenerateChapters()}
          >
            {generating ? (
              <>
                <Loader2 size={14} className="spin" /> 엔진·Maia 검증 및 체스 책 주석 생성 중...
              </>
            ) : (
              <>
                <Wand2 size={14} /> 선택한 {selectedChapters.length}개 챕터 자동 생성
              </>
            )}
          </button>
        </div>
      )}

      <form className="chat-form" onSubmit={handleSubmit} style={{ marginTop: 10 }}>
        <input
          ref={inputRef}
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          disabled={chatLoading || generating}
          placeholder="어떤 오프닝이나 스타일을 원하시나요? (예: 백으로 이탈리안 짜고 싶어)"
        />
        <button type="submit" className="primary" disabled={chatLoading || generating || !input.trim()}>
          <Send size={14} /> 전송
        </button>
      </form>
    </section>
  );
}
