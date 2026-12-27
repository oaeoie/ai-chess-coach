from __future__ import annotations

from typing import TypeVar

from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.chess_core.maia_worker import MaiaAnalysis, MaiaPrediction
from app.chess_core.stockfish_worker import EngineLine, StockfishAnalysis
from app.coach.architect_service import (
    ArchitectService,
    GenerateChapterInput,
    _LLMArchitectChatSchema,
    _LLMChapterAnnotationsSchema,
)
from app.config import Settings
from app.db.database import init_db
from app.db.repertoire_repo import RepertoireRepository
from app.main import create_app
import chess

T = TypeVar("T", bound=BaseModel)


class _FakeStockfish:
    available = True
    error = None

    def analyze(self, fen: str, multipv: int = 3, time_limit_ms: int = 400) -> StockfishAnalysis:
        board = chess.Board(fen)
        lines: list[EngineLine] = []
        for idx, mv in enumerate(list(board.legal_moves)[:multipv], start=1):
            san = board.san(mv)
            lines.append(EngineLine(rank=idx, move_uci=mv.uci(), move_san=san, eval_cp=15 - idx * 5, pv_san=[san], pv_uci=[mv.uci()]))
        return StockfishAnalysis(available=True, lines=lines)

    def close(self) -> None:
        pass


class _FakeMaia:
    available = True
    error = None

    def predict(self, fen: str, elo: int = 1450, top_k: int = 5) -> MaiaAnalysis:
        board = chess.Board(fen)
        preds: list[MaiaPrediction] = []
        legal = list(board.legal_moves)[:2]
        probs = [0.62, 0.24]
        for mv, p in zip(legal, probs):
            preds.append(MaiaPrediction(move_uci=mv.uci(), move_san=board.san(mv), probability=p))
        return MaiaAnalysis(available=True, elo=elo, predictions=preds)


