import chess
import pytest

from app.chess_core.analysis_service import AnalysisService
from app.chess_core.maia_worker import MaiaAnalysis, MaiaPrediction
from app.chess_core.stockfish_worker import EngineLine, StockfishAnalysis
from app.coach.coach_service import CoachService, CoachUnavailableError, sanitize_annotations
from app.coach.dossier import extract_mentioned_legal_move
from app.coach.prompt_builder import build_system_prompt
from app.db.database import init_db


class _FakeStockfish:
    available = True

    def analyze(self, fen: str, multipv: int = 3, time_limit_ms: int = 400) -> StockfishAnalysis:
        board = chess.Board(fen)
        moves = list(board.legal_moves)[:multipv]
        return StockfishAnalysis(
            available=True,
            lines=[
                EngineLine(
                    rank=idx + 1,
                    move_uci=mv.uci(),
                    move_san=board.san(mv),
                    eval_cp=40 - idx * 15,
                    pv_san=[board.san(mv)],
                    pv_uci=[mv.uci()],
                )
                for idx, mv in enumerate(moves)
            ],
        )

    def evaluate_move(self, fen: str, move_uci: str, time_limit_ms: int = 400) -> EngineLine | None:
        board = chess.Board(fen)
        mv = chess.Move.from_uci(move_uci)
        if mv not in board.legal_moves:
            return None
        san = board.san(mv)
        return EngineLine(rank=1, move_uci=move_uci, move_san=san, eval_cp=-30, pv_san=[san], pv_uci=[move_uci])


class _FakeMaia:
    available = True

    def predict(self, fen: str, elo: int = 1450, top_k: int = 5) -> MaiaAnalysis:
        board = chess.Board(fen)
        first = next(iter(board.legal_moves))
        return MaiaAnalysis(
            available=True,
            elo=elo,
            win_prob_white=0.52,
            predictions=[MaiaPrediction(move_uci=first.uci(), move_san=board.san(first), probability=0.45)],
        )


class _FakeLLMProvider:
    def __init__(self, payload: dict):
        self.payload = payload
        self.last_system_prompt = ""
        self.last_user_prompt = ""

    def generate_structured(self, system_prompt: str, user_prompt: str, schema):
        self.last_system_prompt = system_prompt
        self.last_user_prompt = user_prompt
        return schema.model_validate(self.payload)


def test_extract_mentioned_legal_move_finds_san_in_korean_question():
    fen = "r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"
    move = extract_mentioned_legal_move(fen, "여기서 왜 c3 대신 Nc3를 두면 안 돼?")
    assert move is not None
    assert move.uci() in {"c2c3", "b1c3"}


def test_sanitize_annotations_strips_hallucinated_squares():
    raw_arrows = [
        {"from_sq": "c2", "to_sq": "c3", "color": "green"},
        {"from_sq": "i9", "to_sq": "c3", "color": "red"},
        {"from_sq": "d4", "to_sq": "d4", "color": "blue"},
    ]
    raw_highlights = ["d4", "z1", "e5", "Nf3"]
    arrows, highlights = sanitize_annotations(raw_arrows, raw_highlights)
    assert len(arrows) == 1
    assert arrows[0].from_sq == "c2" and arrows[0].to_sq == "c3"
    assert highlights == ["d4", "e5"]


def test_system_prompt_adapts_depth_to_skill_tier_and_rating():
    p_beg = build_system_prompt(user_rating=850, skill_tier="beginner")
    p_int = build_system_prompt(user_rating=1200, skill_tier="intermediate")
    p_adv = build_system_prompt(user_rating=1800, skill_tier="advanced")
    assert "850" in p_beg and "초보" in p_beg
    assert "1200" in p_int and "중수" in p_int
    assert "1800" in p_adv and "고수" in p_adv
    assert p_beg != p_int != p_adv


def test_coach_service_handles_missing_api_key_and_sanitizes_output(tmp_db_path):
    init_db(tmp_db_path)
    sf = _FakeStockfish()
    maia = _FakeMaia()
    analysis = AnalysisService(tmp_db_path, sf, maia, lichess_enabled=False)

    # 1. Missing provider raises CoachUnavailableError with Korean message
    svc_offline = CoachService(analysis_service=analysis, stockfish=sf, provider=None)
    with pytest.raises(CoachUnavailableError, match="GEMINI_API_KEY"):
        svc_offline.ask(fen=chess.STARTING_FEN, moves_uci=[], mode="plan")

    # 2. Valid provider returns sanitized arrows & grounded dossier including mentioned move
    fake_llm = _FakeLLMProvider(
        {
            "markdown_ko": "5.c3는 d4 중앙 돌파를 준비하는 핵심 수입니다.",
            "summary_title": "c3-d4 중앙 돌파",
            "summary_body": "c3로 d4를 준비하고 비숍의 b3 퇴로를 확보합니다.",
            "arrows": [
                {"from_sq": "c2", "to_sq": "c3", "color": "green"},
                {"from_sq": "z9", "to_sq": "e4", "color": "red"},
            ],
            "highlights": ["d4", "bad_sq"],
        }
    )
    svc = CoachService(analysis_service=analysis, stockfish=sf, provider=fake_llm)
    fen = "r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"
    resp = svc.ask(
        fen=fen,
        moves_uci=["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5"],
        mode="chat",
        elo=1450,
        user_rating=1200,
        skill_tier="intermediate",
        question="여기서 왜 Nc3보다 c3가 좋아?",
    )
    assert resp.mode == "chat"
    assert len(resp.arrows) == 1 and resp.arrows[0].to_sq == "c3"
    assert resp.highlights == ["d4"]
    assert resp.evaluated_candidate_san in {"Nc3", "c3"}
    assert "1200" in fake_llm.last_system_prompt


def test_llm_answer_schema_has_typed_arrow_properties():
    from app.coach.coach_service import _LLMAnswerSchema

    schema = _LLMAnswerSchema.model_json_schema()
    defs = schema.get("$defs", {})
    arrow_def = defs.get("_LLMArrowSchema", {})
    assert {"from_sq", "to_sq", "color"}.issubset(arrow_def.get("properties", {}).keys())


def test_gemini_provider_calls_interactions_api_with_schema(monkeypatch):
    from types import SimpleNamespace
    import google.genai as genai
    from app.coach.coach_service import _LLMAnswerSchema
    from app.coach.gemini_provider import GeminiProvider

    captured = {}

    class _FakeInteractions:
        def create(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(
                output_text='{"markdown_ko":"테스트","summary_title":null,"summary_body":null,"arrows":[{"from_sq":"e2","to_sq":"e4","color":"green"}],"highlights":["e4"]}'
            )

    class _FakeClient:
        def __init__(self, api_key: str):
            captured["api_key"] = api_key
            self.interactions = _FakeInteractions()

    monkeypatch.setattr(genai, "Client", _FakeClient)
    provider = GeminiProvider(api_key="my-key", model="gemini-helium")
    out = provider.generate_structured("SYS", "USER", _LLMAnswerSchema)
    assert captured["api_key"] == "my-key"
    assert captured["model"] == "gemini-helium"
    assert captured["system_instruction"] == "SYS"
    assert captured["store"] is False
    assert captured["response_format"]["mime_type"] == "application/json"
    assert out.markdown_ko == "테스트" and len(out.arrows) == 1
