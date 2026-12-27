from __future__ import annotations

import json
from typing import Any, Literal

import chess
from pydantic import BaseModel, Field

from app.chess_core.board_facts import extract_board_facts
from app.chess_core.eco_openings import match_opening, search_openings
from app.coach.chapter_builder import ExpandedLine, expand_chapter_lines, validate_seed_moves
from app.coach.coach_service import _LLMArrowSchema, sanitize_annotations
from app.coach.gemini_provider import CoachUnavailableError, LLMProvider
from app.db.database import SkillTier
from app.db.repertoire_repo import Repertoire, RepertoireChapter, RepertoireNode, RepertoireRepository


TIER_DEFAULT_PLIES: dict[SkillTier, int] = {
    "beginner": 8,
    "intermediate": 10,
    "advanced": 12,
}

TIER_TONE_KO: dict[SkillTier, str] = {
    "beginner": "초보 수준 (쉬운 용어, 기본 전개·안전·기물 지키기 위주, 짧고 실전적인 라인 4~5수)",
    "intermediate": "중수 수준 (핵심 전략 플랜, 폰 브레이크, 자주 나오는 전술·함정 중심, 5~6수)",
    "advanced": "고수 수준 (깊은 포지셔널 아이디어, 수순 트릭, 사이드라인 대응 포함, 6~7수)",
}


class _LLMBlueprintChapterSchema(BaseModel):
    title: str = Field(description="챕터 제목 (예: Ch.1 지우코 피아노 3...Bc5 대응)")
    subtitle: str = Field(default="", description="한 줄 핵심 요약")
    theme: str = Field(default="", description="짧은 영문 테마 슬러그 (예: italian_bc5)")
    seed_moves_san: list[str] = Field(
        description="반드시 1수(초기 보드)부터 시작하는 합법 표준 SAN 수순 배열 (예: ['e4', 'e5', 'Nf3', 'Nc6', 'Bc4', 'Bc5'])"
    )
    target_plies: int = Field(default=10, description="확장할 목표 반수(ply, 6~14)")
    expected_frequency_note: str = Field(default="", description="해당 레이팅대 실전 출현 빈도/특징 메모")


class _LLMBlueprintSchema(BaseModel):
    repertoire_name: str = Field(description="레퍼토리(연구) 이름 (예: 백 이탈리안 레퍼토리)")
    side: Literal["white", "black"] = Field(description="사용자 진영: white 또는 black")
    chapters: list[_LLMBlueprintChapterSchema] = Field(
        description="추천 챕터 목록 (3~5개 권장, 각 챕터는 1수부터 시작하는 합법 수순 포함)"
    )


class _LLMArchitectChatSchema(BaseModel):
    reply_markdown_ko: str = Field(description="체스 코치의 한국어 대화 응답 마크다운")
    suggested_choices: list[str] = Field(
        default_factory=list,
        description="사용자가 원클릭으로 이어갈 수 있는 짧은 후속 선택지 2~4개",
    )
    blueprint: _LLMBlueprintSchema | None = Field(
        default=None,
        description="오프닝 방향이 정해졌거나 사용자가 레퍼토리 구성을 요청했을 때 제안할 챕터 설계안 (아직 탐색 초기라면 null 가능)",
    )


class _LLMNodeAnnotationSchema(BaseModel):
    line_index: int = Field(description="주석을 달 라인 인덱스 (0=메인라인, 1+=사이드라인)")
    ply: int = Field(description="해당 라인에서 주석을 달 1-based ply 번호")
    comment_title: str = Field(description="24자 이내 핵심 아이디어 제목")
    comment_body: str = Field(description="체스 책 스타일 한국어 해설 (2~4문장, 왜 이 수가 좋은지·전략/전술 아이디어)")
    arrows: list[_LLMArrowSchema] = Field(default_factory=list, description="보드 화살표 (최대 3개)")
    highlights: list[str] = Field(default_factory=list, description="강조 칸 목록 a1~h8 (최대 4개)")


