import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { RepertoireTree } from "../components/RepertoireTree";
import type { RepertoireNode } from "../types/chess";

const makeNode = (overrides: Partial<RepertoireNode>): RepertoireNode => ({
  id: 1,
  repertoire_id: 1,
  parent_id: null,
  ply: 1,
  move_san: "e4",
  move_uci: "e2e4",
  fen: "",
  normalized_fen: "",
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
  children: [],
  ...overrides,
});

describe("RepertoireTree", () => {
  it("renders main line, alternative badge, and transposition indicator", () => {
    const nodes: RepertoireNode[] = [
      makeNode({
        id: 1,
        move_san: "c3",
        move_uci: "c2c3",
        priority: 0,
        comment_title: "d4 준비",
        transposition_node_ids: [9],
      }),
      makeNode({
        id: 2,
        move_san: "d3",
        move_uci: "d2d3",
        priority: 1,
        comment_title: "안정적 전개",
      }),
    ];

    render(
      <RepertoireTree
        repertoireId={1}
        nodes={nodes}
        onSelectPath={vi.fn()}
        onRefresh={vi.fn()}
      />,
    );

    expect(screen.getByText(/주 라인/)).toBeInTheDocument();
    expect(screen.getByText(/대안/)).toBeInTheDocument();
    expect(screen.getByText(/같은 포지션/)).toBeInTheDocument();
    expect(screen.getByText(/d4 준비/)).toBeInTheDocument();
  });
});
