"""Unit tests for API server configuration, concurrency guards, and SSE formatting."""

from __future__ import annotations

import json

import pytest
from pydantic import SecretStr, ValidationError

from app.api.concurrency import ConcurrencyCoordinator, ServerBusyError, ThreadConflictError
from app.api.sse import format_sse_event
from app.core.config import Settings
from app.core.exceptions import ConfigurationError
from app.schemas.response import AgentStartedEvent, ModelTokenEvent


def test_api_default_settings_preserve_safe_defaults() -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.api_host == "127.0.0.1"
    assert settings.api_port == 8000
    assert settings.api_cors_origins == []
    assert settings.api_auth_enabled is False
    assert settings.api_key is None
    assert settings.api_docs_enabled is True
    assert settings.api_max_concurrent_requests == 20
    assert settings.api_max_request_bytes == 512_000
    assert settings.api_web_ui_enabled is True
    assert settings.api_web_ui_dir == "web/dist"


def test_api_cors_origins_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_CORS_ORIGINS", "http://localhost:3000/, https://app.example.com")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.api_cors_origins == ["http://localhost:3000", "https://app.example.com"]

    monkeypatch.setenv("API_CORS_ORIGINS", '["http://localhost:5173", "*"]')
    settings_json = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings_json.api_cors_origins == ["http://localhost:5173", "*"]

    monkeypatch.setenv("API_CORS_ORIGINS", "   ")
    settings_blank = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings_blank.api_cors_origins == []


@pytest.mark.parametrize(
    "bad_origins",
    [
        "ftp://example.com",
        "https://example.com/path",
        "https://example.com?foo=bar",
        "not-a-url",
        '{"not": "a list"}',
    ],
)
def test_api_invalid_cors_origins_rejected(bad_origins: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, api_cors_origins=bad_origins)  # type: ignore[call-arg]


def test_api_key_included_in_secret_values_and_blank_normalized() -> None:
    blank = Settings(_env_file=None, api_key="   ")  # type: ignore[call-arg]
    assert blank.api_key is None

    sentinel = "api-secret-sentinel-987654"
    configured = Settings(_env_file=None, api_key=SecretStr(sentinel))  # type: ignore[call-arg]
    assert sentinel in configured.secret_values()
    assert sentinel not in repr(configured)


def test_validate_api_security_requires_key_when_auth_enabled() -> None:
    bad = Settings(_env_file=None, api_auth_enabled=True, api_key=None)  # type: ignore[call-arg]
    with pytest.raises(ConfigurationError, match="API_KEY"):
        bad.validate_api_security()

    ok = Settings(
        _env_file=None,  # type: ignore[call-arg]
        api_auth_enabled=True,
        api_key=SecretStr("valid-key-123"),
    )
    ok.validate_api_security()


def test_concurrency_coordinator_thread_conflict_and_capacity() -> None:
    coordinator = ConcurrencyCoordinator(max_concurrent_requests=2)

    release_a = coordinator.acquire("thread-a")
    assert coordinator.in_flight == 1
    assert "thread-a" in coordinator.active_threads

    with pytest.raises(ThreadConflictError):
        coordinator.acquire("thread-a")

    release_b = coordinator.acquire("thread-b")
    assert coordinator.in_flight == 2

    with pytest.raises(ServerBusyError):
        coordinator.acquire("thread-c")

    # Idempotent release prevents double-decrement.
    release_a()
    release_a()
    assert coordinator.in_flight == 1
    assert "thread-a" not in coordinator.active_threads

    release_b()
    assert coordinator.in_flight == 0
    assert coordinator.active_threads == frozenset()


def test_format_sse_event_produces_valid_wire_frame() -> None:
    event = ModelTokenEvent(
        request_id="req-1",
        thread_id="thread-1",
        node="agent",
        payload={"token": "Hello"},
    )
    frame = format_sse_event(event, event_id=7)
    assert frame.endswith("\n\n")
    lines = frame.strip().split("\n")
    assert lines[0] == "id: 7"
    assert lines[1] == "event: model_token"
    assert lines[2].startswith("data: ")
    decoded = json.loads(lines[2].removeprefix("data: "))
    assert decoded["event_type"] == "model_token"
    assert decoded["payload"] == {"token": "Hello"}

    no_id_frame = format_sse_event(
        AgentStartedEvent(request_id="req-1", thread_id="thread-1", payload={})
    )
    assert no_id_frame.startswith("event: agent_started\ndata: ")
