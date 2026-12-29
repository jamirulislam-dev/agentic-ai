"""Unit tests for environment configuration and provider LLM factory."""

from __future__ import annotations

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings
from app.core.exceptions import ConfigurationError
from app.core.llm import create_llm


def test_default_settings_ignore_env_file() -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.app_name == "agentic-loop"
    assert settings.llm_base_url == "https://api.openai.com/v1"
    assert settings.llm_model == "gpt-4.1-mini"
    assert settings.agent_max_llm_calls == 10
    assert settings.memory_enabled is True


def test_env_var_overrides_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_BASE_URL", "https://openrouter.ai/api/v1/")
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-4.1-mini")
    monkeypatch.setenv("LLM_API_KEY", "sk-test-secret-value-12345")
    monkeypatch.setenv("AGENT_MAX_LLM_CALLS", "5")
    monkeypatch.setenv("LOG_LEVEL", "debug")

    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.llm_base_url == "https://openrouter.ai/api/v1"
    assert settings.is_openrouter() is True
    assert settings.is_local_llm_endpoint() is False
    assert settings.llm_model == "openai/gpt-4.1-mini"
    assert settings.agent_max_llm_calls == 5
    assert settings.log_level == "DEBUG"
    assert "sk-test-secret-value-12345" not in repr(settings)


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "ftp://example.com/v1",
        "not-a-url",
        "https://api.openai.com/v1?foo=bar",
        "http:///v1",
    ],
)
def test_invalid_base_url_rejected(bad_url: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, llm_base_url=bad_url)  # type: ignore[call-arg]


def test_invalid_numeric_ranges_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, llm_temperature=3.0)  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        Settings(_env_file=None, agent_max_llm_calls=0)  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        Settings(_env_file=None, agent_timeout_seconds=-1)  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        Settings(_env_file=None, agent_max_tool_result_chars=10)  # type: ignore[call-arg]


def test_blank_api_key_treated_as_none() -> None:
    settings = Settings(_env_file=None, llm_api_key="   ")  # type: ignore[call-arg]
    assert settings.llm_api_key is None
    assert settings.has_api_key() is False


def test_remote_provider_requires_api_key() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        llm_base_url="https://api.openai.com/v1",
        llm_api_key=None,
    )
    with pytest.raises(ConfigurationError, match="LLM_API_KEY"):
        create_llm(settings)


def test_local_provider_allows_missing_api_key() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        llm_base_url="http://localhost:11434/v1",
        llm_api_key=None,
        llm_model="qwen3:8b",
    )
    assert settings.is_local_llm_endpoint() is True
    llm = create_llm(settings)
    assert llm.model_name == "qwen3:8b"
    assert llm.default_headers is None


def test_openrouter_headers_sent_only_for_openrouter() -> None:
    or_settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        llm_base_url="https://openrouter.ai/api/v1",
        llm_api_key=SecretStr("sk-or-test-1234567890"),
        llm_http_referer="https://example.com",
        llm_app_title="my-agent",
    )
    or_llm = create_llm(or_settings)
    assert or_llm.default_headers == {
        "HTTP-Referer": "https://example.com",
        "X-Title": "my-agent",
    }

    openai_settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        llm_base_url="https://api.openai.com/v1",
        llm_api_key=SecretStr("sk-openai-test-1234567890"),
        llm_http_referer="https://example.com",
        llm_app_title="my-agent",
    )
    openai_llm = create_llm(openai_settings)
    assert openai_llm.default_headers is None
