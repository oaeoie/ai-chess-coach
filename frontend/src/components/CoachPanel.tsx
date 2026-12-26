import { useState } from "react";
import { BookOpen, RotateCcw, Send, Star } from "lucide-react";
import type { CoachMode, SkillTier } from "../types/chess";
import { MarkdownText } from "./MarkdownText";

export interface CoachMessage {
  role: "user" | "coach";
  content: string;
}

const TIER_LABEL: Record<SkillTier, string> = {
  beginner: "초보",
  intermediate: "중수",
  advanced: "고수",
};

export interface CoachPanelProps {
  userRating: number;
  skillTier: SkillTier;
  messages: CoachMessage[];
  loading: boolean;
  error: string | null;
  canSaveToRepertoire: boolean;
  saveDisabledReason?: string;
  onQuickAction: (mode: CoachMode) => void;
  onSendQuestion: (question: string) => void;
  onClearMessages?: () => void;
  onOpenSaveDialog: () => void;
}

export function CoachPanel({
  userRating,
  skillTier,
  messages,
  loading,
  error,
  canSaveToRepertoire,
  saveDisabledReason,
  onQuickAction,
  onSendQuestion,
  onClearMessages,
  onOpenSaveDialog,
}: CoachPanelProps) {
  const [input, setInput] = useState("");

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const q = input.trim();
    if (!q || loading) return;
    setInput("");
    onSendQuestion(q);
  }

  return (
    <section className="card">
      <div className="card-header">
        <h2 className="card-title">
          <BookOpen size={17} /> AI 체스 코치 ({TIER_LABEL[skillTier]} · {userRating} 눈높이)
        </h2>
        <div className="btn-row">
          {onClearMessages && messages.length > 0 && (
            <button type="button" onClick={onClearMessages} title="대화 기록 비우기">
              <RotateCcw size={13} /> 대화 초기화
            </button>
          )}
          <button
            type="button"
            className="primary"
            disabled={!canSaveToRepertoire}
            title={saveDisabledReason}
            onClick={onOpenSaveDialog}
          >
            <Star size={14} style={{ verticalAlign: "middle", marginRight: 4 }} />
            현재 라인 + 설명 레퍼토리에 저장
          </button>
        </div>
      </div>

      <div className="btn-row">
        <button type="button" disabled={loading} onClick={() => onQuickAction("plan")}>
          이 포지션 플랜
        </button>
        <button type="button" disabled={loading} onClick={() => onQuickAction("compare")}>
          후보수 비교
        </button>
        <button type="button" disabled={loading} onClick={() => onQuickAction("tactics")}>
          자주 나오는 전술·함정
        </button>
        <button type="button" className="amber" disabled={loading} onClick={() => onQuickAction("summary")}>
          책 스타일 요약 만들기
        </button>
      </div>

      <div className="coach-messages" aria-live="polite">
        {messages.length === 0 ? (
          <div className="muted">
            위 버튼을 누르거나 아래에 자유롭게 질문해 보세요. (예: &ldquo;여기서 왜 Nc3 대신 c3를 두는 게 좋아?&rdquo;)
          </div>
        ) : (
          messages.map((msg, idx) => (
            <div key={idx} className={`msg ${msg.role}`}>
              {msg.role === "coach" ? <MarkdownText content={msg.content} /> : msg.content}
            </div>
          ))
        )}
        {loading && <div className="muted">AI 코치가 보드와 엔진 결과를 바탕으로 해설을 작성 중입니다...</div>}
        {error && (
          <div className="blunder-alert" role="alert">
            {error}
          </div>
        )}
      </div>

      <form className="chat-form" onSubmit={handleSubmit}>
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="이 포지션의 아이디어, 후보수, 함정에 대해 질문하세요..."
          disabled={loading}
        />
        <button type="submit" className="primary" disabled={loading || !input.trim()}>
          <Send size={14} /> 질문
        </button>
      </form>
    </section>
  );
}
