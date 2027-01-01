from contextvars import ContextVar
from typing import Literal

from pydantic import BaseModel, Field


class Display(BaseModel):
    mode: Literal["dark", "light", "system"]
    accent: Literal["Periwinkle", "Mint", "Peach", "Rose"]
    start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    compact: bool
    collapsed: bool


references = ContextVar("memory_references", default=None)
display = ContextVar("display", default=None)


class ChatRequest(BaseModel):
    """A single message sent to the assistant."""

    display: Display | None = None
    message: str = Field(min_length=1, description="The user's message.")
    prompt_id: str | None = Field(
        default=None,
        description=(
            "Identifier of an existing chat thread. Omit it to start a new "
            "thread; the backend generates the id and returns it."
        ),
    )


class ChatResponse(BaseModel):
    """The assistant's reply for a chat thread."""

    prompt_id: str = Field(description="Identifier of the chat thread.")
    sources: list[dict[str, str]] = Field(default_factory=list)
    reply: str = Field(description="The assistant's reply.")
