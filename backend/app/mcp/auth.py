import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from contextvars import ContextVar

from sqlalchemy.ext.asyncio import AsyncSession
from starlette.types import ASGIApp, Receive, Scope, Send

from app.db import get_db, get_sessionmaker
from app.models.user import User
from app.services.auth_service import authenticate_bearer_token

_current_mcp_user: ContextVar[User | None] = ContextVar("current_mcp_user", default=None)
_db_override_provider: Callable[[], AsyncIterator[AsyncSession]] | None = None


def set_mcp_db_override(
    provider: Callable[[], AsyncIterator[AsyncSession]] | None,
) -> None:
    """Allow FastAPI app dependency overrides (used in tests) to feed MCP sessions."""
    global _db_override_provider
    _db_override_provider = provider


@asynccontextmanager
async def mcp_db_session() -> AsyncIterator[AsyncSession]:
    """Yield an AsyncSession for MCP auth and tool execution."""
    if _db_override_provider is not None:
        gen = _db_override_provider()
        session = await anext(gen)
        try:
            yield session
        finally:
            await gen.aclose()
        return

    session_factory = get_sessionmaker()
    async with session_factory() as session:
        yield session


def get_mcp_user() -> User:
    """Return the authenticated User for the current MCP request."""
    user = _current_mcp_user.get()
    if user is None:
        raise RuntimeError("MCP request is not authenticated")
    return user


async def _send_unauthorized(send: Send, detail: str) -> None:
    body = json.dumps({"detail": detail}).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": 401,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class MCPBearerAuthMiddleware:
    """ASGI middleware enforcing per-user Bearer token auth on /mcp."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        auth_raw = headers.get(b"authorization", b"").decode("latin-1")
        if not auth_raw.lower().startswith("bearer "):
            await _send_unauthorized(send, "Missing or invalid Authorization header")
            return

        raw_token = auth_raw.split(" ", 1)[1].strip()
        async with mcp_db_session() as session:
            user = await authenticate_bearer_token(session, raw_token)

        if user is None:
            await _send_unauthorized(send, "Invalid or expired bearer token")
            return

        token_ctx = _current_mcp_user.set(user)
        try:
            if scope.get("path") == "/mcp/":
                scope = {**scope, "path": "/mcp", "raw_path": b"/mcp"}
            await self.app(scope, receive, send)
        finally:
            _current_mcp_user.reset(token_ctx)


_KEEP_REF = get_db
