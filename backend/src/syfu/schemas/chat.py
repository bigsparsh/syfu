from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    """A single message sent to the assistant."""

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
    reply: str = Field(description="The assistant's reply.")
