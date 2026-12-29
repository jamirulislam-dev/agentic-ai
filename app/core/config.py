"""Environment-driven application configuration using Pydantic Settings."""

from __future__ import annotations

import math
import os
from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.exceptions import ConfigurationError

_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "0.0.0.0", "host.docker.internal"})


class Settings(BaseSettings):
    """Runtime settings loaded from OS environment variables and optional `.env` file.

    Environment variables always take precedence over values in `.env`.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        validate_default=True,
    )

    # Application
    app_name: str = Field(default="agentic-loop", min_length=1, max_length=100)
    app_env: Literal["development", "staging", "production", "test"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    # Language model (OpenAI-compatible)
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: SecretStr | None = None
    llm_model: str = Field(default="gpt-4.1-mini", min_length=1, max_length=200)
    llm_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    llm_max_tokens: int | None = Field(default=4096, ge=1, le=1_000_000)
    llm_timeout: float = Field(default=60.0, gt=0.0, le=600.0)
    llm_max_retries: int = Field(default=2, ge=0, le=10)
    llm_streaming: bool = True

    # Optional OpenRouter metadata
    llm_http_referer: str | None = None
    llm_app_title: str | None = "agentic-loop"

    # Agent execution limits
    agent_recursion_limit: int = Field(default=30, ge=2, le=500)
    agent_max_llm_calls: int = Field(default=10, ge=1, le=200)
    agent_max_tool_calls: int = Field(default=20, ge=0, le=500)
    agent_max_tool_rounds: int = Field(default=8, ge=0, le=200)
    agent_timeout_seconds: float = Field(default=120.0, gt=0.0, le=3600.0)
    agent_max_tool_result_chars: int = Field(default=12000, ge=100, le=500_000)

    # Conversation memory
    memory_enabled: bool = True
    memory_backend: Literal["inmemory"] = "inmemory"

    # LangSmith observability
    langsmith_tracing: bool = False
    langsmith_api_key: SecretStr | None = None
    langsmith_project: str = Field(default="agentic-loop", min_length=1, max_length=100)

    @field_validator("log_level", mode="before")
    @classmethod
    def normalize_log_level(cls, value: object) -> object:
        """Accept case-insensitive log level names."""
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("app_env", mode="before")
    @classmethod
    def normalize_app_env(cls, value: object) -> object:
        """Accept case-insensitive environment names."""
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("memory_backend", mode="before")
    @classmethod
    def normalize_memory_backend(cls, value: object) -> object:
        """Accept case-insensitive memory backend names."""
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("llm_api_key", "langsmith_api_key", mode="before")
    @classmethod
    def empty_secret_to_none(cls, value: object) -> object:
        """Treat blank API key strings as unset."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("llm_http_referer", "llm_app_title", mode="before")
    @classmethod
    def empty_str_to_none(cls, value: object) -> object:
        """Treat blank optional strings as unset."""
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator("llm_model", "app_name", "langsmith_project", mode="before")
    @classmethod
    def strip_required_strings(cls, value: object) -> object:
        """Strip whitespace from required string settings."""
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("llm_base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        """Validate that LLM_BASE_URL is a valid HTTP or HTTPS URL with a host."""
        cleaned = value.strip().rstrip("/")
        parsed = urlparse(cleaned)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError(
                "LLM_BASE_URL must be a valid http:// or https:// URL including a hostname "
                "(for example: https://api.openai.com/v1 or http://localhost:11434/v1)."
            )
        if parsed.query or parsed.fragment:
            raise ValueError("LLM_BASE_URL must not contain query parameters or URL fragments.")
        return cleaned

    @field_validator("llm_http_referer")
    @classmethod
    def validate_http_referer(cls, value: str | None) -> str | None:
        """Validate optional HTTP-Referer URL when supplied."""
        if value is None:
            return None
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("LLM_HTTP_REFERER must be a valid http:// or https:// URL when set.")
        return value

    @field_validator("llm_temperature", "llm_timeout", "agent_timeout_seconds")
    @classmethod
    def validate_finite_floats(cls, value: float) -> float:
        """Ensure float settings are finite numbers."""
        if not math.isfinite(value):
            raise ValueError("Value must be a finite number.")
        return value

    @property
    def llm_host(self) -> str:
        """Return the lowercase hostname portion of LLM_BASE_URL."""
        return (urlparse(self.llm_base_url).hostname or "").lower()

    def is_local_llm_endpoint(self) -> bool:
        """Return True when LLM_BASE_URL points to a local inference server."""
        return self.llm_host in _LOCAL_HOSTS

    def is_openrouter(self) -> bool:
        """Return True when LLM_BASE_URL targets OpenRouter."""
        host = self.llm_host
        return host == "openrouter.ai" or host.endswith(".openrouter.ai")

    def has_api_key(self) -> bool:
        """Return True when a non-empty LLM_API_KEY is configured."""
        return bool(self.llm_api_key and self.llm_api_key.get_secret_value().strip())

    def validate_provider_credentials(self) -> None:
        """Ensure remote providers have an API key configured.

        Local inference servers (localhost, 127.0.0.1, host.docker.internal, etc.)
        are allowed to omit LLM_API_KEY.
        """
        if not self.is_local_llm_endpoint() and not self.has_api_key():
            raise ConfigurationError(
                f"LLM_API_KEY is required for remote provider endpoint '{self.llm_base_url}'.",
                user_message=(
                    f"Missing LLM_API_KEY for remote endpoint '{self.llm_base_url}'. "
                    "Set LLM_API_KEY in your environment or .env file, or point "
                    "LLM_BASE_URL to a local model server (e.g., http://localhost:11434/v1)."
                ),
            )

    def secret_values(self) -> tuple[str, ...]:
        """Return configured secret values for log redaction (never logged directly)."""
        values: list[str] = []
        if self.llm_api_key and self.llm_api_key.get_secret_value().strip():
            values.append(self.llm_api_key.get_secret_value().strip())
        if self.langsmith_api_key and self.langsmith_api_key.get_secret_value().strip():
            values.append(self.langsmith_api_key.get_secret_value().strip())
        return tuple(values)


def configure_langsmith(settings: Settings) -> None:
    """Propagate LangSmith tracing settings into the process environment before client creation."""
    if settings.langsmith_tracing:
        os.environ["LANGSMITH_TRACING"] = "true"
        os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project
        if settings.langsmith_api_key:
            os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key.get_secret_value()
    else:
        os.environ["LANGSMITH_TRACING"] = "false"


def _format_validation_error(exc: ValidationError) -> str:
    """Convert Pydantic validation errors into actionable, secret-safe guidance."""
    lines: list[str] = ["Invalid application configuration:"]
    for err in exc.errors():
        loc = ".".join(str(part) for part in err["loc"]).upper() or "SETTINGS"
        lines.append(f"  - {loc}: {err['msg']}")
    lines.append("Check your environment variables and .env file (see .env.example).")
    return "\n".join(lines)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load and cache application settings from environment and `.env`."""
    try:
        return Settings()
    except ValidationError as exc:
        message = _format_validation_error(exc)
        raise ConfigurationError(message, user_message=message) from exc


def clear_settings_cache() -> None:
    """Clear the cached Settings instance (primarily for tests)."""
    get_settings.cache_clear()
