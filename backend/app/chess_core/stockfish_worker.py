from __future__ import annotations

import atexit
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
from typing import Any, Callable

import chess
import chess.engine
from pydantic import BaseModel


class EngineLine(BaseModel):
    rank: int
    move_uci: str
    move_san: str
    eval_cp: int | None = None
    mate_in: int | None = None
    pv_san: list[str] = []
    pv_uci: list[str] = []


class StockfishAnalysis(BaseModel):
    available: bool
    error: str | None = None
    lines: list[EngineLine] = []


def resolve_stockfish_binary(configured_path: str | None, project_root: Path) -> Path | None:
    if configured_path:
        candidate = Path(configured_path)
        if not candidate.is_absolute():
            candidate = project_root / candidate
        if candidate.is_file():
            return candidate
        return None

    for rel in ("bin/stockfish.exe", "bin/stockfish", "backend/bin/stockfish.exe", "backend/bin/stockfish"):
        candidate = project_root / rel
        if candidate.is_file():
            return candidate

    found = shutil.which("stockfish")
    return Path(found) if found else None


def _pv_to_san(board: chess.Board, pv: list[chess.Move], max_plies: int = 8) -> tuple[list[str], list[str]]:
    copy = board.copy()
    san_list: list[str] = []
    uci_list: list[str] = []
    for move in pv[:max_plies]:
        if move not in copy.legal_moves:
            break
        san_list.append(copy.san(move))
        uci_list.append(move.uci())
        copy.push(move)
    return san_list, uci_list


def _info_to_line(board: chess.Board, info: dict[str, Any], rank: int) -> EngineLine | None:
    pv = info.get("pv") or []
    if not pv:
        return None
    pv_san, pv_uci = _pv_to_san(board, list(pv))
    if not pv_san:
        return None
    score = info.get("score")
    eval_cp: int | None = None
    mate_in: int | None = None
    if score is not None:
        white_score = score.white()
        mate_in = white_score.mate()
        eval_cp = white_score.score(mate_score=10000)
    return EngineLine(
        rank=rank,
        move_uci=pv_uci[0],
        move_san=pv_san[0],
        eval_cp=eval_cp,
        mate_in=mate_in,
        pv_san=pv_san,
        pv_uci=pv_uci,
    )


class StockfishWorker:
    """Thread-serialized Stockfish UCI worker safe under uvicorn on Windows."""

    def __init__(
        self,
        configured_path: str | None,
        project_root: Path,
        engine_factory: Callable[[Path | None], Any] | None = None,
    ) -> None:
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="stockfish")
        self._engine: Any | None = None
        self._error: str | None = None
        self._closed = False
        self.binary_path: str | None = None

        if engine_factory is not None:
            try:
                self._engine = self._executor.submit(engine_factory, None).result()
                self.binary_path = "<injected>"
            except Exception as exc:
                self._error = f"Stockfish 초기화 실패: {exc}"
        else:
            resolved = resolve_stockfish_binary(configured_path, project_root)
            if resolved is None:
                self._error = (
                    "Stockfish 실행 파일을 찾지 못했습니다. "
                    "bin/stockfish.exe에 배치하거나 .env의 STOCKFISH_PATH를 설정하세요."
                )
            else:
                self.binary_path = str(resolved)
                try:
                    self._engine = self._executor.submit(
                        chess.engine.SimpleEngine.popen_uci, str(resolved)
                    ).result()
                except Exception as exc:
                    self._error = f"Stockfish 실행 실패 ({resolved}): {exc}"

        atexit.register(self.close)

    @property
    def available(self) -> bool:
        return self._engine is not None

    @property
    def error(self) -> str | None:
        return self._error

    def analyze(self, fen: str, multipv: int = 3, time_limit_ms: int = 400) -> StockfishAnalysis:
        if self._engine is None:
            return StockfishAnalysis(available=False, error=self._error, lines=[])

        def _run() -> StockfishAnalysis:
            board = chess.Board(fen)
            if board.is_game_over():
                return StockfishAnalysis(available=True, lines=[])
            effective_pv = max(1, min(multipv, board.legal_moves.count()))
            limit = chess.engine.Limit(time=max(0.05, time_limit_ms / 1000.0))
            raw = self._engine.analyse(board, limit, multipv=effective_pv)
            infos = raw if isinstance(raw, list) else [raw]
            lines: list[EngineLine] = []
            for idx, info in enumerate(infos, start=1):
                line = _info_to_line(board, info, rank=int(info.get("multipv", idx)))
                if line is not None:
                    lines.append(line)
            lines.sort(key=lambda item: item.rank)
            return StockfishAnalysis(available=True, lines=lines)

        try:
            return self._executor.submit(_run).result()
        except chess.engine.EngineTerminatedError as exc:
            self._engine = None
            self._error = f"Stockfish 프로세스가 종료되었습니다: {exc}"
            return StockfishAnalysis(available=False, error=self._error, lines=[])
        except Exception as exc:
            return StockfishAnalysis(available=False, error=f"Stockfish 분석 오류: {exc}", lines=[])

    def evaluate_move(self, fen: str, move_uci: str, time_limit_ms: int = 400) -> EngineLine | None:
        if self._engine is None:
            return None

        def _run() -> EngineLine | None:
            board = chess.Board(fen)
            try:
                move = chess.Move.from_uci(move_uci)
            except ValueError:
                return None
            if move not in board.legal_moves:
                return None
            move_san = board.san(move)
            after = board.copy()
            after.push(move)

            if after.is_checkmate():
                mate_val = 1 if board.turn == chess.WHITE else -1
                cp_val = 10000 if board.turn == chess.WHITE else -10000
                return EngineLine(
                    rank=1,
                    move_uci=move.uci(),
                    move_san=move_san,
                    eval_cp=cp_val,
                    mate_in=mate_val,
                    pv_san=[move_san],
                    pv_uci=[move.uci()],
                )
            if after.is_stalemate() or after.is_insufficient_material():
                return EngineLine(
                    rank=1,
                    move_uci=move.uci(),
                    move_san=move_san,
                    eval_cp=0,
                    mate_in=None,
                    pv_san=[move_san],
                    pv_uci=[move.uci()],
                )

            limit = chess.engine.Limit(time=max(0.05, time_limit_ms / 1000.0))
            raw = self._engine.analyse(after, limit, multipv=1)
            info = raw[0] if isinstance(raw, list) else raw
            reply_san, reply_uci = _pv_to_san(after, list(info.get("pv") or []), max_plies=7)
            score = info.get("score")
            eval_cp = score.white().score(mate_score=10000) if score is not None else None
            mate_in = score.white().mate() if score is not None else None
            return EngineLine(
                rank=1,
                move_uci=move.uci(),
                move_san=move_san,
                eval_cp=eval_cp,
                mate_in=mate_in,
                pv_san=[move_san, *reply_san],
                pv_uci=[move.uci(), *reply_uci],
            )

        try:
            return self._executor.submit(_run).result()
        except Exception:
            return None

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._engine is not None:
            engine = self._engine
            self._engine = None
            try:
                self._executor.submit(engine.quit).result(timeout=3.0)
            except Exception:
                pass
        self._executor.shutdown(wait=False, cancel_futures=True)
