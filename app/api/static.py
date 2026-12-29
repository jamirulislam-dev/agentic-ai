"""Optional static SPA serving for the built React + Vite Web UI (`web/dist`)."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, status
from fastapi.responses import FileResponse

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_RESERVED_EXACT = frozenset({"v1", "health", "docs", "redoc", "openapi.json"})
_RESERVED_PREFIXES = ("v1/", "health/", "docs/", "redoc/")

_HTML_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "X-Frame-Options": "DENY",
}

_ASSET_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "public, max-age=31536000, immutable",
}

_STATIC_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "public, max-age=3600",
}


def _is_reserved_path(rel_path: str) -> bool:
    normalized = rel_path.lstrip("/")
    return normalized in _RESERVED_EXACT or normalized.startswith(_RESERVED_PREFIXES)


def _resolve_static_file(root: Path, rel_path: str) -> Path | None:
    """Resolve `rel_path` strictly inside `root`, rejecting traversal or symlinks outside it."""
    if "\x00" in rel_path or "\\" in rel_path:
        return None
    parts = [part for part in rel_path.split("/") if part]
    if any(part in {".", ".."} for part in parts):
        return None
    if not parts:
        return None
    try:
        candidate = root.joinpath(*parts).resolve(strict=True)
    except OSError:
        return None
    if not candidate.is_file() or not candidate.is_relative_to(root):
        return None
    return candidate


def _looks_like_asset(rel_path: str) -> bool:
    normalized = rel_path.lstrip("/")
    if normalized.startswith("assets/"):
        return True
    last_segment = normalized.rsplit("/", maxsplit=1)[-1]
    return "." in last_segment and not last_segment.endswith(".")


def mount_web_ui(app: FastAPI, settings: Settings) -> bool:
    """Register SPA static routes when enabled and a built `index.html` exists.

    Must be called *after* all API, health, and OpenAPI routers so reserved paths
    are never shadowed by the SPA fallback.
    """
    if not settings.api_web_ui_enabled:
        return False

    root = Path(settings.api_web_ui_dir).resolve()
    index_path = root / "index.html"
    if not index_path.is_file():
        return False

    index_resolved = index_path.resolve()
    if not index_resolved.is_relative_to(root):
        logger.warning("Refusing to mount Web UI because index.html escapes configured directory.")
        return False

    @app.get("/", include_in_schema=False)
    async def serve_web_ui_root() -> FileResponse:
        return FileResponse(index_resolved, media_type="text/html", headers=_HTML_HEADERS)

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_web_ui_path(full_path: str) -> FileResponse:
        if _is_reserved_path(full_path):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")

        if "\x00" in full_path or "\\" in full_path or ".." in full_path.split("/"):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")

        candidate = _resolve_static_file(root, full_path)
        if candidate is not None:
            if candidate == index_resolved:
                return FileResponse(candidate, media_type="text/html", headers=_HTML_HEADERS)
            headers = (
                _ASSET_HEADERS if full_path.lstrip("/").startswith("assets/") else _STATIC_HEADERS
            )
            return FileResponse(candidate, headers=headers)

        if _looks_like_asset(full_path):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")

        return FileResponse(index_resolved, media_type="text/html", headers=_HTML_HEADERS)

    logger.info("Web UI static assets enabled", extra={"status": "ready"})
    return True
