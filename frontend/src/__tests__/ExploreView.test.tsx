import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { ExploreView } from "../components/ExploreView";
import { apiClient } from "../api/client";

vi.mock("react-chessboard", () => ({
  Chessboard: (props: any) => (
    <div data-testid="mock-chessboard" data-fen={props.position} data-orientation={props.boardOrientation}>
      <button
        type="button"
        data-testid="drop-e2e4"
        onClick={() => props.onPieceDrop?.("e2", "e4", "wP")}
      >
        Play e4
      </button>
      <button
        type="button"
        data-testid="drop-d2d4"
        onClick={() => props.onPieceDrop?.("d2", "d4", "wP")}
      >
        Play d4
      </button>
      <button
        type="button"
        data-testid="drop-c7c5"
        onClick={() => props.onPieceDrop?.("c7", "c5", "bP")}
      >
        Play c5
      </button>
      <button
        type="button"
        data-testid="drop-illegal"
        onClick={() => props.onPieceDrop?.("e2", "e5", "wP")}
      >
        Play illegal
      </button>
    </div>
  ),
}));

const sampleRepertoires = [
  { id: 1, name: "이탈리안 백", side: "white" as const, created_at: "", updated_at: "", node_count: 0 },
];

describe("ExploreView", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiClient, "listChapters").mockResolvedValue([]);
    vi.spyOn(apiClient, "getRepertoireTree").mockResolvedValue([]);
    vi.spyOn(apiClient, "searchOpenings").mockResolvedValue([]);
    vi.spyOn(apiClient, "analyzePosition").mockResolvedValue({
      fen: "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
      stockfish: { available: true, lines: [{ rank: 1, move_uci: "e2e4", move_san: "e4", eval_cp: 30, mate_in: null, pv_san: ["e4"], pv_uci: ["e2e4"] }] },
      maia: { available: true, elo: 1450, win_prob_white: 0.51, predictions: [{ move_uci: "e2e4", move_san: "e4", probability: 0.45 }] },
      tempting_blunders: [],
      lichess_stats: [],
    });
  });

  it("disables save button with Korean tooltip when exploring a custom mid-game FEN", async () => {
    vi.spyOn(apiClient, "parseInput").mockResolvedValue({
      kind: "fen",
      start_fen: "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1",
      is_standard_start: false,
      moves_uci: [],
      moves_san: [],
      current_fen: "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1",
    });

    render(
      <ExploreView
        repertoires={sampleRepertoires}
        activeRepertoireId={1}
        userRating={1200}
        skillTier="intermediate"
        maiaElo={1450}
        onRepertoireChanged={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /PGN\/FEN 불러오기/i }));
    const textarea = screen.getByPlaceholderText(/PGN 또는 FEN/i);
    fireEvent.change(textarea, { target: { value: "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1" } });
    fireEvent.click(screen.getByRole("button", { name: /보드에 불러오기/i }));

    await waitFor(() => {
      const saveBtn = screen.getByRole("button", { name: /레퍼토리에 저장/i });
      expect(saveBtn).toBeDisabled();
      expect(saveBtn.getAttribute("title")).toMatch(/1수/);
    });
  });

  it("cancels stale analysis request when navigating moves rapidly", async () => {
    const signals: AbortSignal[] = [];
    vi.spyOn(apiClient, "analyzePosition").mockImplementation((_payload, signal) => {
      if (signal) signals.push(signal);
      return new Promise((resolve) => {
        setTimeout(() => {
          resolve({
            fen: _payload.fen,
            stockfish: { available: true, lines: [] },
            maia: { available: true, elo: 1450, predictions: [] },
            tempting_blunders: [],
            lichess_stats: [],
          });
        }, 300);
      });
    });

    render(
      <ExploreView
        repertoires={sampleRepertoires}
        activeRepertoireId={1}
        userRating={1200}
        skillTier="intermediate"
        maiaElo={1450}
        onRepertoireChanged={vi.fn()}
      />,
    );

    // Wait for first debounced analysis call to fire, then immediately make a move
    await waitFor(() => expect(signals.length).toBeGreaterThanOrEqual(1), { timeout: 1000 });
    fireEvent.click(screen.getByTestId("drop-e2e4"));
    await waitFor(() => expect(signals[0].aborted).toBe(true), { timeout: 1000 });
  });

  it("never auto-calls coach API on move navigation; calls only on button click with active rating and skill tier", async () => {
    const askSpy = vi.spyOn(apiClient, "askCoach").mockResolvedValue({
      mode: "plan",
      markdown_ko: "중앙 전개 플랜입니다.",
      arrows: [{ from_sq: "e2", to_sq: "e4", color: "green" }],
      highlights: ["e4"],
    });

    render(
      <ExploreView
        repertoires={sampleRepertoires}
        activeRepertoireId={1}
        userRating={1700}
        skillTier="advanced"
        maiaElo={1800}
        onRepertoireChanged={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByTestId("drop-e2e4"));
    expect(askSpy).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("tab", { name: /포지션 코치/i }));
    fireEvent.click(screen.getByRole("button", { name: /이 포지션 플랜/i }));
    await waitFor(() => {
      expect(askSpy).toHaveBeenCalledTimes(1);
      expect(askSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          mode: "plan",
          user_rating: 1700,
          skill_tier: "advanced",
          elo: 1800,
        }),
      );
    });
  });

  it("ignores illegal piece drops without throwing chess.js exceptions", () => {
    render(
      <ExploreView
        repertoires={sampleRepertoires}
        activeRepertoireId={1}
        userRating={1200}
        skillTier="intermediate"
        maiaElo={1450}
        onRepertoireChanged={vi.fn()}
      />,
    );

    const beforeFen = screen.getByTestId("mock-chessboard").getAttribute("data-fen");
    expect(() => fireEvent.click(screen.getByTestId("drop-illegal"))).not.toThrow();
    expect(screen.getByTestId("mock-chessboard").getAttribute("data-fen")).toBe(beforeFen);
  });

  it("navigates board moves with ArrowLeft/ArrowRight except when focused inside text inputs", () => {
    render(
      <ExploreView
        repertoires={sampleRepertoires}
        activeRepertoireId={1}
        userRating={1200}
        skillTier="intermediate"
        maiaElo={1450}
        onRepertoireChanged={vi.fn()}
      />,
    );

    const startFen = screen.getByTestId("mock-chessboard").getAttribute("data-fen");
    fireEvent.click(screen.getByTestId("drop-e2e4"));
    const afterE4Fen = screen.getByTestId("mock-chessboard").getAttribute("data-fen");
    expect(afterE4Fen).not.toBe(startFen);

    // ArrowLeft inside an input MUST NOT change board ply
    const searchInput = screen.getByPlaceholderText(/오프닝 검색/i);
    searchInput.focus();
    fireEvent.keyDown(searchInput, { key: "ArrowLeft" });
    expect(screen.getByTestId("mock-chessboard").getAttribute("data-fen")).toBe(afterE4Fen);

    // ArrowLeft on document body navigates back to start position
    searchInput.blur();
    fireEvent.keyDown(window, { key: "ArrowLeft" });
    expect(screen.getByTestId("mock-chessboard").getAttribute("data-fen")).toBe(startFen);

    // ArrowRight navigates forward again
    fireEvent.keyDown(window, { key: "ArrowRight" });
    expect(screen.getByTestId("mock-chessboard").getAttribute("data-fen")).toBe(afterE4Fen);
  });

  it("preserves ArchitectPanel input when switching to Position Coach tab and back", () => {
    render(
      <ExploreView
        repertoires={sampleRepertoires}
        activeRepertoireId={1}
        userRating={1200}
        skillTier="intermediate"
        maiaElo={1450}
        onRepertoireChanged={vi.fn()}
      />,
    );

    const archInput = screen.getByPlaceholderText(/어떤 오프닝/i) as HTMLInputElement;
    fireEvent.change(archInput, { target: { value: "이탈리안 공격형으로 짜줘" } });
    expect(archInput.value).toBe("이탈리안 공격형으로 짜줘");

    fireEvent.click(screen.getByRole("tab", { name: /포지션 코치/i }));
    fireEvent.click(screen.getByRole("tab", { name: /레퍼토리 설계/i }));
    expect((screen.getByPlaceholderText(/어떤 오프닝/i) as HTMLInputElement).value).toBe(
      "이탈리안 공격형으로 짜줘",
    );
  });

  it("clicking AI로 챕터 추가 설계 switches to Architect tab, pre-fills prompt, and focuses input", async () => {
    render(
      <ExploreView
        repertoires={sampleRepertoires}
        activeRepertoireId={1}
        userRating={1200}
        skillTier="intermediate"
        maiaElo={1450}
        onRepertoireChanged={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("tab", { name: /포지션 코치/i }));
    fireEvent.click(screen.getByRole("button", { name: /AI로 챕터 추가 설계/i }));

    await waitFor(() => {
      const archInput = screen.getByPlaceholderText(/어떤 오프닝/i) as HTMLInputElement;
      expect(archInput.value).toContain("이탈리안 백");
      expect(document.activeElement).toBe(archInput);
    });
  });

  it("preserves full mainline continuation when clicking an earlier move and enters sidelines via click or board move", async () => {
    const sampleChapter = {
      id: 10,
      repertoire_id: 1,
      title: "카탈란 핵심",
      subtitle: "",
      theme: "catalan",
      sort_order: 0,
      node_count: 6,
      due_count: 3,
      created_at: "",
      updated_at: "",
    };
    // Tree: 1. d4 Nf6 2. c4 e6 3. g3 (and sideline 2... c5 3. d5)
    const tree = [
      {
        id: 1,
        repertoire_id: 1,
        chapter_id: 10,
        parent_id: null,
        ply: 1,
        move_san: "d4",
        move_uci: "d2d4",
        fen: "rnbqkbnr/pppppppp/8/8/3P4/8/PPP1PPPP/RNBQKBNR b KQkq - 0 1",
        normalized_fen: "rnbqkbnr/pppppppp/8/8/3P4/8/PPP1PPPP/RNBQKBNR b KQkq -",
        priority: 0,
        comment_title: "퀸즈 폰",
        comment_body: "",
        arrows: [],
        highlights: [],
        sm2_ease: 2.5,
        sm2_interval_days: 0,
        sm2_reps: 0,
        sm2_lapses: 0,
        transposition_node_ids: [],
        children: [
          {
            id: 2,
            repertoire_id: 1,
            chapter_id: 10,
            parent_id: 1,
            ply: 2,
            move_san: "Nf6",
            move_uci: "g8f6",
            fen: "rnbqkb1r/pppppppp/5n2/8/3P4/8/PPP1PPPP/RNBQKBNR w KQkq - 1 2",
            normalized_fen: "rnbqkb1r/pppppppp/5n2/8/3P4/8/PPP1PPPP/RNBQKBNR w KQkq -",
            priority: 0,
            comment_title: "",
            comment_body: "",
            arrows: [],
            highlights: [],
            sm2_ease: 2.5,
            sm2_interval_days: 0,
            sm2_reps: 0,
            sm2_lapses: 0,
            transposition_node_ids: [],
            children: [
              {
                id: 3,
                repertoire_id: 1,
                chapter_id: 10,
                parent_id: 2,
                ply: 3,
                move_san: "c4",
                move_uci: "c2c4",
                fen: "rnbqkb1r/pppppppp/5n2/8/2PP4/8/PP2PPPP/RNBQKBNR b KQkq - 0 2",
                normalized_fen: "rnbqkb1r/pppppppp/5n2/8/2PP4/8/PP2PPPP/RNBQKBNR b KQkq -",
                priority: 0,
                comment_title: "중앙 확장",
                comment_body: "",
                arrows: [],
                highlights: [],
                sm2_ease: 2.5,
                sm2_interval_days: 0,
                sm2_reps: 0,
                sm2_lapses: 0,
                transposition_node_ids: [],
                children: [
                  {
                    id: 4,
                    repertoire_id: 1,
                    chapter_id: 10,
                    parent_id: 3,
                    ply: 4,
                    move_san: "e6",
                    move_uci: "e7e6",
                    fen: "rnbqkb1r/pppp1ppp/4pn2/8/2PP4/8/PP2PPPP/RNBQKBNR w KQkq - 0 3",
                    normalized_fen: "rnbqkb1r/pppp1ppp/4pn2/8/2PP4/8/PP2PPPP/RNBQKBNR w KQkq -",
                    priority: 0,
                    comment_title: "",
                    comment_body: "",
                    arrows: [],
                    highlights: [],
                    sm2_ease: 2.5,
                    sm2_interval_days: 0,
                    sm2_reps: 0,
                    sm2_lapses: 0,
                    transposition_node_ids: [],
                    children: [
                      {
                        id: 5,
                        repertoire_id: 1,
                        chapter_id: 10,
                        parent_id: 4,
                        ply: 5,
                        move_san: "g3",
                        move_uci: "g2g3",
                        fen: "rnbqkb1r/pppp1ppp/4pn2/8/2PP4/6P1/PP2PP1P/RNBQKBNR b KQkq - 0 3",
                        normalized_fen: "rnbqkb1r/pppp1ppp/4pn2/8/2PP4/6P1/PP2PP1P/RNBQKBNR b KQkq -",
                        priority: 0,
                        comment_title: "카탈란 피앙케토",
                        comment_body: "",
                        arrows: [],
                        highlights: [],
                        sm2_ease: 2.5,
                        sm2_interval_days: 0,
                        sm2_reps: 0,
                        sm2_lapses: 0,
                        transposition_node_ids: [],
                        children: [],
                      },
                    ],
                  },
                  {
                    id: 6,
                    repertoire_id: 1,
                    chapter_id: 10,
                    parent_id: 3,
                    ply: 4,
                    move_san: "c5",
                    move_uci: "c7c5",
                    fen: "rnbqkb1r/pp1ppppp/5n2/2p5/2PP4/8/PP2PPPP/RNBQKBNR w KQkq - 0 3",
                    normalized_fen: "rnbqkb1r/pp1ppppp/5n2/2p5/2PP4/8/PP2PPPP/RNBQKBNR w KQkq -",
                    priority: 1,
                    comment_title: "베노니 반격",
                    comment_body: "",
                    arrows: [],
                    highlights: [],
                    sm2_ease: 2.5,
                    sm2_interval_days: 0,
                    sm2_reps: 0,
                    sm2_lapses: 0,
                    transposition_node_ids: [],
                    children: [
                      {
                        id: 7,
                        repertoire_id: 1,
                        chapter_id: 10,
                        parent_id: 6,
                        ply: 5,
                        move_san: "d5",
                        move_uci: "d4d5",
                        fen: "rnbqkb1r/pp1ppppp/5n2/2pP4/2P5/8/PP2PPPP/RNBQKBNR b KQkq - 0 3",
                        normalized_fen: "rnbqkb1r/pp1ppppp/5n2/2pP4/2P5/8/PP2PPPP/RNBQKBNR b KQkq -",
                        priority: 0,
                        comment_title: "공간 확보",
                        comment_body: "",
                        arrows: [],
                        highlights: [],
                        sm2_ease: 2.5,
                        sm2_interval_days: 0,
                        sm2_reps: 0,
                        sm2_lapses: 0,
                        transposition_node_ids: [],
                        children: [],
                      },
                    ],
                  },
                ],
              },
            ],
          },
        ],
      },
    ];

    vi.spyOn(apiClient, "listChapters").mockResolvedValue([sampleChapter]);
    vi.spyOn(apiClient, "getRepertoireTree").mockResolvedValue(tree);

    render(
      <ExploreView
        repertoires={sampleRepertoires}
        activeRepertoireId={1}
        userRating={1200}
        skillTier="intermediate"
        maiaElo={1450}
        onRepertoireChanged={vi.fn()}
      />,
    );

    // Wait for chapter tree to load -> click 2. c4
    const c4Btn = await screen.findByRole("button", { name: /2\.\s*c4/i });
    fireEvent.click(c4Btn);
    expect(screen.getByTestId("mock-chessboard").getAttribute("data-fen")).toBe(
      "rnbqkb1r/pppppppp/5n2/8/2PP4/8/PP2PPPP/RNBQKBNR b KQkq - 0 2",
    );

    // Next button & ArrowRight MUST step forward to 2...e6 and 3.g3 (NOT stop at 2.c4!)
    const nextBtn = screen.getByRole("button", { name: "다음 수" });
    expect(nextBtn).not.toBeDisabled();
    fireEvent.keyDown(window, { key: "ArrowRight" });
    expect(screen.getByTestId("mock-chessboard").getAttribute("data-fen")).toBe(
      "rnbqkb1r/pppp1ppp/4pn2/8/2PP4/8/PP2PPPP/RNBQKBNR w KQkq - 0 3",
    );
    fireEvent.keyDown(window, { key: "ArrowRight" });
    expect(screen.getByTestId("mock-chessboard").getAttribute("data-fen")).toBe(
      "rnbqkb1r/pppp1ppp/4pn2/8/2PP4/6P1/PP2PP1P/RNBQKBNR b KQkq - 0 3",
    );

    // Clicking sideline 2... c5 enters the sideline, and ArrowRight steps into 3. d5
    const c5Btn = screen.getByRole("button", { name: /2\.\.\.\s*c5/i });
    fireEvent.click(c5Btn);
    expect(screen.getByTestId("mock-chessboard").getAttribute("data-fen")).toBe(
      "rnbqkb1r/pp1ppppp/5n2/2p5/2PP4/8/PP2PPPP/RNBQKBNR w KQkq - 0 3",
    );
    fireEvent.keyDown(window, { key: "ArrowRight" });
    expect(screen.getByTestId("mock-chessboard").getAttribute("data-fen")).toBe(
      "rnbqkb1r/pp1ppppp/5n2/2pP4/2P5/8/PP2PPPP/RNBQKBNR b KQkq - 0 3",
    );

    // Clicking "처음으로" goes to start WITHOUT wiping the line, so ArrowRight steps to 1. d4
    fireEvent.click(screen.getByRole("button", { name: "처음으로" }));
    expect(screen.getByTestId("mock-chessboard").getAttribute("data-fen")).toBe(
      "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    );
    fireEvent.keyDown(window, { key: "ArrowRight" });
    expect(screen.getByTestId("mock-chessboard").getAttribute("data-fen")).toBe(
      "rnbqkbnr/pppppppp/8/8/3P4/8/PPP1PPPP/RNBQKBNR b KQkq - 0 1",
    );

    // Dragging sideline move 2... c5 directly on the board at 2. c4 enters the sideline and enables ArrowRight -> 3. d5
    fireEvent.click(c4Btn);
    fireEvent.click(screen.getByTestId("drop-c7c5"));
    expect(screen.getByTestId("mock-chessboard").getAttribute("data-fen")).toBe(
      "rnbqkb1r/pp1ppppp/5n2/2p5/2PP4/8/PP2PPPP/RNBQKBNR w KQkq - 0 3",
    );
    fireEvent.keyDown(window, { key: "ArrowRight" });
    expect(screen.getByTestId("mock-chessboard").getAttribute("data-fen")).toBe(
      "rnbqkb1r/pp1ppppp/5n2/2pP4/2P5/8/PP2PPPP/RNBQKBNR b KQkq - 0 3",
    );
  });
});
