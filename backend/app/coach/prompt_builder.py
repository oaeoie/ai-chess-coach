from __future__ import annotations

import json
from typing import Literal

from app.coach.dossier import PositionDossier
from app.db.database import SkillTier


CoachMode = Literal["plan", "compare", "tactics", "summary", "chat", "drill_mistake"]

_TIER_GUIDANCE: dict[SkillTier, str] = {
    "beginner": (
        "대상 수준: 초보 (체스닷컴 약 {rating}점대).\n"
        "- 어려운 전문 용어(프로필락시스, 마이너리티 어택 등)를 남발하지 말고 일상적인 한국어로 풀어 설명하세요.\n"
        "- 공짜 기물(무방비 기물) 지키기, 중앙 점유, 킹 안전(캐슬링), 1~2수 단순 전술과 초보가 자주 걸리는 함정을 최우선으로 짚으세요.\n"
        "- 긴 수순 변화는 2~3수 이내로 짧고 직관적으로만 보여주세요."
    ),
    "intermediate": (
        "대상 수준: 중수 (체스닷컴 약 {rating}점대).\n"
        "- 체스 입문~중급서(체스 책)처럼 '왜 이 수가 좋은지, 이 라인의 핵심 아이디어와 중반 플랜이 무엇인지'를 중심으로 설명하세요.\n"
        "- Maia-2가 예측한 실전 응수와 사람이 속기 쉬운 함정 수(Tempting Blunder)를 우선 다루고, 폰 브레이크·기물 이상적 칸·자주 나오는 전술 패턴을 구체적인 칸 이름으로 연결하세요.\n"
        "- 그랜드마스터 전용 15수 이론이나 +0.15 같은 미세한 컴퓨터 차이에 매달리지 마세요."
    ),
    "advanced": (
        "대상 수준: 고수 (체스닷컴 약 {rating}점대).\n"
        "- 폰 구조 불균형(고립폰·더블폰·패스드폰·색상 복합체), 수순의 미묘함(Move Order), 예방수(프로필락시스), 기물 교환의 유불리를 구체적으로 분석하세요.\n"
        "- 후보수 간의 구체적인 전략적·전술적 트레이드오프와 반격 수순을 Stockfish/Maia 근거와 함께 명확히 비교하세요."
    ),
}

_MODE_INSTRUCTIONS: dict[CoachMode, str] = {
    "plan": (
        "[요청 모드: 이 포지션 플랜]\n"
        "백과 흑 각각의 핵심 전략 목표, 노려야 할 폰 브레이크, 기물의 이상적 배치(좋은 칸/나쁜 기물)를 체스 책처럼 구조화해 설명하세요."
    ),
    "compare": (
        "[요청 모드: 후보수 비교]\n"
        "도시에에 포함된 후보수(또는 Maia 최다 예측 수)와 Stockfish 최선수를 직접 비교해, "
        "'왜 A가 B보다 나은지', 'B를 두면 상대에게 어떤 구체적 반격이나 약점을 허용하는지'를 설명하세요."
    ),
    "tactics": (
        "[요청 모드: 자주 나오는 전술·함정]\n"
        "이 포지션과 오프닝 라인에서 자주 나오는 전술 패턴(핀, 포크, 무방비 기물, 약한 칸)과 "
        "Maia-2가 짚은 '사람이 속기 쉬운 함정 수(Tempting Blunder)'가 있다면 반드시 구체적으로 경고하세요."
    ),
    "summary": (
        "[요청 모드: 책 스타일 요약 만들기]\n"
        "레퍼토리 노트에 바로 저장할 수 있게 간결하고 밀도 있게 정리하세요. "
        "`summary_title`은 20자 이내 핵심 제목(예: 'c3-d4 중앙 돌파 준비'), "
        "`summary_body`는 핵심 아이디어 / 주의할 점 / 주요 응수 3줄 요약으로 채우세요."
    ),
    "chat": (
        "[요청 모드: 자유 질문]\n"
        "사용자의 질문에 도시에 근거만 바탕으로 정확하고 친절하게 답하세요. "
        "사용자가 특정 수를 물어봤다면 도시에의 `evaluated_candidate` 반격 라인을 활용해 구체적으로 설명하세요."
    ),
    "drill_mistake": (
        "[요청 모드: 드릴 오답 비교]\n"
        "사용자가 드릴에서 둔 수(`evaluated_candidate`)와 저장된 레퍼토리 수(`evaluated_expected`)를 비교해, "
        "내 수가 어떤 전략적 아이디어/전술적 이유 때문에 아쉬운지 격려하는 톤으로 명확히 설명하세요."
    ),
}


