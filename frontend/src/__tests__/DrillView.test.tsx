import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { DrillView } from "../components/DrillView";
import { apiClient } from "../api/client";
import type { DrillSessionLine } from "../types/chess";

vi.mock("react-chessboard", () => ({
  Chessboard: (props: any) => (
    <div data-testid="mock-chessboard" data-fen={props.position} data-orientation={props.boardOrientation}>
      <button type="button" data-testid="drop-c7c6" onClick={() => props.onPieceDrop?.("c7", "c6", "bP")}>
        Play c6
      </button>
      <button type="button" data-testid="drop-e7e5" onClick={() => props.onPieceDrop?.("e7", "e5", "bP")}>
        Play e5
      </button>
      <button type="button" data-testid="drop-a7a6" onClick={() => props.onPieceDrop?.("a7", "a6", "bP")}>
        Play a6
      </button>
      <button type="button" data-testid="drop-d7d5" onClick={() => props.onPieceDrop?.("d7", "d5", "bP")}>
        Play d5
      </button>
      <button type="button" data-testid="drop-a2a3" onClick={() => props.onPieceDrop?.("a2", "a3", "wP")}>
        Play a3
      </button>
      <button type="button" data-testid="drop-e2e4" onClick={() => props.onPieceDrop?.("e2", "e4", "wP")}>
        Play e4
      </button>
    </div>
  ),
}));

const blackLine: DrillSessionLine = {
  repertoire_id: 2,
  repertoire_name: "카로칸 흑",
  side: "black",
  line_node_ids: [10, 11],
  moves_uci: ["e2e4", "c7c6"],
  due_count: 1,
  steps: [
    {
      node_id: 11,
      parent_node_id: 10,
      ply: 2,
      fen_before: "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
      fen_after: "rnbqkbnr/pp1ppppp/2p5/8/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
      expected_move_uci: "c7c6",
      expected_move_san: "c6",
      alternative_moves_uci: ["e7e5"],
      comment_title: "d5 준비",
      comment_body: "c6로 d5 중앙 반격을 탄탄하게 준비합니다.",
      opponent_auto_moves: [
        { move_uci: "e2e4", move_san: "e4", fen: "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1" },
      ],
    },
  ],
};

