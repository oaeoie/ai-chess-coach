import type {
  AppSettings,
  ArchitectChatResponse,
  AttemptResult,
  BoardArrow,
  CoachMode,
  CoachResponse,
  DrillSessionLine,
  GenerateChapterSpec,
  GenerateChaptersResponse,
  HealthResponse,
  MaiaPlayResponse,
  OpeningPreset,
  ParseInputResponse,
  PositionAnalysis,
  Repertoire,
  RepertoireChapter,
  RepertoireNode,
  Side,
  SkillTier,
  UpdateStatusResponse,
} from "../types/chess";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  if (!resp.ok) {
    let detail = `요청 실패 (HTTP ${resp.status})`;
    try {
      const body = await resp.json();
      if (typeof body?.detail === "string") detail = body.detail;
    } catch {
      // ignore non-JSON error bodies
    }
    throw new Error(detail);
  }
  return resp.json() as Promise<T>;
}

export const apiClient = {
  getHealth(): Promise<HealthResponse> {
    return requestJson<HealthResponse>("/api/health");
  },

  getUpdateStatus(force = false): Promise<UpdateStatusResponse> {
    const qs = force ? "?force=true" : "";
    return requestJson<UpdateStatusResponse>(`/api/update/status${qs}`);
  },

  getSettings(): Promise<AppSettings> {
    return requestJson<AppSettings>("/api/settings");
  },

  updateSettings(payload: Partial<AppSettings>): Promise<AppSettings> {
    return requestJson<AppSettings>("/api/settings", {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },

  searchOpenings(query: string): Promise<OpeningPreset[]> {
    const qs = new URLSearchParams({ q: query, limit: "25" });
    return requestJson<OpeningPreset[]>(`/api/openings/search?${qs.toString()}`);
  },

  analyzePosition(
    payload: { fen: string; moves_uci: string[]; elo: number; skill_tier: SkillTier; multipv?: number },
    signal?: AbortSignal,
  ): Promise<PositionAnalysis> {
    return requestJson<PositionAnalysis>("/api/analysis/position", {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    });
  },

  parseInput(text: string): Promise<ParseInputResponse> {
    return requestJson<ParseInputResponse>("/api/analysis/parse-input", {
      method: "POST",
      body: JSON.stringify({ text }),
    });
  },

  maiaPlay(payload: { fen: string; elo: number; temperature?: number }): Promise<MaiaPlayResponse> {
    return requestJson<MaiaPlayResponse>("/api/maia/play", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  askCoach(payload: {
    fen: string;
    moves_uci: string[];
    mode: CoachMode;
    elo: number;
    user_rating: number;
    skill_tier: SkillTier;
    question?: string;
    candidate_move_uci?: string;
    expected_move_uci?: string;
    history?: Array<{ role: string; content: string }>;
  }): Promise<CoachResponse> {
    return requestJson<CoachResponse>("/api/coach/ask", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  architectChat(payload: {
    message: string;
    side: Side;
    repertoire_id?: number | null;
    history?: Array<{ role: string; content: string }>;
    user_rating: number;
    skill_tier: SkillTier;
    maia_elo: number;
  }): Promise<ArchitectChatResponse> {
    return requestJson<ArchitectChatResponse>("/api/architect/chat", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  generateChapters(payload: {
    repertoire_id?: number | null;
    repertoire_name?: string | null;
    side: Side;
    elo: number;
    user_rating: number;
    skill_tier: SkillTier;
    chapters: GenerateChapterSpec[];
  }): Promise<GenerateChaptersResponse> {
    return requestJson<GenerateChaptersResponse>("/api/architect/generate-chapters", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  listRepertoires(): Promise<Repertoire[]> {
    return requestJson<Repertoire[]>("/api/repertoires");
  },

  createRepertoire(name: string, side: Side): Promise<Repertoire> {
    return requestJson<Repertoire>("/api/repertoires", {
      method: "POST",
      body: JSON.stringify({ name, side }),
    });
  },

  deleteRepertoire(repertoireId: number): Promise<{ deleted: boolean }> {
    return requestJson<{ deleted: boolean }>(`/api/repertoires/${repertoireId}`, {
      method: "DELETE",
    });
  },

  listChapters(repertoireId: number): Promise<RepertoireChapter[]> {
    return requestJson<RepertoireChapter[]>(`/api/repertoires/${repertoireId}/chapters`);
  },

  createChapter(
    repertoireId: number,
    payload: { title: string; subtitle?: string; theme?: string },
  ): Promise<RepertoireChapter> {
    return requestJson<RepertoireChapter>(`/api/repertoires/${repertoireId}/chapters`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  updateChapter(
    chapterId: number,
    payload: { title?: string; subtitle?: string; theme?: string },
  ): Promise<RepertoireChapter> {
    return requestJson<RepertoireChapter>(`/api/repertoires/chapters/${chapterId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },

  reorderChapter(chapterId: number, newOrder: number): Promise<RepertoireChapter[]> {
    return requestJson<RepertoireChapter[]>(`/api/repertoires/chapters/${chapterId}/reorder`, {
      method: "POST",
      body: JSON.stringify({ new_order: newOrder }),
    });
  },

  deleteChapter(chapterId: number): Promise<{ deleted: boolean }> {
    return requestJson<{ deleted: boolean }>(`/api/repertoires/chapters/${chapterId}`, {
      method: "DELETE",
    });
  },

  getRepertoireTree(repertoireId: number, chapterId?: number | null): Promise<RepertoireNode[]> {
    const qs = chapterId != null ? `?chapter_id=${chapterId}` : "";
    return requestJson<RepertoireNode[]>(`/api/repertoires/${repertoireId}/tree${qs}`);
  },

  saveLine(
    repertoireId: number,
    payload: {
      moves_uci: string[];
      comment_title?: string;
      comment_body?: string;
      arrows?: BoardArrow[];
      highlights?: string[];
      start_fen?: string | null;
      chapter_id?: number | null;
    },
  ): Promise<RepertoireNode> {
    return requestJson<RepertoireNode>(`/api/repertoires/${repertoireId}/save-line`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  updateNode(
    nodeId: number,
    payload: { comment_title?: string; comment_body?: string },
  ): Promise<RepertoireNode> {
    return requestJson<RepertoireNode>(`/api/repertoires/nodes/${nodeId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },

  reorderNode(nodeId: number, newPriority: number): Promise<RepertoireNode[]> {
    return requestJson<RepertoireNode[]>(`/api/repertoires/nodes/${nodeId}/reorder`, {
      method: "POST",
      body: JSON.stringify({ new_priority: newPriority }),
    });
  },

  deleteNode(nodeId: number): Promise<{ deleted: boolean }> {
    return requestJson<{ deleted: boolean }>(`/api/repertoires/nodes/${nodeId}`, {
      method: "DELETE",
    });
  },

  exportPgn(repertoireId: number, chapterId?: number | null): Promise<{ pgn: string }> {
    const qs = chapterId != null ? `?chapter_id=${chapterId}` : "";
    return requestJson<{ pgn: string }>(`/api/repertoires/${repertoireId}/export-pgn${qs}`);
  },

  importPgn(
    repertoireId: number,
    pgn: string,
    chapterId?: number | null,
  ): Promise<{ added_nodes: number }> {
    return requestJson<{ added_nodes: number }>(`/api/repertoires/${repertoireId}/import-pgn`, {
      method: "POST",
      body: JSON.stringify({ pgn, chapter_id: chapterId ?? null }),
    });
  },

  nextDrill(repertoireId?: number | null, chapterId?: number | null): Promise<DrillSessionLine | null> {
    return requestJson<DrillSessionLine | null>("/api/drill/next", {
      method: "POST",
      body: JSON.stringify({
        repertoire_id: repertoireId ?? null,
        chapter_id: chapterId ?? null,
      }),
    });
  },

  submitDrillAttempt(
    nodeId: number,
    attemptedMoveUci: string,
    assisted = false,
  ): Promise<AttemptResult> {
    return requestJson<AttemptResult>("/api/drill/attempt", {
      method: "POST",
      body: JSON.stringify({
        node_id: nodeId,
        attempted_move_uci: attemptedMoveUci,
        assisted,
      }),
    });
  },
};
