from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Callable

import chess
import httpx
from pydantic import BaseModel

from app.chess_core.board_facts import normalize_fen
from app.chess_core.eco_openings import OpeningPreset, match_opening
from app.chess_core.maia_worker import MaiaAnalysis
from app.chess_core.stockfish_worker import EngineLine, StockfishAnalysis
from app.db.database import get_connection


TEMPTING_BLUNDER_MIN_PROB = 0.15
TEMPTING_BLUNDER_MIN_DROP_CP = 150

LICHESS_TIER_BUCKETS: dict[str, str] = {
    "beginner": "1000,1200",
    "intermediate": "1200,1400,1600",
    "advanced": "1600,1800,2000",
}


class TemptingBlunder(BaseModel):
    move_uci: str
    move_san: str
    maia_probability: float
    eval_drop_cp: int
    best_move_san: str
    refutation_san: list[str] = []


class OpeningStatMove(BaseModel):
    move_uci: str
    move_san: str
    games: int
    white_win_pct: float
    draw_pct: float
    black_win_pct: float


class PositionAnalysis(BaseModel):
    fen: str
    opening: OpeningPreset | None = None
    stockfish: StockfishAnalysis
    maia: MaiaAnalysis
    tempting_blunders: list[TemptingBlunder] = []
    lichess_stats: list[OpeningStatMove] = []


def _default_lichess_fetcher(fen: str, ratings_param: str) -> list[dict[str, Any]]:
    url = "https://explorer.lichess.ovh/lichess"
    params = {
        "fen": fen,
        "ratings": ratings_param,
        "speeds": "rapid,classical",
        "moves": 6,
    }
    with httpx.Client(timeout=2.0) as client:
        resp = client.get(url, params=params)
        resp.raise_for_status()
        data = resp.json()
    return list(data.get("moves") or [])


class AnalysisService:
    def __init__(
        self,
        db_path: Path,
        stockfish: Any,
        maia: Any,
        lichess_enabled: bool = True,
        lichess_fetcher: Callable[[str, str], list[dict[str, Any]]] | None = None,
    ) -> None:
        self.db_path = db_path
        self.stockfish = stockfish
        self.maia = maia
        self.lichess_enabled = lichess_enabled
        self._lichess_fetcher = lichess_fetcher or _default_lichess_fetcher

    def _side_pov_cp(self, eval_cp_white: int | None, turn: chess.Color) -> int | None:
        if eval_cp_white is None:
            return None
        return eval_cp_white if turn == chess.WHITE else -eval_cp_white

    def detect_tempting_blunders(
        self,
        fen: str,
        sf_analysis: StockfishAnalysis,
        maia_analysis: MaiaAnalysis,
    ) -> list[TemptingBlunder]:
        if not sf_analysis.available or not sf_analysis.lines or not maia_analysis.available:
            return []

        board = chess.Board(fen)
        best_line = sf_analysis.lines[0]
        best_pov = self._side_pov_cp(best_line.eval_cp, board.turn)
        if best_pov is None:
            return []

        known_lines: dict[str, EngineLine] = {line.move_uci: line for line in sf_analysis.lines}
        blunders: list[TemptingBlunder] = []

        for pred in maia_analysis.predictions:
            if pred.probability < TEMPTING_BLUNDER_MIN_PROB:
                continue
            if pred.move_uci == best_line.move_uci:
                continue
            line = known_lines.get(pred.move_uci)
            if line is None:
                line = self.stockfish.evaluate_move(fen, pred.move_uci, time_limit_ms=250)
            if line is None:
                continue
            move_pov = self._side_pov_cp(line.eval_cp, board.turn)
            if move_pov is None:
                continue
            drop = best_pov - move_pov
            if drop >= TEMPTING_BLUNDER_MIN_DROP_CP:
                blunders.append(
                    TemptingBlunder(
                        move_uci=pred.move_uci,
                        move_san=pred.move_san,
                        maia_probability=pred.probability,
                        eval_drop_cp=int(drop),
                        best_move_san=best_line.move_san,
                        refutation_san=line.pv_san[1:5],
                    )
                )

        blunders.sort(key=lambda b: (b.maia_probability * b.eval_drop_cp), reverse=True)
        return blunders

    def _get_lichess_stats(self, fen: str, ply: int, skill_tier: str) -> list[OpeningStatMove]:
        if not self.lichess_enabled or ply > 16:
            return []
        ratings_param = LICHESS_TIER_BUCKETS.get(skill_tier, LICHESS_TIER_BUCKETS["intermediate"])
        cache_key = f"{normalize_fen(fen)}|{skill_tier}"

        try:
            with get_connection(self.db_path) as conn:
                row = conn.execute(
                    "SELECT payload_json FROM opening_stats_cache WHERE normalized_fen = ?",
                    (cache_key,),
                ).fetchone()
            if row is not None:
                raw_items = json.loads(row["payload_json"])
                return [OpeningStatMove(**item) for item in raw_items]
        except Exception:
            pass

        try:
            raw_moves = self._lichess_fetcher(fen, ratings_param)
        except Exception:
            return []

        stats: list[OpeningStatMove] = []
        for item in raw_moves[:6]:
            w = int(item.get("white", 0))
            d = int(item.get("draws", 0))
            b = int(item.get("black", 0))
            total = w + d + b
            if total <= 0:
                continue
            stats.append(
                OpeningStatMove(
                    move_uci=str(item.get("uci", "")),
                    move_san=str(item.get("san", "")),
                    games=total,
                    white_win_pct=round(w * 100.0 / total, 1),
                    draw_pct=round(d * 100.0 / total, 1),
                    black_win_pct=round(b * 100.0 / total, 1),
                )
            )

        try:
            with get_connection(self.db_path) as conn:
                conn.execute(
                    "INSERT INTO opening_stats_cache (normalized_fen, payload_json, fetched_at) "
                    "VALUES (?, ?, ?) ON CONFLICT(normalized_fen) DO UPDATE SET "
                    "payload_json = excluded.payload_json, fetched_at = excluded.fetched_at",
                    (
                        cache_key,
                        json.dumps([s.model_dump() for s in stats]),
                        datetime.now(timezone.utc).isoformat(),
                    ),
                )
        except Exception:
            pass

        return stats

    def analyze_position(
        self,
        fen: str,
        moves_uci: list[str],
        elo: int = 1450,
        multipv: int = 3,
        skill_tier: str = "intermediate",
    ) -> PositionAnalysis:
        board = chess.Board(fen)
        canonical_fen = board.fen()
        opening = match_opening(moves_uci)
        sf_result = self.stockfish.analyze(canonical_fen, multipv=multipv, time_limit_ms=400)
        maia_result = self.maia.predict(canonical_fen, elo=elo, top_k=5)
        blunders = self.detect_tempting_blunders(canonical_fen, sf_result, maia_result)
        lichess_stats = (
            self._get_lichess_stats(canonical_fen, ply=len(moves_uci), skill_tier=skill_tier)
            if board.fullmove_number <= 9
            else []
        )

        return PositionAnalysis(
            fen=canonical_fen,
            opening=opening,
            stockfish=sf_result,
            maia=maia_result,
            tempting_blunders=blunders,
            lichess_stats=lichess_stats,
        )
