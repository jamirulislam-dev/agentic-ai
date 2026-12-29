"""Request schemas for invoking the agent service."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class AgentRequest(BaseModel):
    """Validated user request passed to the agent service."""

    message: str = Field(min_length=1, max_length=100_000)
    thread_id: str | None = Field(default=None, max_length=200)

    @field_validator("message")
    @classmethod
    def validate_non_blank_message(cls, value: str) -> str:
        """Reject whitespace-only user messages."""
        stripped = value.strip()
        if not stripped:
            raise ValueError("Message must not be empty or whitespace only.")
        return stripped

    @field_validator("thread_id")
    @classmethod
    def normalize_thread_id(cls, value: str | None) -> str | None:
        """Convert blank thread IDs to None so a new ID is generated."""
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None