class _LLMChapterAnnotationsSchema(BaseModel):
    chapter_summary: str = Field(default="", description="챕터 한 줄 요약")
    annotations: list[_LLMNodeAnnotationSchema] = Field(
        default_factory=list,
        description="핵심 수들에 대한 체스 책 주석 목록 (챕터당 3~6개 권장)",
    )


class BlueprintChapter(BaseModel):
    title: str
    subtitle: str = ""
    theme: str = ""
    seed_moves_san: list[str]
    seed_moves_uci: list[str]
    target_plies: int = 10
    expected_frequency_note: str = ""


class ChapterBlueprint(BaseModel):
    repertoire_name: str
    side: Literal["white", "black"]
    chapters: list[BlueprintChapter]


class ArchitectChatResponse(BaseModel):
    reply_markdown_ko: str
    suggested_choices: list[str] = []
    blueprint: ChapterBlueprint | None = None


class GenerateChapterInput(BaseModel):
    title: str = Field(min_length=1, max_length=140)
    subtitle: str = ""
    theme: str = ""
    seed_moves_san: list[str] = Field(min_length=1)
    target_plies: int = Field(default=10, ge=4, le=16)


class GeneratedChapterResult(BaseModel):
    chapter: RepertoireChapter
    lines_saved: int
    nodes_annotated: int


class GenerateChaptersResponse(BaseModel):
    repertoire: Repertoire
    chapters: list[GeneratedChapterResult]


def _format_moves_pgn(moves_san: list[str]) -> str:
    parts: list[str] = []
    for idx, san in enumerate(moves_san):
        if idx % 2 == 0:
            parts.append(f"{idx // 2 + 1}.{san}")
        else:
            parts.append(san)
    return " ".join(parts)


def _find_node_by_path(roots: list[RepertoireNode], moves_uci: list[str]) -> RepertoireNode | None:
    current_list = roots
    found: RepertoireNode | None = None
    for uci in moves_uci:
        found = next((n for n in current_list if n.move_uci == uci), None)
        if found is None:
            return None
        current_list = found.children
    return found


def _infer_maia_frequency_note(moves_uci: list[str], side: Literal["white", "black"], maia: Any, elo: int) -> str:
    if maia is None or not getattr(maia, "available", False) or len(moves_uci) < 2:
        return ""
    # Check whether the last move is the opponent's response we are preparing against
    last_ply = len(moves_uci)
    is_opponent_last = (last_ply % 2 == 0) if side == "white" else (last_ply % 2 == 1)
    if not is_opponent_last:
        return ""
    board = chess.Board()
    for u in moves_uci[:-1]:
        board.push_uci(u)
    res = maia.predict(board.fen(), elo=elo, top_k=5)
    if not res.available:
        return ""
    target = moves_uci[-1]
    for pred in res.predictions:
        if pred.move_uci == target:
            pct = max(1, round(pred.probability * 100))
            return f"Maia {elo} 기준 약 {pct}% 출현"
    return ""


