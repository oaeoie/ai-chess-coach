from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    stockfish_path: str | None
    gemini_api_key: str | None
    gemini_model: str
    db_path: Path
    maia_device: str
    maia_default_elo: int
    lichess_stats_enabled: bool
    project_root: Path = PROJECT_ROOT
    auto_update_enabled: bool = True


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: str | None, default: int) -> int:
    if value is None or value.strip() == "":
        return default
    try:
        return int(value.strip())
    except ValueError:
        return default


def load_settings(env_file: Path | None = None) -> Settings:
    target_env = env_file if env_file is not None else PROJECT_ROOT / ".env"
    if target_env.exists():
        load_dotenv(dotenv_path=target_env, override=False)

    raw_db = os.getenv("DB_PATH", "data/chess_coach.db").strip() or "data/chess_coach.db"
    db_path = Path(raw_db)
    if not db_path.is_absolute():
        db_path = PROJECT_ROOT / db_path

    raw_sf = os.getenv("STOCKFISH_PATH", "").strip()
    raw_key = os.getenv("GEMINI_API_KEY", "").strip()
    raw_model = os.getenv("GEMINI_MODEL", "gemini-helium").strip() or "gemini-helium"
    raw_device = os.getenv("MAIA_DEVICE", "cpu").strip() or "cpu"
    maia_default_elo = max(1100, min(1900, _parse_int(os.getenv("MAIA_DEFAULT_ELO"), 1450)))

    return Settings(
        stockfish_path=raw_sf or None,
        gemini_api_key=raw_key or None,
        gemini_model=raw_model,
        db_path=db_path,
        maia_device=raw_device,
        maia_default_elo=maia_default_elo,
        lichess_stats_enabled=_parse_bool(os.getenv("LICHESS_STATS_ENABLED"), True),
        project_root=PROJECT_ROOT,
        auto_update_enabled=_parse_bool(os.getenv("AUTO_UPDATE"), True),
    )
