from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.routing import Route

from app.api.auth import router as auth_router
from app.api.catalog import router as catalog_router
from app.api.chat import router as chat_router
from app.api.commerce import router as commerce_router
from app.config import get_settings
from app.mcp import build_mcp_asgi_app, mcp_server


def _resolve_frontend_dist() -> Path | None:
    """Locate built frontend assets in local or container layouts."""
    candidates = [
        Path(__file__).resolve().parents[2] / "frontend" / "dist",
        Path("/app/frontend/dist"),
    ]
    for path in candidates:
        if path.is_dir() and (path / "index.html").is_file():
            return path
    return None


def create_app() -> FastAPI:
    """Build and configure the FastAPI application with REST and /mcp routes."""
    settings = get_settings()
    mcp_asgi = build_mcp_asgi_app()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with mcp_server.session_manager.run():
            yield

    application = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
    application.include_router(auth_router)
    application.include_router(catalog_router)
    application.include_router(commerce_router)
    application.include_router(chat_router)
    application.router.routes.append(Route("/mcp", endpoint=mcp_asgi))
    application.router.routes.append(Route("/mcp/", endpoint=mcp_asgi))

    @application.get("/health")
    async def health() -> dict[str, str]:
        """Liveness check endpoint."""
        return {"status": "ok"}

    frontend_dist = _resolve_frontend_dist()
    if frontend_dist is not None:
        assets_dir = frontend_dist / "assets"
        if assets_dir.is_dir():
            application.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @application.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str) -> FileResponse:
            """Serve the React SPA for non-API routes."""
            if full_path.startswith(("api/", "mcp", "health", "docs", "openapi.json")):
                raise HTTPException(status_code=404, detail="Not found")
            candidate = (frontend_dist / full_path).resolve()
            if (
                full_path
                and candidate.is_file()
                and candidate.is_relative_to(frontend_dist.resolve())
            ):
                return FileResponse(candidate)
            return FileResponse(frontend_dist / "index.html")

    return application


app = create_app()