def build_system_prompt(user_rating: int = 1200, skill_tier: SkillTier = "intermediate") -> str:
    tier_text = _TIER_GUIDANCE.get(skill_tier, _TIER_GUIDANCE["intermediate"]).format(rating=user_rating)
    return (
        "당신은 한국어로 설명하는 친절하고 명쾌한 체스 책 저자 겸 개인 체스 코치입니다.\n"
        f"{tier_text}\n\n"
        "절대 규칙 (위반 금지):\n"
        "1. 반드시 제공된 Position Dossier(FEN, 합법수, 보드 사실, Stockfish 라인, Maia-2 예측, 함정 수)에 근거해서만 말하세요.\n"
        "2. 도시에의 `legal_moves_san`이나 PV 라인에 없는 불법수나 존재하지 않는 기물 배치를 절대 지어내지 마세요.\n"
        "3. '중앙을 장악하고 기물을 전개합니다' 같은 뻔한 교과서 문장만 늘어놓지 말고, 반드시 구체적 칸(예: d4, c5, f7)과 폰 구조·위협으로 설명하세요.\n"
        "4. 기보는 표준 영문 표기(SAN: Nf3, Bc4, O-O, 5.c3 등)를 그대로 사용하고, 설명 문장은 자연스러운 한국어 마크다운으로 작성하세요.\n"
        "5. 보드 시각화에 도움이 되는 핵심 화살표(`arrows`: 1~3개, from_sq/to_sq는 반드시 a1~h8 유효 칸)와 강조 칸(`highlights`: 0~4개)을 JSON 필드에 함께 채워주세요."
    )


def build_user_prompt(
    dossier: PositionDossier,
    mode: CoachMode,
    question: str | None = None,
    history: list[dict[str, str]] | None = None,
) -> str:
    compact_dossier = {
        "fen": dossier.fen,
        "opening": f"{dossier.opening_eco} {dossier.opening_name_ko} ({dossier.opening_name_en})"
        if dossier.opening_name_ko
        else "미분류 / 중반 포지션",
        "moves_san_history": dossier.moves_san_history[-16:],
        "turn": dossier.board_facts.turn,
        "in_check": dossier.board_facts.in_check,
        "castling_rights": dossier.board_facts.castling_rights,
        "pinned_pieces": dossier.board_facts.pinned_pieces,
        "hanging_pieces": dossier.board_facts.hanging_pieces,
        "open_files": dossier.board_facts.open_files,
        "half_open_files": dossier.board_facts.half_open_files,
        "pawn_structure": dossier.board_facts.pawn_structure,
        "center_control": dossier.board_facts.center_control,
        "legal_moves_san": dossier.board_facts.legal_moves_san,
        "stockfish_top_lines": [line.model_dump() for line in dossier.analysis.stockfish.lines],
        "maia_human_predictions": {
            "elo": dossier.analysis.maia.elo,
            "available": dossier.analysis.maia.available,
            "predictions": [p.model_dump() for p in dossier.analysis.maia.predictions],
        },
        "tempting_blunders": [b.model_dump() for b in dossier.analysis.tempting_blunders],
        "lichess_club_stats": [s.model_dump() for s in dossier.analysis.lichess_stats[:4]],
        "evaluated_candidate": dossier.evaluated_candidate.model_dump() if dossier.evaluated_candidate else None,
        "evaluated_expected": dossier.evaluated_expected.model_dump() if dossier.evaluated_expected else None,
    }

    parts = [
        _MODE_INSTRUCTIONS[mode],
        "\n--- Position Dossier (검증된 사실) ---",
        json.dumps(compact_dossier, ensure_ascii=False, indent=2),
    ]
    if history:
        recent = history[-6:]
        parts.append("\n--- 이전 대화 ---")
        for msg in recent:
            role = "사용자" if msg.get("role") == "user" else "코치"
            parts.append(f"{role}: {msg.get('content', '')}")
    if question:
        parts.append(f"\n--- 사용자 질문 ---\n{question}")

    return "\n".join(parts)
