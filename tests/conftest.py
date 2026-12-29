"""Shared test fixtures and deterministic fake chat model."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Sequence
from typing import Any

import pytest
from langchain_core.callbacks import (
    AsyncCallbackManagerForLLMRun,
    CallbackManagerForLLMRun,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from pydantic import ConfigDict, Field, PrivateAttr

from app.core.config import Settings, clear_settings_cache

ScriptedStep = Callable[[list[BaseMessage]], AIMessage] | Exception | AIMessage


class ScriptedChatModel(BaseChatModel):
    """Deterministic fake BaseChatModel supporting tool binding and async streaming."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    responses: list[Any] = Field(default_factory=list)
    delay_seconds: float = 0.0
    stream_chunk_size: int = 0
    _index: int = PrivateAttr(default=0)
    _recorded_calls: list[list[BaseMessage]] = PrivateAttr(default_factory=list)
    _bound_tools: list[BaseTool] = PrivateAttr(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted-fake"

    @property
    def recorded_calls(self) -> list[list[BaseMessage]]:
        """Return copies of message lists passed to each model invocation."""
        return list(self._recorded_calls)

    @property
    def bound_tools(self) -> list[BaseTool]:
        """Return tools bound via `bind_tools()`."""
        return list(self._bound_tools)

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> Runnable[Any, BaseMessage]:
        self._bound_tools = list(tools)  # type: ignore[arg-type]
        return self

    def _next_message(self, messages: list[BaseMessage]) -> AIMessage:
        self._recorded_calls.append(list(messages))
        if self._index >= len(self.responses):
            return AIMessage(content="Default fake response.")
        step = self.responses[self._index]
        self._index += 1
        if isinstance(step, Exception):
            raise step
        if callable(step):
            return step(messages)
        return step

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        msg = self._next_message(messages)
        return ChatResult(generations=[ChatGeneration(message=msg)])

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        if self.delay_seconds > 0:
            await asyncio.sleep(self.delay_seconds)
        msg = self._next_message(messages)
        return ChatResult(generations=[ChatGeneration(message=msg)])

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        if self.delay_seconds > 0:
            await asyncio.sleep(self.delay_seconds)
        msg = self._next_message(messages)

        if self.stream_chunk_size > 0 and isinstance(msg.content, str) and msg.content:
            text = msg.content
            for i in range(0, len(text), self.stream_chunk_size):
                piece = text[i : i + self.stream_chunk_size]
                chunk = AIMessageChunk(content=piece)
                if run_manager:
                    await run_manager.on_llm_new_token(piece, chunk=chunk)
                yield ChatGenerationChunk(message=chunk)
            if msg.tool_calls:
                yield ChatGenerationChunk(
                    message=AIMessageChunk(
                        content="",
                        tool_calls=msg.tool_calls,
                        invalid_tool_calls=msg.invalid_tool_calls,
                    )
                )
            return

        chunk = AIMessageChunk(
            content=msg.content,
            tool_calls=msg.tool_calls,
            invalid_tool_calls=msg.invalid_tool_calls,
        )
        if run_manager and isinstance(msg.content, str) and msg.content:
            await run_manager.on_llm_new_token(msg.content, chunk=chunk)
        yield ChatGenerationChunk(message=chunk)


@pytest.fixture(autouse=True)
def reset_settings_cache() -> None:
    """Keep cached settings isolated across tests."""
    clear_settings_cache()


@pytest.fixture
def base_settings() -> Settings:
    """Return a clean, local-friendly Settings instance ignoring any local `.env` file."""
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="test",
        log_level="WARNING",
        llm_base_url="http://localhost:11434/v1",
        llm_api_key=None,
        llm_model="test-model",
        agent_recursion_limit=30,
        agent_max_llm_calls=10,
        agent_max_tool_calls=20,
        agent_max_tool_rounds=8,
        agent_timeout_seconds=10.0,
        agent_max_tool_result_chars=500,
        memory_enabled=True,
        memory_backend="inmemory",
        langsmith_tracing=False,
    )