class ArchitectService:
    def __init__(
        self,
        repo: RepertoireRepository,
        stockfish: Any,
        maia: Any,
        provider: LLMProvider | None,
    ) -> None:
        self.repo = repo
        self.stockfish = stockfish
        self.maia = maia
        self.provider = provider

    def chat(
        self,
        *,
        message: str,
        side: Literal["white", "black"] = "white",
        repertoire_id: int | None = None,
        history: list[dict[str, str]] | None = None,
        user_rating: int = 1200,
        skill_tier: SkillTier = "intermediate",
        maia_elo: int = 1450,
    ) -> ArchitectChatResponse:
        if self.provider is None:
            raise CoachUnavailableError(
                "Gemini API 키가 설정되지 않았습니다. 프로젝트 루트의 .env 파일에 GEMINI_API_KEY를 입력한 뒤 앱을 다시 시작해 주세요."
            )

        default_plies = TIER_DEFAULT_PLIES.get(skill_tier, 10)
        existing_rep = self.repo.get_repertoire(repertoire_id) if repertoire_id is not None else None
        existing_chapters = self.repo.list_chapters(repertoire_id) if existing_rep is not None else []
        effective_side = existing_rep.side if existing_rep is not None else side

        # Gather ECO reference presets relevant to message or general starter catalog
        hits = search_openings(message, limit=8)
        if len(hits) < 6:
            for item in search_openings("", limit=12):
                if all(h.eco != item.eco or h.name_en != item.name_en for h in hits):
                    hits.append(item)
                if len(hits) >= 12:
                    break
        eco_ref = [
            {
                "eco": p.eco,
                "name_ko": p.name_ko,
                "moves_san": p.moves_san,
                "summary_ko": p.summary_ko,
            }
            for p in hits
        ]

        system_prompt = (
            "당신은 Lichess Study·Chessable 스타일의 친절한 한국어 체스 오프닝 레퍼토리 설계 코치입니다.\n"
            f"- 사용자 수준: Chess.com 약 {user_rating} ({TIER_TONE_KO.get(skill_tier, TIER_TONE_KO['intermediate'])}).\n"
            f"- 기본 진영: {'백(white)' if effective_side == 'white' else '흑(black)'} (사용자가 대화에서 다른 색을 명시하면 그 색을 따르세요).\n"
            "- 사용자가 어떤 오프닝을 고민하면 2~3가지 현실적인 선택지와 각 스타일 특징, 해당 레이팅대에서 자주 만나는 상대 대응을 알기 쉽게 비교해 주세요.\n"
            "- 사용자가 오프닝 방향을 말했거나 레퍼토리 챕터 구성을 원하면, `blueprint`에 3~5개의 체계적인 챕터 설계안을 제안하세요.\n"
            "- **절대 규칙**: `blueprint.chapters[*].seed_moves_san`은 반드시 1수(표준 초기 보드)부터 시작하는 정확한 영문 SAN 수순 배열이어야 합니다 (예: ['e4', 'e5', 'Nf3', 'Nc6', 'Bc4', 'Bc5']). 수 번호나 불법 수, 기호(!, ?)는 넣지 마세요.\n"
            f"- 권장 `target_plies`: 기본 {default_plies} (6~14 범위).\n"
            "- `suggested_choices`에는 사용자가 클릭 한 번으로 스타일을 좁히거나 설계안을 수정할 수 있는 짧은 한국어 버튼 문구 2~4개를 넣어 주세요.\n"
            "- 출력은 반드시 지정된 JSON 스키마만 반환하세요."
        )

        payload = {
            "user_message": message.strip(),
            "active_repertoire": (
                {
                    "name": existing_rep.name,
                    "side": existing_rep.side,
                    "existing_chapters": [c.title for c in existing_chapters],
                }
                if existing_rep is not None
                else None
            ),
            "recent_history": (history or [])[-8:],
            "eco_catalog_reference": eco_ref,
        }

        raw = self.provider.generate_structured(
            system_prompt=system_prompt,
            user_prompt=json.dumps(payload, ensure_ascii=False, indent=2),
            schema=_LLMArchitectChatSchema,
        )

        validated_blueprint: ChapterBlueprint | None = None
        if raw.blueprint is not None:
            valid_chapters: list[BlueprintChapter] = []
            bp_side: Literal["white", "black"] = raw.blueprint.side
            for ch in raw.blueprint.chapters[:8]:
                try:
                    canon_san, moves_uci = validate_seed_moves(ch.seed_moves_san)
                except ValueError:
                    continue
                clamped_plies = max(len(moves_uci), min(14, int(ch.target_plies or default_plies)))
                freq_note = ch.expected_frequency_note.strip()
                if not freq_note:
                    freq_note = _infer_maia_frequency_note(moves_uci, bp_side, self.maia, maia_elo)
                valid_chapters.append(
                    BlueprintChapter(
                        title=ch.title.strip() or f"챕터 {len(valid_chapters) + 1}",
                        subtitle=ch.subtitle.strip(),
                        theme=ch.theme.strip(),
                        seed_moves_san=canon_san,
                        seed_moves_uci=moves_uci,
                        target_plies=clamped_plies,
                        expected_frequency_note=freq_note,
                    )
                )
            if valid_chapters:
                validated_blueprint = ChapterBlueprint(
                    repertoire_name=raw.blueprint.repertoire_name.strip() or "새 오프닝 레퍼토리",
                    side=bp_side,
                    chapters=valid_chapters,
                )

        choices = [c.strip() for c in raw.suggested_choices if c and c.strip()][:4]
        return ArchitectChatResponse(
            reply_markdown_ko=raw.reply_markdown_ko.strip(),
            suggested_choices=choices,
            blueprint=validated_blueprint,
        )

    def generate_chapters(
        self,
        *,
        chapters: list[GenerateChapterInput],
        side: Literal["white", "black"],
        repertoire_id: int | None = None,
        repertoire_name: str | None = None,
        elo: int = 1450,
        user_rating: int = 1200,
        skill_tier: SkillTier = "intermediate",
    ) -> GenerateChaptersResponse:
        if self.provider is None:
            raise CoachUnavailableError(
                "Gemini API 키가 설정되지 않았습니다. 프로젝트 루트의 .env 파일에 GEMINI_API_KEY를 입력한 뒤 앱을 다시 시작해 주세요."
            )
        if not chapters:
            raise ValueError("생성할 챕터를 최소 1개 이상 선택해 주세요.")

        if repertoire_id is not None:
            existing_rep = self.repo.get_repertoire(repertoire_id)
            if existing_rep is None:
                raise ValueError(f"레퍼토리(id={repertoire_id})를 찾을 수 없습니다.")
            effective_side: Literal["white", "black"] = existing_rep.side
        else:
            effective_side = side
            if not (repertoire_name and repertoire_name.strip()):
                repertoire_name = "새 오프닝 연구"

        # Phase A + Phase B: prepare and verify ALL chapters before writing to SQLite
        prepared: list[tuple[GenerateChapterInput, list[ExpandedLine], _LLMChapterAnnotationsSchema]] = []
        for ch_input in chapters[:8]:
            _canon_san, seed_uci = validate_seed_moves(ch_input.seed_moves_san)
            expanded_lines = expand_chapter_lines(
                seed_moves_uci=seed_uci,
                side=effective_side,
                stockfish=self.stockfish,
                maia=self.maia,
                elo=elo,
                target_plies=ch_input.target_plies,
                max_sidelines=2,
            )
            annotations = self._annotate_chapter(
                ch_input=ch_input,
                side=effective_side,
                lines=expanded_lines,
                user_rating=user_rating,
                skill_tier=skill_tier,
                elo=elo,
            )
            prepared.append((ch_input, expanded_lines, annotations))

        # Persist to SQLite
        if repertoire_id is not None:
            rep = self.repo.get_repertoire(repertoire_id)
            assert rep is not None
        else:
            rep = self.repo.create_repertoire(str(repertoire_name).strip(), effective_side)

        results: list[GeneratedChapterResult] = []
        for ch_input, expanded_lines, ann_payload in prepared:
            subtitle = ch_input.subtitle.strip() or ann_payload.chapter_summary.strip()
            created_ch = self.repo.create_chapter(
                rep.id,
                title=ch_input.title.strip(),
                subtitle=subtitle,
                theme=ch_input.theme.strip(),
            )
            for line in expanded_lines:
                self.repo.save_line(rep.id, line.moves_uci, chapter_id=created_ch.id)

            tree = self.repo.get_tree(rep.id, chapter_id=created_ch.id)
            annotated_node_ids: set[int] = set()
            for ann in ann_payload.annotations:
                if ann.line_index < 0 or ann.line_index >= len(expanded_lines):
                    continue
                target_line = expanded_lines[ann.line_index]
                if ann.ply < 1 or ann.ply > len(target_line.moves_uci):
                    continue
                node = _find_node_by_path(tree, target_line.moves_uci[: ann.ply])
                if node is None:
                    continue
                clean_arrows, clean_highlights = sanitize_annotations(ann.arrows, ann.highlights)
                title = ann.comment_title.strip()[:48]
                body = ann.comment_body.strip()
                if not title and not body:
                    continue
                self.repo.update_node(
                    node.id,
                    comment_title=title,
                    comment_body=body,
                    arrows=[a.model_dump() for a in clean_arrows],
                    highlights=clean_highlights,
                )
                annotated_node_ids.add(node.id)

            refreshed_ch = self.repo.get_chapter(created_ch.id) or created_ch
            results.append(
                GeneratedChapterResult(
                    chapter=refreshed_ch,
                    lines_saved=len(expanded_lines),
                    nodes_annotated=len(annotated_node_ids),
                )
            )

        refreshed_rep = self.repo.get_repertoire(rep.id) or rep
        return GenerateChaptersResponse(repertoire=refreshed_rep, chapters=results)

    def _annotate_chapter(
        self,
        *,
        ch_input: GenerateChapterInput,
        side: Literal["white", "black"],
        lines: list[ExpandedLine],
        user_rating: int,
        skill_tier: SkillTier,
        elo: int,
    ) -> _LLMChapterAnnotationsSchema:
        assert self.provider is not None
        line_summaries: list[dict[str, Any]] = []
        for idx, line in enumerate(lines):
            opening = match_opening(line.moves_uci)
            facts = extract_board_facts(line.fen_end)
            line_summaries.append(
                {
                    "line_index": idx,
                    "kind": "메인라인" if line.is_mainline else f"사이드라인 (ply {line.branch_ply} 분기)",
                    "pgn": _format_moves_pgn(line.moves_san),
                    "moves_by_ply": [{"ply": i + 1, "san": san} for i, san in enumerate(line.moves_san)],
                    "maia_branch_probability": line.maia_prob,
                    "eval_cp_white": line.eval_cp,
                    "matched_opening": opening.name_ko if opening else None,
                    "end_board_facts": {
                        "open_files": facts.open_files,
                        "pinned_pieces": facts.pinned_pieces,
                        "hanging_pieces": facts.hanging_pieces,
                        "center_control": facts.center_control,
                    },
                }
            )

        system_prompt = (
            "당신은 체스 책 저자처럼 명쾌하게 오프닝 챕터 주석을 작성하는 한국어 체스 코치입니다.\n"
            f"- 대상 독자: Chess.com 약 {user_rating} ({TIER_TONE_KO.get(skill_tier, TIER_TONE_KO['intermediate'])}), Maia 기준 Elo {elo}.\n"
            f"- 사용자 진영: {'백(white)' if side == 'white' else '흑(black)'}.\n"
            "- 제공된 검증 수순(`lines`)에만 주석을 작성하세요. 새로운 수를 지어내지 마세요.\n"
            "- 특히 사용자의 핵심 결정 수, 상대 사이드라인에 대한 응수, 마지막 포지션의 미들게임 플랜 등 3~6개 ply에 체스 책 스타일 주석을 달아주세요.\n"
            "- `arrows`의 `from_sq`/`to_sq`와 `highlights`에는 실제 의미 있는 유효한 체스 칸(a1~h8)만 사용하세요.\n"
            "- 출력은 반드시 지정된 JSON 스키마만 반환하세요."
        )
        user_prompt = json.dumps(
            {
                "chapter_title": ch_input.title,
                "chapter_subtitle": ch_input.subtitle,
                "theme": ch_input.theme,
                "lines": line_summaries,
            },
            ensure_ascii=False,
            indent=2,
        )
        return self.provider.generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema=_LLMChapterAnnotationsSchema,
        )
