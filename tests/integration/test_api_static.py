"""Offline ASGI integration tests for optional built Web UI static serving."""

from __future__ import annotations

from pathlib import Path

import httpx
from langchain_core.messages import AIMessage

from app.api.app import create_app
from app.bootstrap import bootstrap_app
from app.core.config import Settings
from tests.conftest import ScriptedChatModel


def _make_client(app: object) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),  # type: ignore[arg-type]
        base_url="http://testserver",
    )


def _create_dist_fixture(tmp_path: Path) -> Path:
    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text(
        "<!doctype html><html><body>agentic-loop-ui</body></html>",
        encoding="utf-8",
    )
    (assets_dir / "app-abc123.js").write_text(
        "console.log('agentic-loop');",
        encoding="utf-8",
    )
    (dist_dir / "favicon.svg").write_text(
        "<svg xmlns='http://www.w3.org/2000/svg'></svg>",
        encoding="utf-8",
    )
    (tmp_path / "secret.txt").write_text("TOP-SECRET", encoding="utf-8")
    return dist_dir


async def test_web_ui_serves_index_assets_and_spa_fallback(
    base_settings: Settings,
    tmp_path: Path,
) -> None:
    dist_dir = _create_dist_fixture(tmp_path)
    settings = base_settings.model_copy(
        update={"api_web_ui_enabled": True, "api_web_ui_dir": str(dist_dir)}
    )
    llm = ScriptedChatModel(responses=[AIMessage(content="ok")])
    container = bootstrap_app(settings, llm=llm, configure_observability=False)
    app = create_app(container=container)

    async with _make_client(app) as client:
        root = await client.get("/")
        assert root.status_code == 200
        assert "agentic-loop-ui" in root.text
        assert root.headers["content-type"].startswith("text/html")
        assert root.headers["x-content-type-options"] == "nosniff"
        assert root.headers["x-frame-options"] == "DENY"
        assert root.headers["referrer-policy"] == "same-origin"
        assert root.headers["cache-control"] == "no-cache"

        asset = await client.get("/assets/app-abc123.js")
        assert asset.status_code == 200
        assert "agentic-loop" in asset.text
        assert "immutable" in asset.headers["cache-control"]
        assert asset.headers["x-content-type-options"] == "nosniff"

        favicon = await client.get("/favicon.svg")
        assert favicon.status_code == 200
        assert favicon.headers["x-content-type-options"] == "nosniff"

        spa_route = await client.get("/chat/thread-123")
        assert spa_route.status_code == 200
        assert "agentic-loop-ui" in spa_route.text

        # Explicit index.html request uses HTML security headers.
        direct_index = await client.get("/index.html")
        assert direct_index.status_code == 200
        assert direct_index.headers["x-frame-options"] == "DENY"


async def test_web_ui_preserves_api_404s_and_blocks_traversal(
    base_settings: Settings,
    tmp_path: Path,
) -> None:
    dist_dir = _create_dist_fixture(tmp_path)
    settings = base_settings.model_copy(
        update={"api_web_ui_enabled": True, "api_web_ui_dir": str(dist_dir)}
    )
    llm = ScriptedChatModel(responses=[AIMessage(content="ok")])
    container = bootstrap_app(settings, llm=llm, configure_observability=False)
    app = create_app(container=container)

    async with _make_client(app) as client:
        api_missing = await client.get("/v1/does-not-exist")
        assert api_missing.status_code == 404
        assert api_missing.json()["error_code"] == "not_found"

        health_missing = await client.get("/health/unknown")
        assert health_missing.status_code == 404
        assert health_missing.json()["error_code"] == "not_found"

        asset_missing = await client.get("/assets/missing.js")
        assert asset_missing.status_code == 404
        assert asset_missing.json()["error_code"] == "not_found"

        missing_ext = await client.get("/nonexistent.css")
        assert missing_ext.status_code == 404
        assert missing_ext.json()["error_code"] == "not_found"

        traversal_encoded = await client.get("/%2e%2e/secret.txt")
        assert traversal_encoded.status_code == 404
        assert "TOP-SECRET" not in traversal_encoded.text

        traversal_backslash = await client.get("/..%5csecret.txt")
        assert traversal_backslash.status_code == 404
        assert "TOP-SECRET" not in traversal_backslash.text

        # Real API routes remain completely unaffected.
        health_live = await client.get("/health/live")
        assert health_live.status_code == 200
        assert health_live.json() == {"status": "ok"}

        tools = await client.get("/v1/tools")
        assert tools.status_code == 200
        assert "tools" in tools.json()


async def test_web_ui_disabled_or_missing_dir_keeps_api_only_behavior(
    base_settings: Settings,
    tmp_path: Path,
) -> None:
    dist_dir = _create_dist_fixture(tmp_path)
    disabled_settings = base_settings.model_copy(
        update={"api_web_ui_enabled": False, "api_web_ui_dir": str(dist_dir)}
    )
    llm = ScriptedChatModel(responses=[AIMessage(content="ok")])
    disabled_app = create_app(
        container=bootstrap_app(disabled_settings, llm=llm, configure_observability=False)
    )
    async with _make_client(disabled_app) as client:
        resp = await client.get("/")
        assert resp.status_code == 404
        assert resp.json() == {"detail": "Not Found"}

    missing_settings = base_settings.model_copy(
        update={"api_web_ui_enabled": True, "api_web_ui_dir": str(tmp_path / "no-such-dist")}
    )
    missing_app = create_app(
        container=bootstrap_app(missing_settings, llm=llm, configure_observability=False)
    )
    async with _make_client(missing_app) as client:
        resp = await client.get("/")
        assert resp.status_code == 404
        assert resp.json() == {"detail": "Not Found"}
