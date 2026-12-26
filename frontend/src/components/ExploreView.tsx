import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Chess } from "chess.js";
import { FileText, Search } from "lucide-react";
import { apiClient } from "../api/client";
import type {
  BoardArrow,
  CoachMode,
  OpeningPreset,
  PositionAnalysis,
  Repertoire,
  RepertoireNode,
  Side,
  SkillTier,
} from "../types/chess";
import { ChessBoardPanel } from "./ChessBoardPanel";
import { CoachPanel, type CoachMessage } from "./CoachPanel";
import { EngineReadout } from "./EngineReadout";
import { RepertoireTree } from "./RepertoireTree";

const INITIAL_FEN = new Chess().fen();

export interface ExploreViewProps {
  repertoires: Repertoire[];
  activeRepertoireId: number | null;
  userRating: number;
  skillTier: SkillTier;
  maiaElo: number;
  initialPosition?: { movesUci: string[]; fen?: string } | null;
  onRepertoireChanged: () => void;
}

function replayMoves(startFen: string, movesUci: string[], uptoPly: number): { fen: string; movesSan: string[] } {
  let chess: Chess;
  try {
    chess = new Chess(startFen);
  } catch {
    chess = new Chess();
  }
  const sanList: string[] = [];
  for (let i = 0; i < Math.min(uptoPly, movesUci.length); i++) {
    const uci = movesUci[i];
    const from = uci.slice(0, 2);
    const to = uci.slice(2, 4);
    const promotion = uci.length > 4 ? uci[4] : undefined;
    try {
      const mv = chess.move({ from, to, promotion });
      if (!mv) break;
      sanList.push(mv.san);
    } catch {
      break;
    }
  }
  return { fen: chess.fen(), movesSan: sanList };
}

function extractPromotionPiece(piece?: string): "q" | "r" | "b" | "n" {
  const ch = piece?.[1]?.toLowerCase();
  if (ch === "r" || ch === "b" || ch === "n") return ch;
  return "q";
}

