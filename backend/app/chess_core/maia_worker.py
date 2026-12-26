from __future__ import annotations

import math
import random
import threading
from typing import Any, Callable

import chess
from pydantic import BaseModel


class MaiaPrediction(BaseModel):
    move_uci: str
    move_san: str
    probability: float


class MaiaAnalysis(BaseModel):
    available: bool
    error: str | None = None
    elo: int = 1450
    win_prob_white: float | None = None
    predictions: list[MaiaPrediction] = []


def clamp_maia_elo(elo: int) -> int:
    return max(1100, min(1900, int(elo)))


class MaiaWorker:
    """Lazy, CPU-friendly Maia-2 inference wrapper with graceful degradation."""

    def __init__(
        self,
        device: str = "cpu",
        loader: Callable[[], tuple[Any, Any, Any]] | None = None,
        predictor: Callable[[str, int], tuple[dict[str, float], float]] | None = None,
    ) -> None:
        self.device = device
        self._loader = loader
        self._predictor = predictor
        self._lock = threading.Lock()
        self._loaded = predictor is not None
        self._model: Any = None
        self._prepared: Any = None
        self._inference_mod: Any = None
        self._error: str | None = None

    @property
    def available(self) -> bool:
        if self._predictor is not None:
            return True
        if self._loaded:
            return self._model is not None and self._error is None
        # Check whether maia2 package is importable without triggering heavyweight download yet
        if self._loader is not None:
            return True
        try:
            import importlib.util

            return importlib.util.find_spec("maia2") is not None
        except Exception:
            return False

    @property
    def error(self) -> str | None:
        if self._error is not None:
            return self._error
        if not self.available:
            return "Maia-2 미설치: pip install maia2 로 설치하면 인간 예측과 스파링이 활성화됩니다."
        return None

    def _ensure_loaded(self) -> bool:
        if self._predictor is not None:
            return True
        with self._lock:
            if self._loaded:
                return self._model is not None
            self._loaded = True
            try:
                if self._loader is not None:
                    self._model, self._prepared, self._inference_mod = self._loader()
                else:
                    from maia2 import inference, model  # type: ignore[import-not-found]

                    self._model = model.from_pretrained(type="rapid", device=self.device)
                    self._prepared = inference.prepare()
                    self._inference_mod = inference
                self._error = None
                return True
            except Exception as exc:
                self._model = None
                self._error = (
                    f"Maia-2 엔진을 불러오지 못했습니다 ({exc}). "
                    "pip install maia2 후 다시 실행하면 인간 예측 기능이 활성화됩니다."
                )
                return False

    def predict(self, fen: str, elo: int = 1450, top_k: int = 5) -> MaiaAnalysis:
        clamped_elo = clamp_maia_elo(elo)
        board = chess.Board(fen)
        if board.is_game_over():
            return MaiaAnalysis(available=self.available, elo=clamped_elo, predictions=[])

        if not self._ensure_loaded():
            return MaiaAnalysis(available=False, error=self._error, elo=clamped_elo, predictions=[])

        try:
            if self._predictor is not None:
                move_probs, win_prob = self._predictor(board.fen(), clamped_elo)
            else:
                with self._lock:
                    move_probs, win_prob = self._inference_mod.inference_each(
                        self._model, self._prepared, board.fen(), clamped_elo, clamped_elo
                    )
        except Exception as exc:
            return MaiaAnalysis(
                available=False,
                error=f"Maia-2 추론 오류: {exc}",
                elo=clamped_elo,
                predictions=[],
            )

        legal_preds: list[MaiaPrediction] = []
        for uci_str, raw_prob in move_probs.items():
            try:
                mv = chess.Move.from_uci(uci_str)
            except ValueError:
                continue
            if mv not in board.legal_moves:
                continue
            prob = float(raw_prob)
            if math.isnan(prob) or prob <= 0.0:
                continue
            legal_preds.append(
                MaiaPrediction(
                    move_uci=mv.uci(),
                    move_san=board.san(mv),
                    probability=round(prob, 4),
                )
            )

        legal_preds.sort(key=lambda item: item.probability, reverse=True)
        return MaiaAnalysis(
            available=True,
            elo=clamped_elo,
            win_prob_white=round(float(win_prob), 4) if win_prob is not None else None,
            predictions=legal_preds[: max(1, top_k)],
        )

    def choose_sparring_move(
        self,
        fen: str,
        elo: int = 1450,
        temperature: float = 0.8,
        rng: random.Random | None = None,
    ) -> MaiaPrediction | None:
        analysis = self.predict(fen=fen, elo=elo, top_k=6)
        if not analysis.available or not analysis.predictions:
            return None
        preds = analysis.predictions
        temp = max(0.1, float(temperature))
        weights = [max(1e-6, p.probability) ** (1.0 / temp) for p in preds]
        chooser = rng if rng is not None else random
        return chooser.choices(preds, weights=weights, k=1)[0]
