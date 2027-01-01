import json
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import StreamingResponse

from syfu.agents.agent import forget_thread, get_llm, new_prompt_id, run_agent, stream_agent
from syfu.schemas.chat import ChatRequest, ChatResponse, display, references

chat_router = APIRouter(prefix="/chat", tags=["chat"])


def require_model():
    try:
        get_llm()
    except (ValueError, IndexError) as exc:
        raise HTTPException(503, "Chat unavailable. Configure Gemini credentials and models.") from exc


def _resolve_prompt_id(prompt_id: str | None) -> str:
    """Return an existing thread id, or generate a new one for a new thread."""
    if prompt_id is None or not prompt_id.strip():
        return new_prompt_id()

    try:
        return str(UUID(prompt_id.strip()))
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid prompt_id: {err}",
        ) from err


@chat_router.post("", response_model=ChatResponse)
async def chat(payload: ChatRequest):
    """Send a message and get the full assistant reply.

    Omit ``prompt_id`` to start a new thread; the response contains the
    generated id for continuing the conversation.
    """
    prompt_id = _resolve_prompt_id(payload.prompt_id)
    require_model()
    sources = []
    source_token = references.set(sources)
    token = display.set(payload.display)
    try:
        reply = await run_agent(payload.message, prompt_id)
    finally:
        references.reset(source_token)
        display.reset(token)
    return ChatResponse(prompt_id=prompt_id, reply=reply, sources=sources)


@chat_router.post("/stream")
async def chat_stream(payload: ChatRequest):
    """Send a message and receive the reply as a stream of NDJSON events.

    Each line is a JSON object with a ``type`` of ``meta``, ``token``,
    ``tool``, ``status``, ``done`` or ``error``.
    """
    prompt_id = _resolve_prompt_id(payload.prompt_id)

    require_model()

    async def event_stream():
        display.set(payload.display)
        try:
            async for event in stream_agent(payload.message, prompt_id):
                yield json.dumps(event) + "\n"
        except Exception:
            yield json.dumps({"type": "error", "detail": "Chat failed. Check the model configuration."}) + "\n"

    return StreamingResponse(
        event_stream(),
        media_type="application/x-ndjson",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@chat_router.delete("/{prompt_id}")
async def delete_thread(prompt_id: UUID):
    await forget_thread(str(prompt_id))
    return {"deleted": True}
