import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Chess } from "chess.js";
import { ChevronDown, ChevronUp, Cpu, FileText, Search, Sparkles, MessageSquare } from "lucide-react";
import { apiClient } from "../api/client";
import type {
  BoardArrow,
  CoachMode,
  GenerateChaptersResponse,
  OpeningPreset,
  PositionAnalysis,
  Repertoire,
  RepertoireChapter,
  RepertoireNode,
  Side,
  SkillTier,
} from "../types/chess";
import { ArchitectPanel } from "./ArchitectPanel";
import { BookNotationPanel } from "./BookNotationPanel";
import { ChapterSidebar } from "./ChapterSidebar";
import { ChessBoardPanel } from "./ChessBoardPanel";
import { CoachPanel, type CoachMessage } from "./CoachPanel";
import { EngineReadout } from "./EngineReadout";

const INITIAL_FEN = new Chess().fen();

export interface ExploreViewProps {
  repertoires: Repertoire[];
  activeRepertoireId: number | null;
  userRating: number;
  skillTier: SkillTier;
  maiaElo: number;
  initialPosition?: { movesUci: string[]; fen?: string } | null;
  onRepertoireChanged: () => void;
  onSelectRepertoire?: (repertoireId: number) => void;
  onDrillChapter?: (repertoireId: number, chapterId: number) => void;
  onOpenNewStudy?: () => void;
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

function extractMainlinePath(nodes: RepertoireNode[]): { movesUci: string[]; leaf: RepertoireNode | null } {
  const path: string[] = [];
  let list = nodes;
  let last: RepertoireNode | null = null;
  while (list.length > 0) {
    const main = list[0];
    path.push(main.move_uci);
    last = main;
    list = main.children;
  }
  return { movesUci: path, leaf: last };
}

function findNodeByPath(nodes: RepertoireNode[], pathUci: string[]): RepertoireNode | null {
  if (pathUci.length === 0) return null;
  let list = nodes;
  let found: RepertoireNode | null = null;
  for (const uci of pathUci) {
    found = list.find((n) => n.move_uci === uci) ?? null;
    if (!found) return null;
    list = found.children;
  }
  return found;
}

function extendFromNode(prefixPath: string[], node: RepertoireNode): string[] {
  const full = [...prefixPath];
  let curr: RepertoireNode | undefined = node.children[0];
  while (curr) {
    full.push(curr.move_uci);
    curr = curr.children[0];
  }
  return full;
}

function formatCompactEval(cp: number | null, mateIn: number | null): string {
  if (mateIn !== null) return mateIn > 0 ? `M${mateIn}` : `-M${Math.abs(mateIn)}`;
  if (cp === null) return "—";
  const val = cp / 100;
  return `${val >= 0 ? "+" : ""}${val.toFixed(2)}`;
}

export function ExploreView({
  repertoires,
  activeRepertoireId,
  userRating,
  skillTier,
  maiaElo,
  initialPosition,
  onRepertoireChanged,
  onSelectRepertoire,
  onDrillChapter,
  onOpenNewStudy,
}: ExploreViewProps) {
  const [startFen, setStartFen] = useState<string>(INITIAL_FEN);
  const [isStandardStart, setIsStandardStart] = useState<boolean>(true);
  const [movesUci, setMovesUci] = useState<string[]>([]);
  const [plyIndex, setPlyIndex] = useState<number>(0);
  const [orientation, setOrientation] = useState<Side>("white");

  const [chapters, setChapters] = useState<RepertoireChapter[]>([]);
  const [chaptersLoadedForRepId, setChaptersLoadedForRepId] = useState<number | null | undefined>(undefined);
  const [activeChapterId, setActiveChapterId] = useState<number | null>(null);
  const [treeNodes, setTreeNodes] = useState<RepertoireNode[]>([]);
  const [rightTab, setRightTab] = useState<"architect" | "coach">("architect");
  const [architectFocusSignal, setArchitectFocusSignal] = useState<number>(0);
  const [showEngineDetail, setShowEngineDetail] = useState<boolean>(false);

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

  const pendingChapterSelectRef = useRef<number | null>(null);
  const skipNextChapterBoardLoadRef = useRef<boolean>(Boolean(initialPosition));
  const chaptersReqIdRef = useRef<number>(0);
  const treeReqIdRef = useRef<number>(0);

  const activeRep = useMemo(
    () => repertoires.find((r) => r.id === activeRepertoireId) ?? null,
    [repertoires, activeRepertoireId],
  );

  const activeChapter = useMemo(
    () => chapters.find((c) => c.id === activeChapterId) ?? null,
    [chapters, activeChapterId],
  );

  useEffect(() => {
    if (activeRep) setOrientation(activeRep.side);
  }, [activeRep?.id]);

  useEffect(() => {
    if (!initialPosition) return;
    skipNextChapterBoardLoadRef.current = true;
    setCoachArrows([]);
    setCoachHighlights([]);
    setLastSummary(null);
    setCoachMessages([]);
    setRightTab("coach");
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

  const resetBoardToStart = useCallback(() => {
    setStartFen(INITIAL_FEN);
    setIsStandardStart(true);
    setMovesUci([]);
    setPlyIndex(0);
    clearPositionAnnotations(false);
  }, [clearPositionAnnotations]);

  const loadChapters = useCallback(
    async (preferredChapterId?: number | null) => {
      const reqId = ++chaptersReqIdRef.current;
      if (!activeRepertoireId) {
        setChapters([]);
        setActiveChapterId(null);
        setTreeNodes([]);
        setChaptersLoadedForRepId(null);
        if (skipNextChapterBoardLoadRef.current) {
          skipNextChapterBoardLoadRef.current = false;
        } else {
          resetBoardToStart();
        }
        return;
      }
      try {
        const list = await apiClient.listChapters(activeRepertoireId);
        if (chaptersReqIdRef.current !== reqId) return;
        setChapters(list);
        const pending = preferredChapterId ?? pendingChapterSelectRef.current;
        pendingChapterSelectRef.current = null;
        setActiveChapterId((prev) => {
          if (pending && list.some((c) => c.id === pending)) return pending;
          if (prev && list.some((c) => c.id === prev)) return prev;
          return list[0]?.id ?? null;
        });
        setChaptersLoadedForRepId(activeRepertoireId);
      } catch {
        if (chaptersReqIdRef.current !== reqId) return;
        setChapters([]);
        setActiveChapterId(null);
        setChaptersLoadedForRepId(activeRepertoireId);
      }
    },
    [activeRepertoireId, resetBoardToStart],
  );

  useEffect(() => {
    void loadChapters();
  }, [loadChapters]);

  const loadTree = useCallback(
    async (autoLoadMainline = false, overrideChapterId?: number | null) => {
      if (!activeRepertoireId || chaptersLoadedForRepId !== activeRepertoireId) {
        return;
      }
      const targetChapterId = overrideChapterId !== undefined ? overrideChapterId : activeChapterId;
      const reqId = ++treeReqIdRef.current;
      if (targetChapterId === null) {
        setTreeNodes([]);
        if (autoLoadMainline) {
          if (skipNextChapterBoardLoadRef.current) {
            skipNextChapterBoardLoadRef.current = false;
          } else {
            resetBoardToStart();
          }
        }
        return;
      }
      try {
        const nodes = await apiClient.getRepertoireTree(activeRepertoireId, targetChapterId);
        if (treeReqIdRef.current !== reqId) return;
        setTreeNodes(nodes);
        if (autoLoadMainline) {
          if (skipNextChapterBoardLoadRef.current) {
            skipNextChapterBoardLoadRef.current = false;
          } else if (nodes.length > 0) {
            const { movesUci: mainPath } = extractMainlinePath(nodes);
            setStartFen(INITIAL_FEN);
            setIsStandardStart(true);
            setMovesUci(mainPath);
            setPlyIndex(Math.min(1, mainPath.length));
            setCoachArrows([]);
            setCoachHighlights([]);
            setLastSummary(null);
          } else {
            resetBoardToStart();
          }
        }
      } catch {
        if (treeReqIdRef.current !== reqId) return;
        setTreeNodes([]);
      }
    },
    [activeRepertoireId, activeChapterId, chaptersLoadedForRepId, resetBoardToStart],
  );

  useEffect(() => {
    void loadTree(true);
  }, [loadTree]);

  // Sync saved book arrows & highlights when stepping through a chapter
  const activeBookNode = useMemo(
    () => (isStandardStart ? findNodeByPath(treeNodes, currentMovesUci) : null),
    [isStandardStart, treeNodes, currentMovesUci],
  );

  const hasTreeContinuation =
    isStandardStart &&
    (plyIndex === 0 ? treeNodes.length > 0 : Boolean(activeBookNode && activeBookNode.children.length > 0));

  const canPrev = plyIndex > 0;
  const canNext = plyIndex < movesUci.length || hasTreeContinuation;

  const stepFirst = useCallback(() => {
    if (plyIndex === 0) return;
    setPlyIndex(0);
    clearPositionAnnotations(false);
  }, [plyIndex, clearPositionAnnotations]);

  const stepPrev = useCallback(() => {
    if (plyIndex === 0) return;
    setPlyIndex((i) => Math.max(0, i - 1));
    clearPositionAnnotations(false);
  }, [plyIndex, clearPositionAnnotations]);

  const stepNext = useCallback(() => {
    if (plyIndex < movesUci.length) {
      setPlyIndex((i) => Math.min(movesUci.length, i + 1));
      clearPositionAnnotations(false);
      return;
    }
    if (!isStandardStart || treeNodes.length === 0) return;
    if (plyIndex === 0) {
      const { movesUci: mainPath } = extractMainlinePath(treeNodes);
      setMovesUci(mainPath);
      setPlyIndex(Math.min(1, mainPath.length));
      clearPositionAnnotations(false);
      return;
    }
    if (activeBookNode && activeBookNode.children.length > 0) {
      const extended = extendFromNode(currentMovesUci, activeBookNode);
      setMovesUci(extended);
      setPlyIndex(currentMovesUci.length + 1);
      clearPositionAnnotations(false);
    }
  }, [plyIndex, movesUci.length, isStandardStart, treeNodes, activeBookNode, currentMovesUci, clearPositionAnnotations]);

  const stepLast = useCallback(() => {
    if (movesUci.length > 0 && plyIndex < movesUci.length) {
      setPlyIndex(movesUci.length);
      clearPositionAnnotations(false);
      return;
    }
    if (isStandardStart && treeNodes.length > 0) {
      if (plyIndex === 0) {
        const { movesUci: mainPath } = extractMainlinePath(treeNodes);
        setMovesUci(mainPath);
        setPlyIndex(mainPath.length);
        clearPositionAnnotations(false);
      } else if (activeBookNode && activeBookNode.children.length > 0) {
        const extended = extendFromNode(currentMovesUci, activeBookNode);
        setMovesUci(extended);
        setPlyIndex(extended.length);
        clearPositionAnnotations(false);
      }
    }
  }, [movesUci.length, plyIndex, isStandardStart, treeNodes, activeBookNode, currentMovesUci, clearPositionAnnotations]);

  // Capture-phase keyboard navigation: ←/→ step moves, ↑/Home start, ↓/End end
  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if (e.altKey || e.ctrlKey || e.metaKey) return;
      if (typeof document !== "undefined" && document.querySelector("dialog[open]")) return;
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        stepPrev();
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        stepNext();
      } else if (e.key === "ArrowUp" || e.key === "Home") {
        e.preventDefault();
        stepFirst();
      } else if (e.key === "ArrowDown" || e.key === "End") {
        e.preventDefault();
        stepLast();
      }
    }
    window.addEventListener("keydown", handleKeyDown, true);
    return () => window.removeEventListener("keydown", handleKeyDown, true);
  }, [stepPrev, stepNext, stepFirst, stepLast]);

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
      const nextPrefix = [...currentMovesUci, uci];
      // If the played move matches a saved chapter node (mainline or sideline), follow its continuation!
      const matchedNode = isStandardStart ? findNodeByPath(treeNodes, nextPrefix) : null;
      const fullPath = matchedNode ? extendFromNode(nextPrefix, matchedNode) : nextPrefix;
      setMovesUci(fullPath);
      setPlyIndex(nextPrefix.length);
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
    ? "먼저 상단에서 연구(레퍼토리)를 생성·선택해 주세요."
    : !isStandardStart
      ? "레퍼토리는 1수(표준 초기 포지션)부터 시작하는 오프닝 라인만 저장할 수 있습니다."
      : currentMovesUci.length === 0
        ? "최소 1수 이상 둔 뒤 저장할 수 있습니다."
        : undefined;

  function handleOpenSaveDialog() {
    const matchedSummary = lastSummary && lastSummary.fen === currentFen ? lastSummary : null;
    setSaveTitle(matchedSummary?.title || analysis?.opening?.name_ko || "");
    setSaveBody(matchedSummary?.body || "");
    setSaveError(null);
    openModal(saveDialogRef);
  }

  async function handleSaveLineSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!activeRepertoireId) return;
    setSaveError(null);
    try {
      const saved = await apiClient.saveLine(activeRepertoireId, {
        moves_uci: currentMovesUci,
        comment_title: saveTitle,
        comment_body: saveBody,
        arrows: coachArrows,
        highlights: coachHighlights,
        start_fen: startFen,
        chapter_id: activeChapterId,
      });
      closeModal(saveDialogRef);
      const nextChapterId = saved.chapter_id ?? activeChapterId;
      skipNextChapterBoardLoadRef.current = true;
      await loadChapters(nextChapterId);
      await loadTree(false, nextChapterId);
      onRepertoireChanged();
    } catch (err) {
      setSaveError((err as Error).message);
    }
  }

  function handleChaptersGenerated(result: GenerateChaptersResponse) {
    const firstChapterId = result.chapters[0]?.chapter.id ?? null;
    pendingChapterSelectRef.current = firstChapterId;
    onRepertoireChanged();
    if (result.repertoire.id !== activeRepertoireId) {
      onSelectRepertoire?.(result.repertoire.id);
    } else {
      void loadChapters(firstChapterId);
    }
  }

  const effectiveCoachArrows = coachArrows.length > 0 ? coachArrows : (activeBookNode?.arrows ?? []);
  const effectiveHighlights = coachHighlights.length > 0 ? coachHighlights : (activeBookNode?.highlights ?? []);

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
    return [...out, ...effectiveCoachArrows];
  }, [showSfArrows, showMaiaArrows, analysis, effectiveCoachArrows]);

  const sfTop = analysis?.stockfish.available ? analysis.stockfish.lines[0] : null;
  const maiaTop = analysis?.maia.available ? analysis.maia.predictions[0] : null;
  const blunderCount = analysis?.tempting_blunders.length ?? 0;

  return (
    <div className="study-workspace">
      {/* Column 1: Lichess Study Chapter Sidebar */}
      <ChapterSidebar
        activeRepertoire={activeRep}
        chapters={chapters}
        activeChapterId={activeChapterId}
        onSelectChapter={(chId) => {
          setActiveChapterId(chId);
          clearPositionAnnotations(false);
        }}
        onChaptersChanged={(preferredId) => {
          void loadChapters(preferredId);
          onRepertoireChanged();
        }}
        onOpenArchitect={() => {
          setRightTab("architect");
          setArchitectFocusSignal((n) => n + 1);
        }}
        onDrillChapter={onDrillChapter}
        onOpenNewStudy={onOpenNewStudy}
      />

      {/* Column 2: Interactive Board + Compact Engine Strip + Chess-Book Notation */}
      <div className="study-center">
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
            highlights={effectiveHighlights}
            onPieceDrop={handlePieceDrop}
            onFlip={() => setOrientation((prev) => (prev === "white" ? "black" : "white"))}
            onFirst={stepFirst}
            onPrev={stepPrev}
            onNext={stepNext}
            onLast={stepLast}
            onReset={() => {
              setStartFen(INITIAL_FEN);
              setIsStandardStart(true);
              setMovesUci([]);
              setPlyIndex(0);
              clearPositionAnnotations(true);
            }}
            canPrev={canPrev}
            canNext={canNext}
            extraControls={
              <span className="muted" style={{ fontSize: "0.8rem" }}>
                {currentMovesSan.length > 0 ? `${currentMovesSan.length}/${movesUci.length}수` : "초기 보드"} · ←/→/↑/↓
              </span>
            }
          />

          {/* Compact Expandable Stockfish / Maia Strip */}
          <div className="engine-strip">
            <div className="engine-strip-summary">
              <Cpu size={14} color="var(--accent)" />
              {analysisLoading ? (
                <span className="muted">엔진 분석 중...</span>
              ) : (
                <>
                  <span>
                    SF:{" "}
                    <strong className="eval-badge">
                      {sfTop ? `${formatCompactEval(sfTop.eval_cp, sfTop.mate_in)} ${sfTop.move_san}` : "미연결"}
                    </strong>
                  </span>
                  <span className="muted">|</span>
                  <span>
                    Maia {maiaElo}:{" "}
                    <strong className="prob-badge">
                      {maiaTop ? `${maiaTop.move_san} ${Math.round(maiaTop.probability * 100)}%` : "미설치"}
                    </strong>
                  </span>
                  {blunderCount > 0 && (
                    <span className="tag" style={{ borderColor: "var(--danger)", color: "#f69696" }}>
                      함정 경고 {blunderCount}
                    </span>
                  )}
                </>
              )}
            </div>
            <button
              type="button"
              className="strip-toggle-btn"
              onClick={() => setShowEngineDetail((v) => !v)}
            >
              엔진 상세 {showEngineDetail ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
            </button>
          </div>
        </section>

        {showEngineDetail && (
          <EngineReadout
            analysis={analysis}
            loading={analysisLoading}
            showSfArrows={showSfArrows}
            showMaiaArrows={showMaiaArrows}
            onToggleSfArrows={() => setShowSfArrows((v) => !v)}
            onToggleMaiaArrows={() => setShowMaiaArrows((v) => !v)}
            onPickCandidateMove={(uci) => {
              setRightTab("coach");
              void runCoach("compare", undefined, uci);
            }}
          />
        )}

        <BookNotationPanel
          repertoireId={activeRepertoireId}
          activeChapter={activeChapter}
          nodes={treeNodes}
          currentMovesUci={currentMovesUci}
          canSaveToRepertoire={canSaveToRepertoire}
          saveDisabledReason={saveDisabledReason}
          onSelectPath={(pathUci, node) => {
            const fullPath = extendFromNode(pathUci, node);
            setStartFen(INITIAL_FEN);
            setIsStandardStart(true);
            setMovesUci(fullPath);
            setPlyIndex(pathUci.length);
            setLastSummary(null);
            setCoachArrows([]);
            setCoachHighlights([]);
          }}
          onOpenSaveDialog={handleOpenSaveDialog}
          onRefresh={() => {
            void loadTree(false);
            void loadChapters(activeChapterId);
            onRepertoireChanged();
          }}
        />
      </div>

      {/* Column 3: 2-Tab Right Panel (AI Repertoire Architect / Position Coach) */}
      <div className="study-right">
        <div className="card right-panel-card">
          <div className="panel-tabs" role="tablist" aria-label="AI 코치 패널">
            <button
              type="button"
              role="tab"
              aria-selected={rightTab === "architect"}
              className={rightTab === "architect" ? "active" : ""}
              onClick={() => setRightTab("architect")}
            >
              <Sparkles size={14} /> 레퍼토리 설계
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={rightTab === "coach"}
              className={rightTab === "coach" ? "active" : ""}
              onClick={() => setRightTab("coach")}
            >
              <MessageSquare size={14} /> 포지션 코치
            </button>
          </div>

          <div hidden={rightTab !== "architect"}>
            <ArchitectPanel
              activeRepertoire={activeRep}
              existingChapterCount={chapters.length}
              focusSignal={architectFocusSignal}
              userRating={userRating}
              skillTier={skillTier}
              maiaElo={maiaElo}
              onChaptersGenerated={handleChaptersGenerated}
            />
          </div>
          <div hidden={rightTab !== "coach"}>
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
              onOpenSaveDialog={handleOpenSaveDialog}
            />
          </div>
        </div>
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
          현재 수순을 {activeChapter ? `'${activeChapter.title}'` : "챕터"}에 저장
        </h1>
        <form onSubmit={handleSaveLineSubmit} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div className="muted">수순: {currentMovesSan.join(" ")}</div>
          <input
            type="text"
            value={saveTitle}
            onChange={(e) => setSaveTitle(e.target.value)}
            placeholder="핵심 아이디어 제목 (예: c3로 d4 중앙 준비)"
            style={{
              background: "var(--bg)",
              border: "1px solid var(--border)",
              borderRadius: 7,
              padding: "7px 10px",
            }}
          />
          <textarea
            className="textarea-full"
            value={saveBody}
            onChange={(e) => setSaveBody(e.target.value)}
            placeholder="체스 책 스타일 메모를 적거나, 포지션 코치의 '책 스타일 요약 만들기' 결과를 그대로 저장하세요..."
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
