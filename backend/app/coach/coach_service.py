from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.chess_core.analysis_service import AnalysisService
from app.coach.dossier import build_dossier
from app.coach.gemini_provider import CoachUnavailableError, LLMProvider
from app.coach.prompt_builder import CoachMode, build_system_prompt, build_user_prompt
from app.db.database import SkillTier


_VALID_SQUARE_RE = re.compile(r"^[a-h][1-8]$")
_VALID_ARROW_COLORS = {"green", "blue", "red", "amber"}


class BoardArrow(BaseModel):
    from_sq: str
    to_sq: str
    color: Literal["green", "blue", "red", "amber"] = "green"


class _LLMArrowSchema(BaseModel):
    from_sq: str = Field(description="출발 칸 (a1~h8)")
    to_sq: str = Field(description="도착 칸 (a1~h8)")
    color: str = Field(default="green", description="화살표 색상: green, blue, red, amber 중 하나")


class _LLMAnswerSchema(BaseModel):
    markdown_ko: str = Field(description="체스 책 스타일의 한국어 해설 마크다운")
    summary_title: str | None = Field(default=None, description="20자 이내 핵심 아이디어 제목")
    summary_body: str | None = Field(default=None, description="레퍼토리 노트에 저장할 2~3줄 요약")
    arrows: list[_LLMArrowSchema] = Field(default_factory=list, description="보드 화살표 목록")
    highlights: list[str] = Field(default_factory=list, description="강조할 핵심 칸 목록 (a1~h8)")


class CoachResponse(BaseModel):
    mode: CoachMode
    markdown_ko: str
    summary_title: str | None = None
    summary_body: str | None = None
    arrows: list[BoardArrow] = []
    highlights: list[str] = []
    evaluated_candidate_san: str | None = None


def sanitize_annotations(
    raw_arrows: list[dict[str, Any] | _LLMArrowSchema] | None,
    raw_highlights: list[str] | None,
) -> tuple[list[BoardArrow], list[str]]:
    clean_arrows: list[BoardArrow] = []
    seen_arrows: set[tuple[str, str]] = set()
    for item in raw_arrows or []:
        if isinstance(item, _LLMArrowSchema):
            from_sq = item.from_sq.strip().lower()
            to_sq = item.to_sq.strip().lower()
            raw_color = item.color.strip().lower()
        elif isinstance(item, dict):
            from_sq = str(item.get("from_sq", "")).strip().lower()
            to_sq = str(item.get("to_sq", "")).strip().lower()
            raw_color = str(item.get("color", "green")).strip().lower()
        else:
            continue
        if not _VALID_SQUARE_RE.match(from_sq) or not _VALID_SQUARE_RE.match(to_sq):
            continue
        if from_sq == to_sq or (from_sq, to_sq) in seen_arrows:
            continue
        color = raw_color if raw_color in _VALID_ARROW_COLORS else "green"
        clean_arrows.append(BoardArrow(from_sq=from_sq, to_sq=to_sq, color=color))  # type: ignore[arg-type]
        seen_arrows.add((from_sq, to_sq))

    clean_highlights: list[str] = []
    seen_sq: set[str] = set()
    for sq in raw_highlights or []:
        s = str(sq).strip().lower()
        if _VALID_SQUARE_RE.match(s) and s not in seen_sq:
            clean_highlights.append(s)
            seen_sq.add(s)

    return clean_arrows[:5], clean_highlights[:6]


class CoachService:
    def __init__(
        self,
        analysis_service: AnalysisService,
        stockfish: Any,
        provider: LLMProvider | None,
    ) -> None:
        self.analysis_service = analysis_service
        self.stockfish = stockfish
        self.provider = provider

    def ask(
        self,
        fen: str,
        moves_uci: list[str],
        mode: CoachMode,
        elo: int = 1450,
        user_rating: int = 1200,
        skill_tier: SkillTier = "intermediate",
        question: str | None = None,
        candidate_move_uci: str | None = None,
        expected_move_uci: str | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> CoachResponse:
        if self.provider is None:
            raise CoachUnavailableError(
                "Gemini API 키가 설정되지 않았습니다. 프로젝트 루트의 .env 파일에 GEMINI_API_KEY를 입력한 뒤 앱을 다시 시작해 주세요."
            )

        dossier = build_dossier(
            fen=fen,
            moves_uci=moves_uci,
            analysis_service=self.analysis_service,
            stockfish=self.stockfish,
            elo=elo,
            skill_tier=skill_tier,
            mode=mode,
            question=question,
            candidate_move_uci=candidate_move_uci,
            expected_move_uci=expected_move_uci,
        )
        system_prompt = build_system_prompt(user_rating=user_rating, skill_tier=skill_tier)
        user_prompt = build_user_prompt(dossier=dossier, mode=mode, question=question, history=history)

        raw_answer = self.provider.generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema=_LLMAnswerSchema,
        )
        arrows, highlights = sanitize_annotations(raw_answer.arrows, raw_answer.highlights)

        return CoachResponse(
            mode=mode,
            markdown_ko=raw_answer.markdown_ko.strip(),
            summary_title=(raw_answer.summary_title or "").strip() or None,
            summary_body=(raw_answer.summary_body or "").strip() or None,
            arrows=arrows,
            highlights=highlights,
            evaluated_candidate_san=dossier.evaluated_candidate.move_san if dossier.evaluated_candidate else None,
        )
