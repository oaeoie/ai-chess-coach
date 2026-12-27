import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { ArchitectPanel } from "../components/ArchitectPanel";
import { apiClient } from "../api/client";

describe("ArchitectPanel", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders blueprint checklist after chat and generates only selected chapters", async () => {
    const chatSpy = vi.spyOn(apiClient, "architectChat").mockResolvedValue({
      reply_markdown_ko: "이탈리안 게임은 1200대에서 매우 좋은 선택입니다. 아래 챕터 구성을 확인해 주세요!",
      suggested_choices: ["공격적 라인 강조", "안정적 플랜 위주"],
      blueprint: {
        repertoire_name: "이탈리안 백 레퍼토리",
        side: "white",
        chapters: [
          {
            title: "Ch.1 지우코 피아노 (3...Bc5)",
            subtitle: "중앙 c3-d4 플랜",
            theme: "italian_bc5",
            seed_moves_san: ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"],
            seed_moves_uci: ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5"],
            target_plies: 10,
            expected_frequency_note: "Maia 1450 기준 약 55%",
          },
          {
            title: "Ch.2 투 나이츠 (3...Nf6)",
            subtitle: "날카로운 반격 대응",
            theme: "italian_nf6",
            seed_moves_san: ["e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6"],
            seed_moves_uci: ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "g8f6"],
            target_plies: 10,
            expected_frequency_note: "Maia 1450 기준 약 35%",
          },
        ],
      },
    });

    const genSpy = vi.spyOn(apiClient, "generateChapters").mockResolvedValue({
      repertoire: {
        id: 10,
        name: "이탈리안 백 레퍼토리",
        side: "white",
        created_at: "",
        updated_at: "",
        node_count: 10,
        chapter_count: 1,
      },
      chapters: [
        {
          chapter: {
            id: 101,
            repertoire_id: 10,
            title: "Ch.1 지우코 피아노 핵심",
            subtitle: "중앙 c3-d4 플랜",
            theme: "italian_bc5",
            sort_order: 0,
            node_count: 10,
            due_count: 5,
            created_at: "",
            updated_at: "",
          },
          lines_saved: 2,
          nodes_annotated: 4,
        },
      ],
    });

    const onGenerated = vi.fn();

    render(
      <ArchitectPanel
        activeRepertoire={null}
        userRating={1200}
        skillTier="intermediate"
        maiaElo={1450}
        onChaptersGenerated={onGenerated}
      />,
    );

    const input = screen.getByPlaceholderText(/어떤 오프닝/i);
    fireEvent.change(input, { target: { value: "백으로 이탈리안 짜고 싶어" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(chatSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByText(/공격적 라인 강조/)).toBeInTheDocument();
      expect(screen.getByDisplayValue("Ch.1 지우코 피아노 (3...Bc5)")).toBeInTheDocument();
    });

    // Uncheck the second chapter and edit first chapter title
    const checkboxes = screen.getAllByRole("checkbox");
    expect(checkboxes).toHaveLength(2);
    fireEvent.click(checkboxes[1]);

    const firstTitleInput = screen.getByDisplayValue("Ch.1 지우코 피아노 (3...Bc5)");
    fireEvent.change(firstTitleInput, { target: { value: "Ch.1 지우코 피아노 핵심" } });

    fireEvent.click(screen.getByRole("button", { name: /선택한 1개 챕터 자동 생성/i }));

    await waitFor(() => {
      expect(genSpy).toHaveBeenCalledTimes(1);
      expect(genSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          repertoire_name: "이탈리안 백 레퍼토리",
          side: "white",
          chapters: [
            expect.objectContaining({
              title: "Ch.1 지우코 피아노 핵심",
              seed_moves_san: ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"],
            }),
          ],
        }),
      );
      expect(onGenerated).toHaveBeenCalledTimes(1);
    });
  });
});
