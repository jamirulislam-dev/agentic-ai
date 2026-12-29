"""Environment-driven application configuration using Pydantic Settings."""

from __future__ import annotations

import json
import math
import os
from functools import lru_cache
from typing import Annotated, Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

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

    # HTTP/SSE API server (optional; unused by CLI)
    api_host: str = Field(default="127.0.0.1", min_length=1, max_length=255)
    api_port: int = Field(default=8000, ge=1, le=65535)
    api_cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    api_auth_enabled: bool = False
    api_key: SecretStr | None = None
    api_docs_enabled: bool = True
    api_max_concurrent_requests: int = Field(default=20, ge=1, le=1000)
    api_max_request_bytes: int = Field(default=512_000, ge=1024, le=10_000_000)
    api_web_ui_enabled: bool = True
    api_web_ui_dir: str = Field(default="web/dist", min_length=1, max_length=500)

    # Prompt-injection & security guardrails (additive; preserve defaults)
    security_input_sanitization: bool = True
    security_frame_tool_outputs: bool = True
    security_injection_detection_mode: Literal["off", "warn", "block"] = "warn"
    security_redact_output_secrets: bool = True
    security_max_identical_tool_calls: int = Field(default=3, ge=1, le=100)
    security_max_tool_arg_string_chars: int = Field(default=10_000, ge=50, le=500_000)
    security_allowed_tools: Annotated[list[str] | None, NoDecode] = None
    security_canary_enabled: bool = False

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

    @field_validator("security_injection_detection_mode", mode="before")
    @classmethod
    def normalize_injection_detection_mode(cls, value: object) -> object:
        """Accept case-insensitive injection detection mode names."""
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("security_allowed_tools", mode="before")
    @classmethod
    def parse_security_allowed_tools(cls, value: object) -> list[str] | None:
        """Accept unset/blank (allow all), comma-separated names, or JSON list of tool names."""
        if value is None:
            return None
        raw_items: list[object]
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return None
            if stripped.startswith("["):
                try:
                    parsed_json = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        "SECURITY_ALLOWED_TOOLS must be a JSON list or comma-separated string."
                    ) from exc
                if not isinstance(parsed_json, list):
                    raise ValueError(
                        "SECURITY_ALLOWED_TOOLS JSON value must be a list of tool names."
                    )
                raw_items = parsed_json
            else:
                raw_items = [part.strip() for part in stripped.split(",") if part.strip()]
        elif isinstance(value, (list, tuple, set, frozenset)):
            raw_items = list(value)
        else:
            raise ValueError("SECURITY_ALLOWED_TOOLS must be a list or comma-separated string.")

        tools: list[str] = []
        for item in raw_items:
            if not isinstance(item, str):
                raise ValueError("Each entry in SECURITY_ALLOWED_TOOLS must be a string.")
            cleaned = item.strip()
            if cleaned and cleaned not in tools:
                tools.append(cleaned)
        return tools or None

    @field_validator("llm_api_key", "langsmith_api_key", "api_key", mode="before")
    @classmethod
    def empty_secret_to_none(cls, value: object) -> object:
        """Treat blank API key strings as unset."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("api_cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str]:
        """Accept blank, comma-separated, or JSON-array CORS origins."""
        if value is None:
            return []
        raw_items: list[object]
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                try:
                    parsed_json = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        "API_CORS_ORIGINS must be a JSON list of URLs or a comma-separated string."
                    ) from exc
                if not isinstance(parsed_json, list):
                    raise ValueError("API_CORS_ORIGINS JSON value must be a list of origin URLs.")
                raw_items = parsed_json
            else:
                raw_items = [part.strip() for part in stripped.split(",") if part.strip()]
        elif isinstance(value, (list, tuple)):
            raw_items = list(value)
        else:
            raise ValueError("API_CORS_ORIGINS must be a list or comma-separated string.")

        origins: list[str] = []
        for item in raw_items:
            if not isinstance(item, str):
                raise ValueError("Each entry in API_CORS_ORIGINS must be a string.")
            cleaned = item.strip().rstrip("/")
            if not cleaned:
                continue
            if cleaned == "*":
                origins.append("*")
                continue
            parsed = urlparse(cleaned)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.netloc
                or parsed.path
                or parsed.query
                or parsed.fragment
            ):
                raise ValueError(
                    f"Invalid CORS origin '{cleaned}'. Expected scheme://host[:port] "
                    "(for example: http://localhost:3000) or '*'."
                )
            origins.append(cleaned)
        return origins

    @field_validator("llm_http_referer", "llm_app_title", mode="before")
    @classmethod
    def empty_str_to_none(cls, value: object) -> object:
        """Treat blank optional strings as unset."""
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator(
        "llm_model",
        "app_name",
        "langsmith_project",
        "api_host",
        "api_web_ui_dir",
        mode="before",
    )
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

    def validate_api_security(self) -> None:
        """Validate server auth configuration when starting the HTTP API."""
        if self.api_auth_enabled and not (self.api_key and self.api_key.get_secret_value().strip()):
            raise ConfigurationError(
                "API_KEY must be set when API_AUTH_ENABLED=true.",
                user_message=(
                    "API authentication is enabled (API_AUTH_ENABLED=true) but API_KEY is empty. "
                    "Set a strong API_KEY in your environment or .env file."
                ),
            )

    def secret_values(self) -> tuple[str, ...]:
        """Return configured secret values for log redaction (never logged directly)."""
        values: list[str] = []
        if self.llm_api_key and self.llm_api_key.get_secret_value().strip():
            values.append(self.llm_api_key.get_secret_value().strip())
        if self.langsmith_api_key and self.langsmith_api_key.get_secret_value().strip():
            values.append(self.langsmith_api_key.get_secret_value().strip())
        if self.api_key and self.api_key.get_secret_value().strip():
            values.append(self.api_key.get_secret_value().strip())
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
