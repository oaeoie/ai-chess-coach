from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field

from app.coach.prompt_builder import CoachMode
from app.db.database import SkillTier


class HealthResponse(BaseModel):
    status: str
    stockfish_available: bool
    stockfish_error: str | None = None
    maia_available: bool
    maia_error: str | None = None
    gemini_configured: bool
    gemini_model: str
    default_elo: int


class AppSettingsResponse(BaseModel):
    skill_tier: SkillTier
    user_rating: int
    maia_elo: int


class UpdateSettingsRequest(BaseModel):
    skill_tier: SkillTier | None = None
    user_rating: int | None = Field(default=None, ge=600, le=2200)
    maia_elo: int | None = Field(default=None, ge=1100, le=1900)


class AnalyzePositionRequest(BaseModel):
    fen: str
    moves_uci: list[str] = Field(default_factory=list)
    elo: int = Field(default=1450, ge=1100, le=1900)
    multipv: int = Field(default=3, ge=1, le=5)
    skill_tier: SkillTier = "intermediate"


class ParseInputRequest(BaseModel):
    text: str


class ParseInputResponse(BaseModel):
    kind: Literal["pgn", "fen"]
    start_fen: str
    is_standard_start: bool
    moves_uci: list[str]
    moves_san: list[str]
    current_fen: str


class MaiaPlayRequest(BaseModel):
    fen: str
    elo: int = Field(default=1450, ge=1100, le=1900)
    temperature: float = Field(default=0.8, ge=0.1, le=2.0)


class MaiaPlayResponse(BaseModel):
    available: bool
    move_uci: str | None = None
    move_san: str | None = None
    probability: float | None = None
    error: str | None = None


class CoachAskRequest(BaseModel):
    fen: str
    moves_uci: list[str] = Field(default_factory=list)
    mode: CoachMode
    elo: int = Field(default=1450, ge=1100, le=1900)
    user_rating: int = Field(default=1200, ge=600, le=2200)
    skill_tier: SkillTier = "intermediate"
    question: str | None = None
    candidate_move_uci: str | None = None
    expected_move_uci: str | None = None
    history: list[dict[str, str]] = Field(default_factory=list)


class CreateRepertoireRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    side: Literal["white", "black"]


class CreateChapterRequest(BaseModel):
    title: str = Field(min_length=1, max_length=140)
    subtitle: str = ""
    theme: str = ""


class UpdateChapterRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=140)
    subtitle: str | None = None
    theme: str | None = None


class ReorderChapterRequest(BaseModel):
    new_order: int = Field(ge=0)


class SaveLineRequest(BaseModel):
    moves_uci: list[str] = Field(min_length=1)
    comment_title: str = ""
    comment_body: str = ""
    arrows: list[dict[str, Any]] | None = None
    highlights: list[str] | None = None
    start_fen: str | None = None
    chapter_id: int | None = None


class UpdateNodeRequest(BaseModel):
    comment_title: str | None = None
    comment_body: str | None = None
    arrows: list[dict[str, Any]] | None = None
    highlights: list[str] | None = None


class ReorderNodeRequest(BaseModel):
    new_priority: int = Field(ge=0)


class ImportPgnRequest(BaseModel):
    pgn: str
    chapter_id: int | None = None


class DrillNextRequest(BaseModel):
    repertoire_id: int | None = None
    chapter_id: int | None = None


class DrillAttemptRequest(BaseModel):
    node_id: int
    attempted_move_uci: str
    assisted: bool = False


class ArchitectChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    side: Literal["white", "black"] = "white"
    repertoire_id: int | None = None
    history: list[dict[str, str]] = Field(default_factory=list)
    user_rating: int = Field(default=1200, ge=600, le=2200)
    skill_tier: SkillTier = "intermediate"
    maia_elo: int = Field(default=1450, ge=1100, le=1900)


class GenerateChapterSpec(BaseModel):
    title: str = Field(min_length=1, max_length=140)
    subtitle: str = ""
    theme: str = ""
    seed_moves_san: list[str] = Field(min_length=1)
    target_plies: int = Field(default=10, ge=4, le=16)


class GenerateChaptersRequest(BaseModel):
    repertoire_id: int | None = None
    repertoire_name: str | None = Field(default=None, max_length=120)
    side: Literal["white", "black"] = "white"
    elo: int = Field(default=1450, ge=1100, le=1900)
    user_rating: int = Field(default=1200, ge=600, le=2200)
    skill_tier: SkillTier = "intermediate"
    chapters: list[GenerateChapterSpec] = Field(min_length=1, max_length=8)