export function ExploreView({
  repertoires,
  activeRepertoireId,
  userRating,
  skillTier,
  maiaElo,
  initialPosition,
  onRepertoireChanged,
}: ExploreViewProps) {
  const [startFen, setStartFen] = useState<string>(INITIAL_FEN);
  const [isStandardStart, setIsStandardStart] = useState<boolean>(true);
  const [movesUci, setMovesUci] = useState<string[]>([]);
  const [plyIndex, setPlyIndex] = useState<number>(0);
  const [orientation, setOrientation] = useState<Side>("white");

  const [analysis, setAnalysis] = useState<PositionAnalysis | null>(null);
  const [analysisLoading, setAnalysisLoading] = useState<boolean>(false);
  const [showSfArrows, setShowSfArrows] = useState<boolean>(true);
  const [showMaiaArrows, setShowMaiaArrows] = useState<boolean>(true);

  const [coachMessages, setCoachMessages] = useState<CoachMessage[]>([]);
  const [coachArrows, setCoachArrows] = useState<BoardArrow[]>([]);
  const [coachHighlights, setCoachHighlights] = useState<string[]>([]);
  const [coachLoading, setCoachLoading] = useState<boolean>(false);
  const [coachError, setCoachError] = useState<string | null>(null);
  const [lastSummary, setLastSummary] = useState<{ fen: string; title: string; body: string } | null>(null);

  const [treeNodes, setTreeNodes] = useState<RepertoireNode[]>([]);
  const [openingQuery, setOpeningQuery] = useState("");
  const [openingHits, setOpeningHits] = useState<OpeningPreset[]>([]);
  const [showOpeningMenu, setShowOpeningMenu] = useState(false);

  const [importText, setImportText] = useState("");
  const [importError, setImportError] = useState<string | null>(null);
  const importDialogRef = useRef<HTMLDialogElement | null>(null);

  const [saveTitle, setSaveTitle] = useState("");
  const [saveBody, setSaveBody] = useState("");
  const [saveError, setSaveError] = useState<string | null>(null);
  const saveDialogRef = useRef<HTMLDialogElement | null>(null);

  const activeRep = useMemo(
    () => repertoires.find((r) => r.id === activeRepertoireId) ?? null,
    [repertoires, activeRepertoireId],
  );

  useEffect(() => {
    if (activeRep) setOrientation(activeRep.side);
  }, [activeRep?.id]);

  useEffect(() => {
    if (!initialPosition) return;
    setCoachArrows([]);
    setCoachHighlights([]);
    setLastSummary(null);
    setCoachMessages([]);
    if (initialPosition.movesUci.length > 0) {
      setStartFen(INITIAL_FEN);
      setIsStandardStart(true);
      setMovesUci(initialPosition.movesUci);
      setPlyIndex(initialPosition.movesUci.length);
    } else if (initialPosition.fen) {
      setStartFen(initialPosition.fen);
      setIsStandardStart(initialPosition.fen === INITIAL_FEN);
      setMovesUci([]);
      setPlyIndex(0);
    }
  }, [initialPosition]);

  const { fen: currentFen, movesSan: currentMovesSan } = useMemo(
    () => replayMoves(startFen, movesUci, plyIndex),
    [startFen, movesUci, plyIndex],
  );

  const currentFenRef = useRef(currentFen);
  currentFenRef.current = currentFen;

  const currentMovesUci = useMemo(() => movesUci.slice(0, plyIndex), [movesUci, plyIndex]);

  const clearPositionAnnotations = useCallback((clearChat = false) => {
    setCoachArrows([]);
    setCoachHighlights([]);
    setLastSummary(null);
    if (clearChat) {
      setCoachMessages([]);
      setCoachError(null);
    }
  }, []);

  const loadTree = useCallback(async () => {
    if (!activeRepertoireId) {
      setTreeNodes([]);
      return;
    }
    try {
      const nodes = await apiClient.getRepertoireTree(activeRepertoireId);
      setTreeNodes(nodes);
    } catch {
      setTreeNodes([]);
    }
  }, [activeRepertoireId]);

  useEffect(() => {
    void loadTree();
  }, [loadTree]);

  // Debounced, AbortController-cancellable live dual-engine analysis
  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      setAnalysisLoading(true);
      apiClient
        .analyzePosition(
          { fen: currentFen, moves_uci: currentMovesUci, elo: maiaElo, skill_tier: skillTier },
          controller.signal,
        )
        .then((res) => {
          if (!controller.signal.aborted) {
            setAnalysis(res);
          }
        })
        .catch(() => {
          // Keep UI quiet on transient abort/offline
        })
        .finally(() => {
          if (!controller.signal.aborted) {
            setAnalysisLoading(false);
          }
        });
    }, 180);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [currentFen, currentMovesUci, maiaElo, skillTier]);

  useEffect(() => {
    if (!showOpeningMenu) return;
    let active = true;
    apiClient
      .searchOpenings(openingQuery)
      .then((hits) => {
        if (active) setOpeningHits(hits);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [openingQuery, showOpeningMenu]);

  function handlePieceDrop(sourceSquare: string, targetSquare: string, piece: string): boolean {
    try {
      const chess = new Chess(currentFen);
      const move = chess.move({
        from: sourceSquare,
        to: targetSquare,
        promotion: extractPromotionPiece(piece),
      });
      if (!move) return false;
      const uci = `${move.from}${move.to}${move.promotion ?? ""}`;
      const nextMoves = [...currentMovesUci, uci];
      setMovesUci(nextMoves);
      setPlyIndex(nextMoves.length);
      clearPositionAnnotations(false);
      return true;
    } catch {
      return false;
    }
  }

  function openModal(ref: React.RefObject<HTMLDialogElement | null>) {
    const el = ref.current;
    if (!el) return;
    if (typeof el.showModal === "function") el.showModal();
    else el.setAttribute("open", "");
  }

  function closeModal(ref: React.RefObject<HTMLDialogElement | null>) {
    const el = ref.current;
    if (!el) return;
    if (typeof el.close === "function") el.close();
    else el.removeAttribute("open");
  }

  async function handleParseImport(e: React.FormEvent) {
    e.preventDefault();
    setImportError(null);
    try {
      const parsed = await apiClient.parseInput(importText);
      setStartFen(parsed.start_fen);
      setIsStandardStart(parsed.is_standard_start);
      setMovesUci(parsed.moves_uci);
      setPlyIndex(parsed.moves_uci.length);
      clearPositionAnnotations(true);
      closeModal(importDialogRef);
    } catch (err) {
      setImportError((err as Error).message);
    }
  }

  async function runCoach(mode: CoachMode, question?: string, candidateMoveUci?: string) {
    const requestFen = currentFen;
    setCoachLoading(true);
    setCoachError(null);
    const userLabel =
      question ||
      (mode === "plan"
        ? "이 포지션의 전략적 플랜을 설명해 주세요."
        : mode === "compare"
          ? "후보수들을 비교해서 설명해 주세요."
          : mode === "tactics"
            ? "자주 나오는 전술과 함정을 알려주세요."
            : "레퍼토리에 저장할 수 있게 책 스타일로 요약해 주세요.");
    const nextHistory = [...coachMessages, { role: "user" as const, content: userLabel }];
    setCoachMessages(nextHistory);

    try {
      const resp = await apiClient.askCoach({
        fen: requestFen,
        moves_uci: currentMovesUci,
        mode,
        elo: maiaElo,
        user_rating: userRating,
        skill_tier: skillTier,
        question,
        candidate_move_uci: candidateMoveUci,
        history: coachMessages.slice(-6),
      });
      setCoachMessages((prev) => [...prev, { role: "coach", content: resp.markdown_ko }]);
      if (currentFenRef.current === requestFen) {
        setCoachArrows(resp.arrows);
        setCoachHighlights(resp.highlights);
        if (resp.summary_title || resp.summary_body) {
          setLastSummary({
            fen: requestFen,
            title: resp.summary_title ?? "",
            body: resp.summary_body ?? resp.markdown_ko.slice(0, 220),
          });
        }
      }
    } catch (err) {
      setCoachError((err as Error).message);
    } finally {
      setCoachLoading(false);
    }
  }

  const canSaveToRepertoire = Boolean(activeRepertoireId && isStandardStart && currentMovesUci.length > 0);
  const saveDisabledReason = !activeRepertoireId
    ? "먼저 상단에서 레퍼토리를 생성·선택해 주세요."
    : !isStandardStart
      ? "레퍼토리는 1수(표준 초기 포지션)부터 시작하는 오프닝 라인만 저장할 수 있습니다."
      : currentMovesUci.length === 0
        ? "최소 1수 이상 둔 뒤 저장할 수 있습니다."
        : undefined;

  async function handleSaveLineSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!activeRepertoireId) return;
    setSaveError(null);
    try {
      await apiClient.saveLine(activeRepertoireId, {
        moves_uci: currentMovesUci,
        comment_title: saveTitle,
        comment_body: saveBody,
        arrows: coachArrows,
        highlights: coachHighlights,
        start_fen: startFen,
      });
      closeModal(saveDialogRef);
      await loadTree();
      onRepertoireChanged();
    } catch (err) {
      setSaveError((err as Error).message);
    }
  }

  const combinedArrows: BoardArrow[] = useMemo(() => {
    const out: BoardArrow[] = [];
    if (showSfArrows && analysis?.stockfish.available && analysis.stockfish.lines[0]) {
      const uci = analysis.stockfish.lines[0].move_uci;
      out.push({ from_sq: uci.slice(0, 2), to_sq: uci.slice(2, 4), color: "green" });
    }
    if (showMaiaArrows && analysis?.maia.available && analysis.maia.predictions[0]) {
      const uci = analysis.maia.predictions[0].move_uci;
      out.push({ from_sq: uci.slice(0, 2), to_sq: uci.slice(2, 4), color: "amber" });
    }
    return [...out, ...coachArrows];
  }, [showSfArrows, showMaiaArrows, analysis, coachArrows]);

  return (
    <div className="workspace">
      <div className="col-left">
        <section className="card">
          <div className="opening-bar">
            <Search size={16} style={{ alignSelf: "center", color: "var(--muted)" }} />
            <input
              type="text"
              value={openingQuery}
              onFocus={() => setShowOpeningMenu(true)}
              onBlur={() => window.setTimeout(() => setShowOpeningMenu(false), 180)}
              onChange={(e) => setOpeningQuery(e.target.value)}
              placeholder="오프닝 검색 (예: 이탈리안, 런던, 카로칸, Sicilian)..."
            />
            <button type="button" onClick={() => openModal(importDialogRef)}>
              <FileText size={14} /> PGN/FEN 불러오기
            </button>
            {showOpeningMenu && openingHits.length > 0 && (
              <div className="opening-dropdown">
                {openingHits.map((op) => (
                  <button
                    key={`${op.eco}-${op.name_en}`}
                    type="button"
                    className="opening-item"
                    onMouseDown={() => {
                      setStartFen(INITIAL_FEN);
                      setIsStandardStart(true);
                      setMovesUci(op.moves_uci);
                      setPlyIndex(op.moves_uci.length);
                      setOpeningQuery(`${op.name_ko} (${op.eco})`);
                      setShowOpeningMenu(false);
                      clearPositionAnnotations(true);
                    }}
                  >
                    <strong>
                      {op.eco} · {op.name_ko} <span className="muted">({op.name_en})</span>
                    </strong>
                    <span className="muted">{op.summary_ko}</span>
                  </button>
                ))}
              </div>
            )}
          </div>

          <ChessBoardPanel
            fen={currentFen}
            orientation={orientation}
            arrows={combinedArrows}
            highlights={coachHighlights}
            onPieceDrop={handlePieceDrop}
            onFlip={() => setOrientation((prev) => (prev === "white" ? "black" : "white"))}
            onPrev={() => {
              setPlyIndex((i) => Math.max(0, i - 1));
              clearPositionAnnotations(false);
            }}
            onNext={() => {
              setPlyIndex((i) => Math.min(movesUci.length, i + 1));
              clearPositionAnnotations(false);
            }}
            onReset={() => {
              setStartFen(INITIAL_FEN);
              setIsStandardStart(true);
              setMovesUci([]);
              setPlyIndex(0);
              clearPositionAnnotations(true);
            }}
            canPrev={plyIndex > 0}
            canNext={plyIndex < movesUci.length}
            extraControls={
              <span className="muted">
                {currentMovesSan.length > 0 ? currentMovesSan.join(" ") : "초기 포지션"}
              </span>
            }
          />
        </section>

        <RepertoireTree
          repertoireId={activeRepertoireId}
          nodes={treeNodes}
          onSelectPath={(pathUci, node) => {
            setStartFen(INITIAL_FEN);
            setIsStandardStart(true);
            setMovesUci(pathUci);
            setPlyIndex(pathUci.length);
            setLastSummary(null);
            setCoachArrows(node.arrows || []);
            setCoachHighlights(node.highlights || []);
          }}
          onRefresh={() => {
            void loadTree();
            onRepertoireChanged();
          }}
        />
      </div>

      <div className="col-right">
        <EngineReadout
          analysis={analysis}
          loading={analysisLoading}
          showSfArrows={showSfArrows}
          showMaiaArrows={showMaiaArrows}
          onToggleSfArrows={() => setShowSfArrows((v) => !v)}
          onToggleMaiaArrows={() => setShowMaiaArrows((v) => !v)}
          onPickCandidateMove={(uci) => void runCoach("compare", undefined, uci)}
        />

        <CoachPanel
          userRating={userRating}
          skillTier={skillTier}
          messages={coachMessages}
          loading={coachLoading}
          error={coachError}
          canSaveToRepertoire={canSaveToRepertoire}
          saveDisabledReason={saveDisabledReason}
          onQuickAction={(mode) => void runCoach(mode)}
          onSendQuestion={(q) => void runCoach("chat", q)}
          onClearMessages={() => clearPositionAnnotations(true)}
          onOpenSaveDialog={() => {
            const matchedSummary = lastSummary && lastSummary.fen === currentFen ? lastSummary : null;
            setSaveTitle(matchedSummary?.title || analysis?.opening?.name_ko || "");
            setSaveBody(matchedSummary?.body || "");
            setSaveError(null);
            openModal(saveDialogRef);
          }}
        />
      </div>

      <dialog ref={importDialogRef} aria-labelledby="import-dialog-title">
        <h1 id="import-dialog-title" style={{ margin: 0, fontSize: "1.05rem" }}>
          PGN 또는 FEN 불러오기
        </h1>
        <form onSubmit={handleParseImport} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <textarea
            className="textarea-full"
            value={importText}
            onChange={(e) => setImportText(e.target.value)}
            placeholder="체스닷컴 PGN 또는 FEN 문자열을 붙여넣으세요..."
          />
          {importError && <div className="blunder-alert">{importError}</div>}
          <div className="btn-row" style={{ justifyContent: "flex-end" }}>
            <button type="button" onClick={() => closeModal(importDialogRef)}>
              닫기
            </button>
            <button type="submit" className="primary">
              보드에 불러오기
            </button>
          </div>
        </form>
      </dialog>

      <dialog ref={saveDialogRef} aria-labelledby="save-dialog-title">
        <h1 id="save-dialog-title" style={{ margin: 0, fontSize: "1.05rem" }}>
          현재 라인을 레퍼토리에 저장
        </h1>
        <div className="muted">
          대상 레퍼토리: <strong>{activeRep?.name ?? "-"}</strong> ({currentMovesSan.join(" ")})
        </div>
        <form onSubmit={handleSaveLineSubmit} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <input
            type="text"
            value={saveTitle}
            onChange={(e) => setSaveTitle(e.target.value)}
            placeholder="핵심 아이디어 제목 (예: c3-d4 중앙 돌파 준비)"
            style={{ padding: "7px 10px", background: "var(--bg)", border: "1px solid var(--border)", borderRadius: 7 }}
          />
          <textarea
            className="textarea-full"
            value={saveBody}
            onChange={(e) => setSaveBody(e.target.value)}
            placeholder="체스 책 스타일 노트 (드릴에서 틀렸을 때 힌트로 표시됩니다)"
          />
          {saveError && <div className="blunder-alert">{saveError}</div>}
          <div className="btn-row" style={{ justifyContent: "flex-end" }}>
            <button type="button" onClick={() => closeModal(saveDialogRef)}>
              취소
            </button>
            <button type="submit" className="primary">
              저장하기
            </button>
          </div>
        </form>
      </dialog>
    </div>
  );
}
