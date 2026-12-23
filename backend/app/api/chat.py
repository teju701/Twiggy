import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.llm import LLMError
from app.agent.loop import get_chat_session_for_user, run_chat_turn
from app.api.deps import get_current_user
from app.api.schemas import ChatRequest, ChatResponse, ChatSessionOut, ToolTraceOut
from app.db import get_db
from app.models.user import User

router = APIRouter(prefix="/api/chat", tags=["chat"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


def _sse_frame(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@router.post("", response_model=ChatResponse)
async def chat_turn(
    payload: ChatRequest, user: CurrentUser, session: DbSession
) -> ChatResponse:
    """Run one multi-turn Genie agent turn for the authenticated user."""
    try:
        res = await run_chat_turn(
            session,
            user,
            message=payload.message,
            session_id=payload.session_id,
        )
    except LLMError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return ChatResponse(
        session_id=res.session_id,
        reply=res.reply,
        tool_traces=[
            ToolTraceOut(tool=t.tool, arguments=t.arguments, result=t.result)
            for t in res.tool_traces
        ],
        session_constraints=res.session_constraints,
        pending_confirmation_id=res.pending_confirmation_id,
        awaiting_confirmation=res.awaiting_confirmation,
        awaiting_high_value_confirmation=res.awaiting_high_value_confirmation,
        input_tokens=res.input_tokens,
        output_tokens=res.output_tokens,
        model=res.model,
    )


@router.post("/stream")
async def chat_turn_stream(
    payload: ChatRequest, user: CurrentUser, session: DbSession
) -> StreamingResponse:
    """Stream Genie tool calls, tool results, and reply over SSE."""
    queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()

    async def _on_event(event: str, data: dict[str, Any]) -> None:
        await queue.put((event, data))

    async def _runner() -> None:
        try:
            res = await run_chat_turn(
                session,
                user,
                message=payload.message,
                session_id=payload.session_id,
                on_event=_on_event,
            )
            await queue.put(
                (
                    "done",
                    {
                        "session_id": res.session_id,
                        "reply": res.reply,
                        "session_constraints": res.session_constraints,
                        "pending_confirmation_id": res.pending_confirmation_id,
                        "awaiting_confirmation": res.awaiting_confirmation,
                        "awaiting_high_value_confirmation": res.awaiting_high_value_confirmation,
                    },
                )
            )
        except LLMError as exc:
            await queue.put(("error", {"detail": str(exc)}))
        finally:
            await queue.put(None)

    async def _event_generator() -> AsyncIterator[str]:
        task = asyncio.create_task(_runner())
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                ev, data = item
                yield _sse_frame(ev, data)
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(_event_generator(), media_type="text/event-stream")


@router.get("/{session_id}", response_model=ChatSessionOut)
async def get_chat_session(
    session_id: str, user: CurrentUser, session: DbSession
) -> ChatSessionOut:
    """Retrieve a user's chat session history and sticky constraints."""
    chat = await get_chat_session_for_user(session, user.id, session_id)
    if chat is None:
        raise HTTPException(status_code=404, detail="Chat session not found")
    return ChatSessionOut(
        session_id=chat.id,
        session_constraints=chat.session_constraints,
        pending_confirmation_id=chat.pending_confirmation_id,
        messages=chat.messages,
    )
