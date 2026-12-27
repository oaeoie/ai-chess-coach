export type SkillTier = "beginner" | "intermediate" | "advanced";
export type Side = "white" | "black";
export type CoachMode = "plan" | "compare" | "tactics" | "summary" | "chat" | "drill_mistake";

export interface HealthResponse {
  status: string;
  stockfish_available: boolean;
  stockfish_error?: string | null;
  maia_available: boolean;
  maia_error?: string | null;
  gemini_configured: boolean;
  gemini_model: string;
  default_elo: number;
}

export interface UpdateStatusResponse {
  current_sha?: string | null;
  latest_sha?: string | null;
  update_available: boolean;
  built_at?: string | null;
  release_url: string;
  auto_update_enabled: boolean;
}

export interface AppSettings {
  skill_tier: SkillTier;
  user_rating: number;
  maia_elo: number;
}

export interface OpeningPreset {
  eco: string;
  name_en: string;
  name_ko: string;
  moves_san: string[];
  moves_uci: string[];
  fen: string;
  summary_ko: string;
}

export interface EngineLine {
  rank: number;
  move_uci: string;
  move_san: string;
  eval_cp: number | null;
  mate_in: number | null;
  pv_san: string[];
  pv_uci: string[];
}

export interface StockfishAnalysis {
  available: boolean;
  error?: string | null;
  lines: EngineLine[];
}

export interface MaiaPrediction {
  move_uci: string;
  move_san: string;
  probability: number;
}

export interface MaiaAnalysis {
  available: boolean;
  error?: string | null;
  elo: number;
  win_prob_white?: number | null;
  predictions: MaiaPrediction[];
}

export interface TemptingBlunder {
  move_uci: string;
  move_san: string;
  maia_probability: number;
  eval_drop_cp: number;
  best_move_san: string;
  refutation_san: string[];
}

export interface OpeningStatMove {
  move_uci: string;
  move_san: string;
  games: number;
  white_win_pct: number;
  draw_pct: number;
  black_win_pct: number;
}

export interface PositionAnalysis {
  fen: string;
  opening?: OpeningPreset | null;
  stockfish: StockfishAnalysis;
  maia: MaiaAnalysis;
  tempting_blunders: TemptingBlunder[];
  lichess_stats: OpeningStatMove[];
}

export interface ParseInputResponse {
  kind: "pgn" | "fen";
  start_fen: string;
  is_standard_start: boolean;
  moves_uci: string[];
  moves_san: string[];
  current_fen: string;
}

export interface BoardArrow {
  from_sq: string;
  to_sq: string;
  color: "green" | "blue" | "red" | "amber";
}

export interface CoachResponse {
  mode: CoachMode;
  markdown_ko: string;
  summary_title?: string | null;
  summary_body?: string | null;
  arrows: BoardArrow[];
  highlights: string[];
  evaluated_candidate_san?: string | null;
}

export interface Repertoire {
  id: number;
  name: string;
  side: Side;
  created_at: string;
  updated_at: string;
  node_count: number;
  chapter_count?: number;
}

export interface RepertoireChapter {
  id: number;
  repertoire_id: number;
  title: string;
  subtitle: string;
  theme: string;
  sort_order: number;
  node_count: number;
  due_count: number;
  created_at: string;
  updated_at: string;
}

export interface RepertoireNode {
  id: number;
  repertoire_id: number;
  chapter_id?: number;
  parent_id: number | null;
  ply: number;
  move_san: string;
  move_uci: string;
  fen: string;
  normalized_fen: string;
  priority: number;
  comment_title: string;
  comment_body: string;
  arrows: BoardArrow[];
  highlights: string[];
  sm2_ease: number;
  sm2_interval_days: number;
  sm2_reps: number;
  sm2_lapses: number;
  next_due_at?: string | null;
  transposition_node_ids: number[];
  children: RepertoireNode[];
}

export interface DrillStep {
  node_id: number;
  parent_node_id: number | null;
  ply: number;
  fen_before: string;
  fen_after: string;
  expected_move_uci: string;
  expected_move_san: string;
  alternative_moves_uci: string[];
  comment_title: string;
  comment_body: string;
  opponent_auto_moves: Array<{ move_uci: string; move_san: string; fen: string }>;
}

export interface DrillSessionLine {
  repertoire_id: number;
  repertoire_name: string;
  chapter_id?: number | null;
  chapter_title?: string;
  side: Side;
  line_node_ids: number[];
  moves_uci: string[];
  steps: DrillStep[];
  due_count: number;
}

export interface AttemptResult {
  outcome: "correct" | "alternative_saved" | "wrong";
  message_ko: string;
  expected_move_san?: string | null;
  expected_move_uci?: string | null;
  hint_title: string;
  hint_body: string;
  sm2_updated: boolean;
  next_due_at?: string | null;
}

export interface MaiaPlayResponse {
  available: boolean;
  move_uci?: string | null;
  move_san?: string | null;
  probability?: number | null;
  error?: string | null;
}

export interface BlueprintChapter {
  title: string;
  subtitle: string;
  theme: string;
  seed_moves_san: string[];
  seed_moves_uci: string[];
  target_plies: number;
  expected_frequency_note: string;
}

export interface ChapterBlueprint {
  repertoire_name: string;
  side: Side;
  chapters: BlueprintChapter[];
}

export interface ArchitectChatResponse {
  reply_markdown_ko: string;
  suggested_choices: string[];
  blueprint: ChapterBlueprint | null;
}

export interface GenerateChapterSpec {
  title: string;
  subtitle: string;
  theme: string;
  seed_moves_san: string[];
  target_plies: number;
}

export interface GeneratedChapterResult {
  chapter: RepertoireChapter;
  lines_saved: number;
  nodes_annotated: number;
}

export interface GenerateChaptersResponse {
  repertoire: Repertoire;
  chapters: GeneratedChapterResult[];
}
