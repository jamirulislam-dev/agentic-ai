"""Provider-independent OpenAI-compatible LLM adapter factory."""

from __future__ import annotations

from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from app.core.config import Settings


def _build_default_headers(settings: Settings) -> dict[str, str] | None:
    """Return provider-specific headers only when appropriate for the target provider."""
    if not settings.is_openrouter():
        return None

    headers: dict[str, str] = {}
    if settings.llm_http_referer:
        headers["HTTP-Referer"] = settings.llm_http_referer
    if settings.llm_app_title:
        headers["X-Title"] = settings.llm_app_title
    return headers or None


def create_llm(settings: Settings) -> ChatOpenAI:
    """Create a configured ChatOpenAI instance for any OpenAI-compatible endpoint.

    Raises:
        ConfigurationError: If a remote endpoint is configured without LLM_API_KEY.
    """
    settings.validate_provider_credentials()

    api_key: SecretStr = settings.llm_api_key if settings.llm_api_key else SecretStr("local")
    headers = _build_default_headers(settings)

    kwargs: dict[str, object] = {
        "model": settings.llm_model,
        "base_url": settings.llm_base_url.rstrip("/"),
        "api_key": api_key,
        "temperature": settings.llm_temperature,
        "timeout": settings.llm_timeout,
        "max_retries": settings.llm_max_retries,
        "streaming": settings.llm_streaming,
    }
    if settings.llm_max_tokens is not None:
        kwargs["max_tokens"] = settings.llm_max_tokens
    if headers is not None:
        kwargs["default_headers"] = headers

    return ChatOpenAI(**kwargs)