class _FakeArchitectLLM:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def generate_structured(self, system_prompt: str, user_prompt: str, schema: type[T]) -> T:
        self.calls.append(schema.__name__)
        if schema is _LLMArchitectChatSchema:
            return schema.model_validate(
                {
                    "reply_markdown_ko": "이탈리안 게임은 1200대에서 매우 실전적입니다. 아래 챕터 구성을 확인해 주세요!",
                    "suggested_choices": ["공격적으로 프라이드 리버 포함", "안정적인 주오코 피아니시모 위주"],
                    "blueprint": {
                        "repertoire_name": "백 이탈리안 레퍼토리",
                        "side": "white",
                        "chapters": [
                            {
                                "title": "Ch.1 지우코 피아노 (3...Bc5)",
                                "subtitle": "c3-d4로 중앙을 장악하는 핵심 플랜",
                                "theme": "italian_bc5",
                                "seed_moves_san": ["1.e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "BADMOVE99"],
                                "target_plies": 8,
                                "expected_frequency_note": "",
                            },
                            {
                                "title": "Ch.2 투 나이츠 (3...Nf6)",
                                "subtitle": "e4 압박에 대한 4.d3 / 4.Ng5 대응",
                                "theme": "italian_nf6",
                                "seed_moves_san": ["e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6"],
                                "target_plies": 8,
                                "expected_frequency_note": "실전 약 35%",
                            },
                            {
                                "title": "완전히 잘못된 챕터",
                                "subtitle": "필터링되어야 함",
                                "theme": "invalid",
                                "seed_moves_san": ["Zz9", "Ke9"],
                                "target_plies": 8,
                                "expected_frequency_note": "",
                            },
                        ],
                    },
                }
            )
        if schema is _LLMChapterAnnotationsSchema:
            return schema.model_validate(
                {
                    "chapter_summary": "중앙 장악과 f7 압박을 중심으로 전개합니다.",
                    "annotations": [
                        {
                            "line_index": 0,
                            "ply": 5,
                            "comment_title": "이탈리안 비숍 전개",
                            "comment_body": "Bc4로 f7 약점을 겨냥하며 빠른 캐슬링을 준비합니다.",
                            "arrows": [
                                {"from_sq": "c4", "to_sq": "f7", "color": "green"},
                                {"from_sq": "z9", "to_sq": "f7", "color": "red"},
                            ],
                            "highlights": ["f7", "invalid_sq"],
                        },
                        {
                            "line_index": 99,
                            "ply": 99,
                            "comment_title": "존재하지 않는 노드",
                            "comment_body": "무시되어야 함",
                            "arrows": [],
                            "highlights": [],
                        },
                    ],
                }
            )
        raise AssertionError(f"Unexpected schema: {schema}")


def test_architect_schemas_have_no_untyped_object_fields():
    for schema_cls in (_LLMArchitectChatSchema, _LLMChapterAnnotationsSchema):
        json_schema = schema_cls.model_json_schema()
        defs = json_schema.get("$defs", {})
        for def_name, def_body in defs.items():
            assert def_body.get("properties"), f"{def_name} must declare explicit typed properties"


def test_architect_chat_validates_blueprint_and_drops_invalid_chapters(tmp_db_path):
    init_db(tmp_db_path)
    repo = RepertoireRepository(tmp_db_path)
    llm = _FakeArchitectLLM()
    service = ArchitectService(repo=repo, stockfish=_FakeStockfish(), maia=_FakeMaia(), provider=llm)

    resp = service.chat(
        message="백으로 이탈리안 레퍼토리 짜고 싶어",
        side="white",
        user_rating=1200,
        skill_tier="intermediate",
        maia_elo=1450,
    )
    assert "이탈리안" in resp.reply_markdown_ko
    assert len(resp.suggested_choices) == 2
    assert resp.blueprint is not None
    # Invalid 3rd chapter dropped; 1st chapter trimmed before BADMOVE99
    assert len(resp.blueprint.chapters) == 2
    assert resp.blueprint.chapters[0].seed_moves_san == ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"]
    assert resp.blueprint.chapters[0].seed_moves_uci == ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5"]
    assert resp.blueprint.chapters[1].seed_moves_san == ["e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6"]


def test_architect_generate_chapters_saves_verified_annotated_chapters_and_api_loop(tmp_path):
    db_path = tmp_path / "architect_api.db"
    settings = Settings(
        project_root=tmp_path,
        db_path=db_path,
        gemini_api_key="fake-key",
        gemini_model="gemini-helium",
        stockfish_path=None,
        maia_device="cpu",
        maia_default_elo=1450,
        lichess_stats_enabled=False,
    )
    app = create_app(
        settings=settings,
        stockfish=_FakeStockfish(),
        maia=_FakeMaia(),
        llm_provider=_FakeArchitectLLM(),
        static_dir=tmp_path / "no_static",
    )
    with TestClient(app) as client:
        # 1. Chat with Architect -> receive blueprint
        chat_res = client.post(
            "/api/architect/chat",
            json={
                "message": "백으로 이탈리안 레퍼토리 설계해줘",
                "side": "white",
                "user_rating": 1200,
                "skill_tier": "intermediate",
                "maia_elo": 1450,
            },
        )
        assert chat_res.status_code == 200
        bp = chat_res.json()["blueprint"]
        assert bp is not None and len(bp["chapters"]) == 2

        # 2. Generate chapters from approved blueprint
        gen_res = client.post(
            "/api/architect/generate-chapters",
            json={
                "repertoire_name": bp["repertoire_name"],
                "side": bp["side"],
                "elo": 1450,
                "user_rating": 1200,
                "skill_tier": "intermediate",
                "chapters": [
                    {
                        "title": ch["title"],
                        "subtitle": ch["subtitle"],
                        "theme": ch["theme"],
                        "seed_moves_san": ch["seed_moves_san"],
                        "target_plies": ch["target_plies"],
                    }
                    for ch in bp["chapters"]
                ],
            },
        )
        assert gen_res.status_code == 200
        gen_data = gen_res.json()
        rep_id = gen_data["repertoire"]["id"]
        assert len(gen_data["chapters"]) == 2
        ch1_id = gen_data["chapters"][0]["chapter"]["id"]
        ch2_id = gen_data["chapters"][1]["chapter"]["id"]
        assert gen_data["chapters"][0]["nodes_annotated"] >= 1

        # 3. Verify chapters list + chapter-scoped tree + sanitized annotations
        ch_list = client.get(f"/api/repertoires/{rep_id}/chapters").json()
        assert len(ch_list) == 2

        tree1 = client.get(f"/api/repertoires/{rep_id}/tree", params={"chapter_id": ch1_id}).json()
        assert len(tree1) == 1
        # Walk to ply 5 (Bc4) and verify sanitized arrow/highlight
        node = tree1[0]
        while node["ply"] < 5 and node["children"]:
            node = node["children"][0]
        assert node["move_san"] == "Bc4"
        assert node["comment_title"] == "이탈리안 비숍 전개"
        assert node["arrows"] == [{"from_sq": "c4", "to_sq": "f7", "color": "green"}]
        assert node["highlights"] == ["f7"]

        # 4. Verify chapter-scoped drill works directly on Chapter 2
        drill_res = client.post("/api/drill/next", json={"repertoire_id": rep_id, "chapter_id": ch2_id})
        assert drill_res.status_code == 200
        drill_data = drill_res.json()
        assert drill_data["chapter_id"] == ch2_id
        assert drill_data["chapter_title"] == "Ch.2 투 나이츠 (3...Nf6)"

        # 5. Regression: whitespace-only chapter title fails cleanly with 400 and creates NO orphan repertoire
        reps_before = len(client.get("/api/repertoires").json())
        bad_gen = client.post(
            "/api/architect/generate-chapters",
            json={
                "repertoire_name": "고아 레퍼토리 방지 테스트",
                "side": "white",
                "chapters": [
                    {"title": "정상 챕터", "seed_moves_san": ["e4", "e5"], "target_plies": 6},
                    {"title": "   ", "seed_moves_san": ["e4", "c5"], "target_plies": 6},
                ],
            },
        )
        assert bad_gen.status_code == 400
        assert len(client.get("/api/repertoires").json()) == reps_before


def test_architect_chat_clamps_short_target_plies_and_long_titles(tmp_db_path):
    init_db(tmp_db_path)
    repo = RepertoireRepository(tmp_db_path)

    class _EdgeLLM:
        def generate_structured(self, system_prompt: str, user_prompt: str, schema: type[T]) -> T:
            return schema.model_validate(
                {
                    "reply_markdown_ko": "경계값 테스트",
                    "suggested_choices": [],
                    "blueprint": {
                        "repertoire_name": "X" * 200,
                        "side": "white",
                        "chapters": [
                            {
                                "title": "T" * 200,
                                "subtitle": "",
                                "theme": "edge",
                                "seed_moves_san": ["e4", "e5"],
                                "target_plies": 1,
                                "expected_frequency_note": "",
                            }
                        ],
                    },
                }
            )

    service = ArchitectService(repo=repo, stockfish=_FakeStockfish(), maia=_FakeMaia(), provider=_EdgeLLM())
    resp = service.chat(message="경계값", side="white")
    assert resp.blueprint is not None
    assert len(resp.blueprint.repertoire_name) <= 120
    assert len(resp.blueprint.chapters[0].title) <= 140
    assert 4 <= resp.blueprint.chapters[0].target_plies <= 16