describe("DrillView", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiClient, "listChapters").mockResolvedValue([]);
    vi.spyOn(apiClient, "nextDrill").mockResolvedValue(blackLine);
  });

  it("black repertoire auto-plays opponent move 1, orients black, and completes on correct user move", async () => {
    vi.spyOn(apiClient, "submitDrillAttempt").mockResolvedValue({
      outcome: "correct",
      message_ko: "정확합니다! (c6)",
      expected_move_san: "c6",
      expected_move_uci: "c7c6",
      hint_title: "d5 준비",
      hint_body: "c6로 d5 중앙 반격을 탄탄하게 준비합니다.",
      sm2_updated: true,
    });

    render(
      <DrillView
        repertoires={[{ id: 2, name: "카로칸 흑", side: "black", created_at: "", updated_at: "", node_count: 2 }]}
        activeRepertoireId={2}
        userRating={1200}
        skillTier="intermediate"
        maiaElo={1450}
        onJumpToExplore={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("mock-chessboard").getAttribute("data-orientation")).toBe("black");
    });

    fireEvent.click(screen.getByTestId("drop-c7c6"));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /여기서 Maia와 이어두기/i })).toBeInTheDocument();
    });
  });

  it("alternative saved move shows friendly retry prompt without wrong penalty", async () => {
    vi.spyOn(apiClient, "submitDrillAttempt").mockResolvedValue({
      outcome: "alternative_saved",
      message_ko: "e5도 저장해 둔 대안 수입니다! 감점 없이 넘어갈게요 — 이번에는 목표 라인의 수를 찾아볼까요?",
      expected_move_san: null,
      expected_move_uci: null,
      hint_title: "d5 준비",
      hint_body: "c6로 d5 중앙 반격을 탄탄하게 준비합니다.",
      sm2_updated: false,
    });

    render(
      <DrillView
        repertoires={[{ id: 2, name: "카로칸 흑", side: "black", created_at: "", updated_at: "", node_count: 2 }]}
        activeRepertoireId={2}
        userRating={1200}
        skillTier="intermediate"
        maiaElo={1450}
        onJumpToExplore={vi.fn()}
      />,
    );

    await waitFor(() => expect(screen.getByTestId("drop-e7e5")).toBeInTheDocument());
    fireEvent.click(screen.getByTestId("drop-e7e5"));

    await waitFor(() => {
      expect(screen.getByText(/대안 수입니다/)).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /정답 보기/i })).not.toBeInTheDocument();
    });
  });

  it("wrong move shows saved idea hint and calls AI coach with mode=drill_mistake", async () => {
    vi.spyOn(apiClient, "submitDrillAttempt").mockResolvedValue({
      outcome: "wrong",
      message_ko: "저장된 레퍼토리 수와 다릅니다.",
      expected_move_san: "c6",
      expected_move_uci: "c7c6",
      hint_title: "d5 준비",
      hint_body: "c6로 d5 중앙 반격을 탄탄하게 준비합니다.",
      sm2_updated: true,
    });
    const askSpy = vi.spyOn(apiClient, "askCoach").mockResolvedValue({
      mode: "drill_mistake",
      markdown_ko: "a6는 너무 느리고 중앙 싸움을 놓칩니다.",
      arrows: [],
      highlights: [],
    });

    render(
      <DrillView
        repertoires={[{ id: 2, name: "카로칸 흑", side: "black", created_at: "", updated_at: "", node_count: 2 }]}
        activeRepertoireId={2}
        userRating={1200}
        skillTier="intermediate"
        maiaElo={1450}
        onJumpToExplore={vi.fn()}
      />,
    );

    await waitFor(() => expect(screen.getByTestId("drop-a7a6")).toBeInTheDocument());
    fireEvent.click(screen.getByTestId("drop-a7a6"));

    await waitFor(() => expect(screen.getByText(/d5 중앙 반격/)).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /왜 내 수가 아쉬운지 AI에게 묻기/i }));

    await waitFor(() => {
      expect(askSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          mode: "drill_mistake",
          candidate_move_uci: "a7a6",
          expected_move_uci: "c7c6",
        }),
      );
      expect(screen.getByText(/너무 느리고/)).toBeInTheDocument();
    });
  });

  it("end of line offers Maia sparring and jump-to-explore handoff", async () => {
    vi.spyOn(apiClient, "submitDrillAttempt").mockResolvedValue({
      outcome: "correct",
      message_ko: "정확합니다! (c6)",
      expected_move_san: "c6",
      expected_move_uci: "c7c6",
      hint_title: "d5 준비",
      hint_body: "",
      sm2_updated: true,
    });
    const maiaSpy = vi.spyOn(apiClient, "maiaPlay").mockResolvedValue({
      available: true,
      move_uci: "d2d4",
      move_san: "d4",
      probability: 0.55,
    });
    const onJump = vi.fn();

    render(
      <DrillView
        repertoires={[{ id: 2, name: "카로칸 흑", side: "black", created_at: "", updated_at: "", node_count: 2 }]}
        activeRepertoireId={2}
        userRating={1200}
        skillTier="intermediate"
        maiaElo={1450}
        onJumpToExplore={onJump}
      />,
    );

    await waitFor(() => expect(screen.getByTestId("drop-c7c6")).toBeInTheDocument());
    fireEvent.click(screen.getByTestId("drop-c7c6"));

    const sparBtn = await screen.findByRole("button", { name: /여기서 Maia와 이어두기/i });
    fireEvent.click(sparBtn);

    await waitFor(() => expect(maiaSpy).toHaveBeenCalledTimes(1));

    fireEvent.click(screen.getByRole("button", { name: /탐구 보드에서 분석하기/i }));
    expect(onJump).toHaveBeenCalledWith(expect.arrayContaining(["e2e4", "c7c6", "d2d4"]));
  });

  it("aligns playedMovesUci with fen_after when White line has trailing Black move and sends assisted=true on retry", async () => {
    const whiteTrailingLine: DrillSessionLine = {
      repertoire_id: 1,
      repertoire_name: "이탈리안 백",
      side: "white",
      line_node_ids: [1, 2],
      moves_uci: ["e2e4", "e7e5"],
      due_count: 1,
      steps: [
        {
          node_id: 1,
          parent_node_id: null,
          ply: 1,
          fen_before: "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
          fen_after: "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
          expected_move_uci: "e2e4",
          expected_move_san: "e4",
          alternative_moves_uci: [],
          comment_title: "중앙 점유",
          comment_body: "",
          opponent_auto_moves: [],
        },
      ],
    };
    vi.spyOn(apiClient, "nextDrill").mockResolvedValue(whiteTrailingLine);
    const submitSpy = vi
      .spyOn(apiClient, "submitDrillAttempt")
      .mockResolvedValueOnce({
        outcome: "wrong",
        message_ko: "오답",
        expected_move_san: "e4",
        expected_move_uci: "e2e4",
        hint_title: "중앙 점유",
        hint_body: "",
        sm2_updated: true,
      })
      .mockResolvedValueOnce({
        outcome: "correct",
        message_ko: "확인",
        expected_move_san: "e4",
        expected_move_uci: "e2e4",
        hint_title: "중앙 점유",
        hint_body: "",
        sm2_updated: false,
      });
    vi.spyOn(apiClient, "maiaPlay").mockResolvedValue({
      available: true,
      move_uci: "c7c5",
      move_san: "c5",
      probability: 0.4,
    });
    const onJump = vi.fn();

    render(
      <DrillView
        repertoires={[{ id: 1, name: "이탈리안 백", side: "white", created_at: "", updated_at: "", node_count: 2 }]}
        activeRepertoireId={1}
        userRating={1200}
        skillTier="intermediate"
        maiaElo={1450}
        onJumpToExplore={onJump}
      />,
    );

    // Wait for line load
    await waitFor(() => expect(screen.getByText(/이탈리안 백/)).toBeInTheDocument());
    // Trigger an illegal move first (should not throw)
    fireEvent.click(screen.getByTestId("drop-c7c6"));
    expect(submitSpy).not.toHaveBeenCalled();

    // Wrong White move -> sets assisted=true
    fireEvent.click(screen.getByTestId("drop-a2a3"));
    await waitFor(() => expect(submitSpy).toHaveBeenCalledWith(1, "a2a3", false));

    // Retry with correct White move -> must pass assisted=true
    fireEvent.click(screen.getByTestId("drop-e2e4"));
    await waitFor(() => expect(submitSpy).toHaveBeenCalledWith(1, "e2e4", true));

    // Start Maia sparring from ply 1 (e2e4) -> Maia plays c7c5 -> Jump to Explore gets ["e2e4", "c7c5"] (NOT ["e2e4", "e7e5", "c7c5"])
    const sparBtn = await screen.findByRole("button", { name: /여기서 Maia와 이어두기/i });
    fireEvent.click(sparBtn);
    await waitFor(() => expect(screen.getByText(/Maia-2가 c5/)).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: /탐구 보드에서 분석하기/i }));
    expect(onJump).toHaveBeenCalledWith(["e2e4", "c7c5"]);
  });

  it("passes initialChapterId to nextDrill and displays the active chapter title", async () => {
    vi.spyOn(apiClient, "listChapters").mockResolvedValue([
      {
        id: 21,
        repertoire_id: 2,
        title: "Ch.1 어드밴스 대응",
        subtitle: "",
        theme: "advance",
        sort_order: 0,
        node_count: 6,
        due_count: 3,
        created_at: "",
        updated_at: "",
      },
      {
        id: 22,
        repertoire_id: 2,
        title: "Ch.2 클래시컬 대응",
        subtitle: "",
        theme: "classical",
        sort_order: 1,
        node_count: 6,
        due_count: 2,
        created_at: "",
        updated_at: "",
      },
    ]);
    const nextSpy = vi.spyOn(apiClient, "nextDrill").mockResolvedValue({
      ...blackLine,
      chapter_id: 22,
      chapter_title: "Ch.2 클래시컬 대응",
    });

    render(
      <DrillView
        repertoires={[{ id: 2, name: "카로칸 흑", side: "black", created_at: "", updated_at: "", node_count: 12 }]}
        activeRepertoireId={2}
        initialChapterId={22}
        userRating={1200}
        skillTier="intermediate"
        maiaElo={1450}
        onJumpToExplore={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(nextSpy).toHaveBeenCalledWith(2, 22);
      expect(screen.getByLabelText("드릴 대상 챕터")).toHaveValue("22");
      expect(screen.getByText(/카로칸 흑 · Ch\.2 클래시컬 대응/)).toBeInTheDocument();
    });
  });
});
