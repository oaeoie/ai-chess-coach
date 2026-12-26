import chess
from fastapi.testclient import TestClient

from app.chess_core.maia_worker import MaiaAnalysis, MaiaPrediction
from app.chess_core.stockfish_worker import EngineLine, StockfishAnalysis
from app.config import Settings
from app.main import create_app


class _StubStockfish:
    available = True
    error = None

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
                    eval_cp=35 - idx * 10,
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
        return EngineLine(rank=1, move_uci=move_uci, move_san=san, eval_cp=-20, pv_san=[san], pv_uci=[move_uci])

    def close(self) -> None:
        pass


class _StubMaia:
    available = True
    error = None

    def predict(self, fen: str, elo: int = 1450, top_k: int = 5) -> MaiaAnalysis:
        board = chess.Board(fen)
        first = next(iter(board.legal_moves))
        return MaiaAnalysis(
            available=True,
            elo=elo,
            win_prob_white=0.51,
            predictions=[MaiaPrediction(move_uci=first.uci(), move_san=board.san(first), probability=0.4)],
        )

    def choose_sparring_move(self, fen: str, elo: int = 1450, temperature: float = 0.8):
        return self.predict(fen, elo=elo).predictions[0]


class _StubLLM:
    def generate_structured(self, system_prompt: str, user_prompt: str, schema):
        return schema.model_validate(
            {
                "markdown_ko": "c3는 d4 중앙 돌파를 준비하는 수입니다.",
                "summary_title": "c3 중앙 준비",
                "summary_body": "d4 진출과 비숍 퇴로 확보",
                "arrows": [{"from_sq": "c2", "to_sq": "c3", "color": "green"}],
                "highlights": ["d4"],
            }
        )


def _make_client(tmp_path, with_llm=True, degraded_engines=False) -> TestClient:
    settings = Settings(
        stockfish_path=None,
        gemini_api_key="fake-key" if with_llm else None,
        gemini_model="gemini-helium",
        db_path=tmp_path / "api_test.db",
        maia_device="cpu",
        maia_default_elo=1450,
        lichess_stats_enabled=False,
        project_root=tmp_path,
    )
    if degraded_engines:
        class _DeadSF(_StubStockfish):
            available = False
            error = "Stockfish missing"
        class _DeadMaia(_StubMaia):
            available = False
            error = "Maia missing"
        sf, maia = _DeadSF(), _DeadMaia()
    else:
        sf, maia = _StubStockfish(), _StubMaia()

    app = create_app(
        settings=settings,
        stockfish=sf,
        maia=maia,
        llm_provider=_StubLLM() if with_llm else None,
    )
    return TestClient(app)


