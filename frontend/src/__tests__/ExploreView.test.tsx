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
});
