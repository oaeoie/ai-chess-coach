from __future__ import annotations

import json
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.update_checker import UpdateChecker


def test_update_checker_detects_newer_remote_commit_and_caches(tmp_path):
    (tmp_path / "VERSION.json").write_text(
        json.dumps(
            {
                "commit": "1111111aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                "short_sha": "1111111",
                "built_at": "2026-12-26T00:00:00Z",
                "repo": "oaeoie/ai-chess-coach",
            }
        ),
        encoding="utf-8",
    )

    calls = 0

    def _fetcher(url: str) -> dict:
        nonlocal calls
        calls += 1
        assert "oaeoie/ai-chess-coach" in url
        return {
            "commit": "2222222bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            "short_sha": "2222222",
            "built_at": "2026-12-27T12:00:00Z",
            "repo": "oaeoie/ai-chess-coach",
        }

    checker = UpdateChecker(project_root=tmp_path, auto_update_enabled=True, fetcher=_fetcher)
    first = checker.check()
    second = checker.check()

    assert calls == 1
    assert first.update_available is True
    assert first.current_sha == "1111111"
    assert first.latest_sha == "2222222"
    assert second == first


def test_update_checker_same_commit_and_offline_fallback(tmp_path):
    (tmp_path / "VERSION.json").write_text(
        json.dumps({"commit": "aaaaaaa111", "short_sha": "aaaaaaa", "repo": "oaeoie/ai-chess-coach"}),
        encoding="utf-8",
    )
    same = UpdateChecker(
        project_root=tmp_path,
        fetcher=lambda _url: {"commit": "aaaaaaa111", "short_sha": "aaaaaaa"},
    ).check()
    assert same.update_available is False
    assert same.current_sha == "aaaaaaa"

    def _offline(_url: str) -> dict:
        raise OSError("network offline")

    offline = UpdateChecker(project_root=tmp_path, fetcher=_offline).check()
    assert offline.update_available is False
    assert offline.current_sha == "aaaaaaa"
    assert offline.latest_sha is None


def test_update_checker_dev_mode_without_version_file_does_not_nag(tmp_path):
    res = UpdateChecker(
        project_root=tmp_path,
        fetcher=lambda _url: {"commit": "9999999ccc", "short_sha": "9999999"},
    ).check()
    assert res.current_sha is None
    assert res.update_available is False


def test_api_update_status_endpoint(tmp_path):
    settings = Settings(
        project_root=tmp_path,
        db_path=tmp_path / "test.db",
        gemini_api_key=None,
        gemini_model="gemini-helium",
        stockfish_path=None,
        maia_device="cpu",
        maia_default_elo=1450,
        lichess_stats_enabled=False,
        auto_update_enabled=True,
    )
    app = create_app(settings=settings, static_dir=tmp_path / "none")
    app.state.update_checker = UpdateChecker(
        project_root=tmp_path,
        auto_update_enabled=True,
        fetcher=lambda _url: {"commit": "abcdef1234", "short_sha": "abcdef1"},
    )
    with TestClient(app) as client:
        resp = client.get("/api/update/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["auto_update_enabled"] is True
        assert data["update_available"] is False
        assert data["release_url"].endswith("/releases/tag/latest")
