from __future__ import annotations

import json
from pathlib import Path
import time
from typing import Any, Callable

import httpx
from pydantic import BaseModel


DEFAULT_REPO = "oaeoie/ai-chess-coach"
DEFAULT_RELEASE_TAG = "latest"


class UpdateStatusResponse(BaseModel):
    current_sha: str | None = None
    latest_sha: str | None = None
    update_available: bool = False
    built_at: str | None = None
    release_url: str = f"https://github.com/{DEFAULT_REPO}/releases/tag/{DEFAULT_RELEASE_TAG}"
    auto_update_enabled: bool = True


def _default_fetch_json(url: str) -> dict[str, Any]:
    with httpx.Client(timeout=3.0, follow_redirects=True) as client:
        resp = client.get(url, headers={"User-Agent": "ai-chess-coach-updater"})
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, dict):
            raise ValueError("Invalid version.json payload")
        return data


class UpdateChecker:
    """Checks GitHub Release version.json with a short timeout and in-memory TTL cache."""

    def __init__(
        self,
        project_root: Path,
        auto_update_enabled: bool = True,
        cache_ttl_seconds: int = 600,
        fetcher: Callable[[str], dict[str, Any]] | None = None,
    ) -> None:
        self.project_root = project_root
        self.auto_update_enabled = auto_update_enabled
        self.cache_ttl_seconds = cache_ttl_seconds
        self._fetcher = fetcher or _default_fetch_json
        self._cached_at: float = 0.0
        self._cached_result: UpdateStatusResponse | None = None

    def _read_local_version(self) -> dict[str, Any] | None:
        version_file = self.project_root / "VERSION.json"
        if not version_file.is_file():
            return None
        try:
            data = json.loads(version_file.read_text(encoding="utf-8-sig"))
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def check(self, *, force: bool = False) -> UpdateStatusResponse:
        now = time.monotonic()
        if (
            not force
            and self._cached_result is not None
            and (now - self._cached_at) < self.cache_ttl_seconds
        ):
            return self._cached_result

        local = self._read_local_version()
        repo = str((local or {}).get("repo") or DEFAULT_REPO).strip()
        tag = str((local or {}).get("release_tag") or DEFAULT_RELEASE_TAG).strip()
        local_commit = str((local or {}).get("commit") or "").strip()
        current_sha = str((local or {}).get("short_sha") or local_commit[:7]).strip() or None
        release_url = f"https://github.com/{repo}/releases/tag/{tag}"
        version_url = f"https://github.com/{repo}/releases/download/{tag}/version.json"

        latest_sha: str | None = None
        built_at: str | None = None
        update_available = False

        try:
            remote = self._fetcher(version_url)
            remote_commit = str(remote.get("commit") or "").strip()
            latest_sha = str(remote.get("short_sha") or remote_commit[:7]).strip() or None
            built_at = str(remote.get("built_at") or "").strip() or None
            if local_commit and remote_commit and remote_commit != local_commit:
                update_available = True
        except Exception:
            # Offline or GitHub unreachable — stay quiet and non-blocking
            pass

        result = UpdateStatusResponse(
            current_sha=current_sha,
            latest_sha=latest_sha,
            update_available=update_available,
            built_at=built_at,
            release_url=release_url,
            auto_update_enabled=self.auto_update_enabled,
        )
        self._cached_result = result
        self._cached_at = now
        return result
