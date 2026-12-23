from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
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