def test_health_reports_degraded_engines_without_crashing(tmp_path):
    with _make_client(tmp_path, with_llm=False, degraded_engines=True) as client:
        resp = client.get("/api/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["stockfish_available"] is False
        assert body["maia_available"] is False
        assert body["gemini_configured"] is False
        assert body["default_elo"] == 1450


def test_settings_persists_skill_tier_and_rating(tmp_path):
    with _make_client(tmp_path) as client:
        r0 = client.get("/api/settings")
        assert r0.status_code == 200 and r0.json()["user_rating"] == 1200

        r1 = client.patch("/api/settings", json={"skill_tier": "advanced", "user_rating": 1750})
        assert r1.status_code == 200
        assert r1.json()["skill_tier"] == "advanced"
        assert r1.json()["user_rating"] == 1750
        assert client.get("/api/settings").json()["user_rating"] == 1750


def test_explore_save_drill_coach_full_loop(tmp_path):
    with _make_client(tmp_path) as client:
        # 1. Create repertoire
        rep = client.post("/api/repertoires", json={"name": "이탈리안 백", "side": "white"}).json()
        rep_id = rep["id"]

        # 2. Parse Chess.com PGN with clock tags
        pgn_resp = client.post(
            "/api/analysis/parse-input",
            json={"text": "1. e4 {[%clk 0:09:58]} e5 2. Nf3 Nc6 3. Bc4 Bc5 4. c3 *"},
        )
        assert pgn_resp.status_code == 200
        parsed = pgn_resp.json()
        assert parsed["kind"] == "pgn" and parsed["is_standard_start"] is True
        assert parsed["moves_uci"][-1] == "c2c3"

        # 3. Ask Gemini Coach (summary mode)
        coach_resp = client.post(
            "/api/coach/ask",
            json={
                "fen": parsed["current_fen"],
                "moves_uci": parsed["moves_uci"],
                "mode": "summary",
                "elo": 1450,
                "user_rating": 1200,
                "skill_tier": "intermediate",
            },
        )
        assert coach_resp.status_code == 200
        coach_data = coach_resp.json()
        assert coach_data["summary_title"] == "c3 중앙 준비"

        # 4. Save line + summary
        save_resp = client.post(
            f"/api/repertoires/{rep_id}/save-line",
            json={
                "moves_uci": parsed["moves_uci"],
                "comment_title": coach_data["summary_title"],
                "comment_body": coach_data["summary_body"],
                "arrows": coach_data["arrows"],
                "highlights": coach_data["highlights"],
            },
        )
        assert save_resp.status_code == 200

        # 5. Reject saving custom-FEN line with HTTP 400
        bad_save = client.post(
            f"/api/repertoires/{rep_id}/save-line",
            json={
                "moves_uci": ["e2e4"],
                "start_fen": "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1",
            },
        )
        assert bad_save.status_code == 400

        # 6. Drill loop: fetch next line -> wrong move -> AI mistake explanation -> correct move -> Maia sparring
        drill_line = client.post("/api/drill/next", json={"repertoire_id": rep_id}).json()
        assert drill_line is not None and len(drill_line["steps"]) == 4
        step0 = drill_line["steps"][0]

        wrong = client.post(
            "/api/drill/attempt",
            json={"node_id": step0["node_id"], "attempted_move_uci": "a2a3"},
        ).json()
        assert wrong["outcome"] == "wrong"

        mistake_ai = client.post(
            "/api/coach/ask",
            json={
                "fen": step0["fen_before"],
                "moves_uci": [],
                "mode": "drill_mistake",
                "elo": 1450,
                "candidate_move_uci": "a2a3",
                "expected_move_uci": step0["expected_move_uci"],
            },
        )
        assert mistake_ai.status_code == 200

        correct = client.post(
            "/api/drill/attempt",
            json={"node_id": step0["node_id"], "attempted_move_uci": step0["expected_move_uci"]},
        ).json()
        assert correct["outcome"] == "correct"

        maia_play = client.post("/api/maia/play", json={"fen": parsed["current_fen"], "elo": 1450}).json()
        assert maia_play["available"] is True and maia_play["move_uci"]


def test_spa_blocks_path_traversal_outside_static_dir(tmp_path):
    secret_env = tmp_path / ".env"
    secret_env.write_text("GEMINI_API_KEY=SUPER_SECRET_KEY\n", encoding="utf-8")
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    (static_dir / "index.html").write_text("<html><body>SPA_OK</body></html>", encoding="utf-8")

    settings = Settings(
        stockfish_path=None,
        gemini_api_key=None,
        gemini_model="gemini-helium",
        db_path=tmp_path / "sec.db",
        maia_device="cpu",
        maia_default_elo=1450,
        lichess_stats_enabled=False,
        project_root=tmp_path,
    )
    app = create_app(
        settings=settings,
        stockfish=_StubStockfish(),
        maia=_StubMaia(),
        llm_provider=None,
        static_dir=static_dir,
    )
    with TestClient(app) as client:
        resp = client.get("/%2e%2e/.env")
        assert resp.status_code == 200
        assert "SUPER_SECRET_KEY" not in resp.text
        assert "SPA_OK" in resp.text

        bad_pgn = client.post(
            "/api/analysis/parse-input",
            json={"text": '[SetUp "1"]\n[FEN "not-a-valid-fen"]\n\n1. e4 *'},
        )
        assert bad_pgn.status_code == 400
