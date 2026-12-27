import { useCallback, useEffect, useRef, useState } from "react";
import { Chess } from "chess.js";
import { ArrowRight, BookOpen, Eye, HelpCircle, Play, Sparkles } from "lucide-react";
import { apiClient } from "../api/client";
import type {
  AttemptResult,
  BoardArrow,
  DrillSessionLine,
  Repertoire,
  RepertoireChapter,
  SkillTier,
} from "../types/chess";
import { ChessBoardPanel } from "./ChessBoardPanel";
import { MarkdownText } from "./MarkdownText";

export interface DrillViewProps {
  repertoires: Repertoire[];
  activeRepertoireId: number | null;
  initialChapterId?: number | null;
  userRating: number;
  skillTier: SkillTier;
  maiaElo: number;
  onJumpToExplore: (movesUci: string[]) => void;
}

function extractPromotionPiece(piece?: string): "q" | "r" | "b" | "n" {
  const ch = piece?.[1]?.toLowerCase();
  if (ch === "r" || ch === "b" || ch === "n") return ch;
  return "q";
}

export function DrillView({
  repertoires,
  activeRepertoireId,
  initialChapterId = null,
  userRating,
  skillTier,
  maiaElo,
  onJumpToExplore,
}: DrillViewProps) {
  const [scopeRepId, setScopeRepId] = useState<number | "all">(activeRepertoireId ?? "all");
  const [chapters, setChapters] = useState<RepertoireChapter[]>([]);
  const [scopeChapterId, setScopeChapterId] = useState<number | "all">(initialChapterId ?? "all");
  const [line, setLine] = useState<DrillSessionLine | null>(null);
  const [stepIdx, setStepIdx] = useState<number>(0);
  const [fen, setFen] = useState<string>(new Chess().fen());
  const [playedMovesUci, setPlayedMovesUci] = useState<string[]>([]);
  const [loading, setLoading] = useState<boolean>(false);

  const [feedback, setFeedback] = useState<AttemptResult | null>(null);
  const [lastAttemptUci, setLastAttemptUci] = useState<string | null>(null);
  const [stepAssisted, setStepAssisted] = useState<boolean>(false);
  const [submittingAttempt, setSubmittingAttempt] = useState<boolean>(false);
  const [revealedAnswer, setRevealedAnswer] = useState<boolean>(false);
  const [aiExplanation, setAiExplanation] = useState<string | null>(null);
  const [aiLoading, setAiLoading] = useState<boolean>(false);
  const [aiError, setAiError] = useState<string | null>(null);

  const [lineCompleted, setLineCompleted] = useState<boolean>(false);
  const [sparringActive, setSparringActive] = useState<boolean>(false);
  const [maiaThinking, setMaiaThinking] = useState<boolean>(false);
  const [sparringStatus, setSparringStatus] = useState<string | null>(null);
  const sessionEpochRef = useRef<number>(0);

  // Sync incoming initialChapterId / activeRepertoireId when jumping from a chapter
  useEffect(() => {
    if (initialChapterId !== null) {
      if (activeRepertoireId !== null) {
        setScopeRepId(activeRepertoireId);
      }
      setScopeChapterId(initialChapterId);
    }
  }, [initialChapterId, activeRepertoireId]);

  // Reset scope if selected repertoire was deleted
  useEffect(() => {
    if (scopeRepId !== "all" && !repertoires.some((r) => r.id === scopeRepId)) {
      setScopeRepId(activeRepertoireId ?? "all");
      setScopeChapterId("all");
    }
  }, [repertoires, scopeRepId, activeRepertoireId]);

  // Load chapters for the active drill repertoire
  useEffect(() => {
    if (scopeRepId === "all") {
      setChapters([]);
      setScopeChapterId("all");
      return;
    }
    let active = true;
    apiClient
      .listChapters(scopeRepId)
      .then((list) => {
        if (!active) return;
        setChapters(list);
        setScopeChapterId((prev) => {
          if (prev !== "all" && !list.some((c) => c.id === prev)) {
            return "all";
          }
          return prev;
        });
      })
      .catch(() => {
        if (active) setChapters([]);
      });
    return () => {
      active = false;
    };
  }, [scopeRepId]);

  const applyStepBoard = useCallback((session: DrillSessionLine, idx: number) => {
    const step = session.steps[idx];
    if (!step) return;
    setFen(step.fen_before);
    setPlayedMovesUci(session.moves_uci.slice(0, step.ply - 1));
    setFeedback(null);
    setLastAttemptUci(null);
    setStepAssisted(false);
    setRevealedAnswer(false);
    setAiExplanation(null);
    setAiError(null);
  }, []);

  const loadNextLine = useCallback(async () => {
    const epoch = ++sessionEpochRef.current;
    setLoading(true);
    setLineCompleted(false);
    setSparringActive(false);
    setMaiaThinking(false);
    setSubmittingAttempt(false);
    setSparringStatus(null);
    setFeedback(null);
    setStepAssisted(false);
    setAiExplanation(null);
    setAiError(null);
    try {
      const repParam = scopeRepId === "all" ? null : scopeRepId;
      const chParam = repParam !== null && scopeChapterId !== "all" ? scopeChapterId : null;
      const next = await apiClient.nextDrill(repParam, chParam);
      if (sessionEpochRef.current !== epoch) return;
      setLine(next);
      setStepIdx(0);
      if (next && next.steps.length > 0) {
        applyStepBoard(next, 0);
      } else {
        setFen(new Chess().fen());
        setPlayedMovesUci([]);
      }
    } finally {
      if (sessionEpochRef.current === epoch) {
        setLoading(false);
      }
    }
  }, [scopeRepId, scopeChapterId, applyStepBoard]);

  useEffect(() => {
    void loadNextLine();
  }, [loadNextLine]);

  const currentStep = line ? line.steps[stepIdx] ?? null : null;

  async function requestMaiaReply(currentFen: string, currentMoves: string[], epoch: number) {
    setMaiaThinking(true);
    setSparringStatus(`Maia-2 (Elo ${maiaElo})가 응수를 생각하는 중...`);
    try {
      const res = await apiClient.maiaPlay({ fen: currentFen, elo: maiaElo });
      if (sessionEpochRef.current !== epoch) return;
      if (!res.available || !res.move_uci) {
        setSparringStatus(res.error || "Maia-2 응수를 가져오지 못했습니다.");
        return;
      }
      const uci = res.move_uci;
      let chess: Chess;
      let mv;
      try {
        chess = new Chess(currentFen);
        mv = chess.move({
          from: uci.slice(0, 2),
          to: uci.slice(2, 4),
          promotion: uci.length > 4 ? uci[4] : undefined,
        });
      } catch {
        return;
      }
      if (!mv) return;
      const nextMoves = [...currentMoves, uci];
      setFen(chess.fen());
      setPlayedMovesUci(nextMoves);
      setSparringStatus(
        `Maia-2가 ${mv.san} (${Math.round((res.probability ?? 0) * 100)}%)를 두었습니다. 배운 전략 플랜을 이어서 실행해 보세요!`,
      );
    } catch (err) {
      if (sessionEpochRef.current !== epoch) return;
      setSparringStatus((err as Error).message);
    } finally {
      if (sessionEpochRef.current === epoch) {
        setMaiaThinking(false);
      }
    }
  }

  function handlePieceDrop(sourceSquare: string, targetSquare: string, piece: string): boolean {
    if (!line || submittingAttempt || maiaThinking) return false;
    const epoch = sessionEpochRef.current;

    let chess: Chess;
    let move;
    try {
      chess = new Chess(fen);
      const turnSide = chess.turn() === "w" ? "white" : "black";
      if (turnSide !== line.side) return false;
      move = chess.move({
        from: sourceSquare,
        to: targetSquare,
        promotion: extractPromotionPiece(piece),
      });
    } catch {
      return false;
    }
    if (!move) return false;
    const uci = `${move.from}${move.to}${move.promotion ?? ""}`;

    if (sparringActive) {
      const nextFen = chess.fen();
      const nextMoves = [...playedMovesUci, uci];
      setFen(nextFen);
      setPlayedMovesUci(nextMoves);
      if (chess.isGameOver()) {
        setSparringStatus("스파링 대국이 종료되었습니다!");
      } else {
        void requestMaiaReply(nextFen, nextMoves, epoch);
      }
      return true;
    }

    if (lineCompleted || !currentStep) return false;

    setSubmittingAttempt(true);
    setLastAttemptUci(uci);
    setAiExplanation(null);
    setAiError(null);

    apiClient
      .submitDrillAttempt(currentStep.node_id, uci, stepAssisted)
      .then((res) => {
        if (sessionEpochRef.current !== epoch) return;
        setFeedback(res);
        if (res.outcome === "wrong") {
          setStepAssisted(true);
          return;
        }
        if (res.outcome === "correct") {
          const nextIdx = stepIdx + 1;
          if (nextIdx < line.steps.length) {
            setStepIdx(nextIdx);
            applyStepBoard(line, nextIdx);
            setFeedback(res);
          } else {
            // Strictly align playedMovesUci with currentStep.fen_after (ply = currentStep.ply)
            setFen(currentStep.fen_after);
            setPlayedMovesUci(line.moves_uci.slice(0, currentStep.ply));
            setLineCompleted(true);
          }
        }
      })
      .catch((err) => {
        if (sessionEpochRef.current !== epoch) return;
        setAiError((err as Error).message);
      })
      .finally(() => {
        if (sessionEpochRef.current === epoch) {
          setSubmittingAttempt(false);
        }
      });

    return true;
  }

  async function handleAskMistakeAi() {
    if (!currentStep || !lastAttemptUci || !feedback?.expected_move_uci) return;
    setAiLoading(true);
    setAiError(null);
    try {
      const resp = await apiClient.askCoach({
        fen: currentStep.fen_before,
        moves_uci: playedMovesUci,
        mode: "drill_mistake",
        elo: maiaElo,
        user_rating: userRating,
        skill_tier: skillTier,
        candidate_move_uci: lastAttemptUci,
        expected_move_uci: feedback.expected_move_uci,
      });
      setAiExplanation(resp.markdown_ko);
    } catch (err) {
      setAiError((err as Error).message);
    } finally {
      setAiLoading(false);
    }
  }

  async function handleStartMaiaSparring() {
    if (!line || maiaThinking) return;
    const epoch = sessionEpochRef.current;
    let chess: Chess;
    try {
      chess = new Chess(fen);
    } catch {
      return;
    }
    setSparringActive(true);
    const turnSide = chess.turn() === "w" ? "white" : "black";
    if (turnSide !== line.side && !chess.isGameOver()) {
      await requestMaiaReply(fen, playedMovesUci, epoch);
    } else {
      setSparringStatus(`Maia-2 (Elo ${maiaElo})와 이어두기 시작! 당신 차례입니다.`);
    }
  }

  const revealArrows: BoardArrow[] =
    revealedAnswer && feedback?.expected_move_uci
      ? [
          {
            from_sq: feedback.expected_move_uci.slice(0, 2),
            to_sq: feedback.expected_move_uci.slice(2, 4),
            color: "green",
          },
        ]
      : [];

  return (
    <div className="workspace">
      <div className="col-left">
        <section className="card">
          <div className="card-header">
            <h2 className="card-title">드릴 연습</h2>
            <div className="btn-row">
              <select
                className="select-input"
                aria-label="드릴 대상 레퍼토리"
                value={scopeRepId}
                onChange={(e) => {
                  const v = e.target.value;
                  setScopeRepId(v === "all" ? "all" : Number(v));
                  setScopeChapterId("all");
                }}
              >
                <option value="all">오늘 복습할 라인 전체</option>
                {repertoires.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.side === "white" ? "♔" : "♚"} {r.name} ({r.node_count}수)
                  </option>
                ))}
              </select>
              {scopeRepId !== "all" && chapters.length > 0 && (
                <select
                  className="select-input"
                  aria-label="드릴 대상 챕터"
                  value={scopeChapterId}
                  onChange={(e) => {
                    const v = e.target.value;
                    setScopeChapterId(v === "all" ? "all" : Number(v));
                  }}
                >
                  <option value="all">이 연구 전체 챕터</option>
                  {chapters.map((c, idx) => (
                    <option key={c.id} value={c.id}>
                      {idx + 1}. {c.title} ({c.due_count} 복습)
                    </option>
                  ))}
                </select>
              )}
              <button type="button" onClick={() => void loadNextLine()} disabled={loading}>
                <Play size={14} /> 다음 라인
              </button>
            </div>
          </div>

          <ChessBoardPanel
            fen={fen}
            orientation={line?.side ?? "white"}
            arrows={revealArrows}
            onPieceDrop={handlePieceDrop}
            extraControls={
              line && (
                <span className="muted">
                  {line.repertoire_name}
                  {line.chapter_title ? ` · ${line.chapter_title}` : ""} · 진행{" "}
                  {Math.min(stepIdx + (lineCompleted ? 1 : 0), line.steps.length)}/{line.steps.length} · 복습 대기{" "}
                  {line.due_count}개
                </span>
              )
            }
          />
        </section>
      </div>

      <div className="col-right">
        <section className="card">
          <h2 className="card-title" style={{ marginBottom: 8 }}>
            <BookOpen size={17} /> 아이디어 중심 드릴 가이드
          </h2>

          {!line ? (
            <div className="muted">
              연습할 레퍼토리 라인이 없습니다. &ldquo;탐구 보드&rdquo;에서 오프닝을 탐구하고 레퍼토리에 저장해 보세요!
            </div>
          ) : (
            <>
              <div className="muted" style={{ marginBottom: 8 }}>
                {sparringActive
                  ? "Maia-2 스파링 모드 — 방금 복습한 오프닝의 전략적 플랜을 중반까지 직접 두어보세요."
                  : lineCompleted
                    ? "저장된 라인을 끝까지 완료했습니다!"
                    : `${line.side === "white" ? "백" : "흑"} 차례입니다. 레퍼토리에 저장한 수를 보드에 두어보세요.`}
              </div>

              {feedback && (
                <div
                  className={`feedback-box ${
                    feedback.outcome === "correct"
                      ? "correct"
                      : feedback.outcome === "alternative_saved"
                        ? "alternative"
                        : "wrong"
                  }`}
                >
                  <div style={{ fontWeight: 700, marginBottom: 4 }}>{feedback.message_ko}</div>

                  {(feedback.hint_title || feedback.hint_body) && (
                    <div style={{ marginTop: 6, fontSize: "0.88rem" }}>
                      <strong>💡 저장된 아이디어 노트:</strong> {feedback.hint_title}
                      {feedback.hint_body && <div className="muted">{feedback.hint_body}</div>}
                    </div>
                  )}

                  {feedback.outcome === "wrong" && (
                    <div className="btn-row" style={{ marginTop: 10 }}>
                      <button
                        type="button"
                        onClick={() => {
                          setRevealedAnswer(true);
                          setStepAssisted(true);
                        }}
                      >
                        <Eye size={14} /> 정답 보기
                      </button>
                      <button
                        type="button"
                        className="amber"
                        disabled={aiLoading}
                        onClick={() => void handleAskMistakeAi()}
                      >
                        <HelpCircle size={14} /> 왜 내 수가 아쉬운지 AI에게 묻기
                      </button>
                    </div>
                  )}

                  {revealedAnswer && feedback.expected_move_san && (
                    <div style={{ marginTop: 8, fontWeight: 700, color: "#9ff0c2" }}>
                      정답 수: {feedback.expected_move_san}
                    </div>
                  )}
                </div>
              )}

              {aiLoading && <div className="muted" style={{ marginTop: 10 }}>AI 코치가 두 수를 비교 분석 중입니다...</div>}
              {aiError && <div className="blunder-alert">{aiError}</div>}
              {aiExplanation && (
                <div className="msg coach" style={{ marginTop: 10 }}>
                  <MarkdownText content={aiExplanation} />
                </div>
              )}

              {sparringStatus && (
                <div className="feedback-box alternative" style={{ marginTop: 10 }}>
                  {sparringStatus}
                </div>
              )}

              {(lineCompleted || sparringActive) && (
                <div className="btn-row" style={{ marginTop: 14 }}>
                  {!sparringActive && (
                    <button
                      type="button"
                      className="amber"
                      disabled={maiaThinking}
                      onClick={() => void handleStartMaiaSparring()}
                    >
                      <Sparkles size={15} /> 여기서 Maia와 이어두기 (Elo {maiaElo})
                    </button>
                  )}
                  <button
                    type="button"
                    className="primary"
                    onClick={() => onJumpToExplore(playedMovesUci)}
                  >
                    <ArrowRight size={15} /> 탐구 보드에서 분석하기
                  </button>
                  <button type="button" onClick={() => void loadNextLine()}>
                    다음 라인 복습
                  </button>
                </div>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
