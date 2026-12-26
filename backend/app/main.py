from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes_auth import router as auth_router
from app.api.routes_chat import router as chat_router
from app.api.routes_commerce import router as commerce_router
from app.config import FRONTEND_DIST_DIR, get_settings
from app.db.seed import init_and_seed
from app.db.session import engine
from app.mcp_server import (
    AuthenticatedMCPASGI,
    MCPRouterASGI,
    create_mcp_session_manager,
)
from app.services.simulator import simulator_loop


def create_app() -> tuple[MCPRouterASGI, FastAPI]:
    session_manager = create_mcp_session_manager()
    mcp_asgi = AuthenticatedMCPASGI(session_manager)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await init_and_seed()
        stop_event = asyncio.Event()
        sim_task = asyncio.create_task(simulator_loop(stop_event))
        try:
            async with session_manager.run():
                yield
        finally:
            stop_event.set()
            sim_task.cancel()
            try:
                await sim_task
            except asyncio.CancelledError:
                pass
            await engine.dispose()

    fapp = FastAPI(
        title="Twiggy Commerce, MCP & Genie Agent",
        version="1.0.0",
        lifespan=lifespan,
    )

    settings = get_settings()
    raw_origins = [o.strip() for o in (settings.cors_origins or "*").split(",") if o.strip()]
    allow_origins = raw_origins or ["*"]

    fapp.add_middleware(
        CORSMiddleware,
        allow_origins=allow_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Mcp-Session-Id"],
    )

    fapp.include_router(auth_router)
    fapp.include_router(commerce_router)
    fapp.include_router(chat_router)

    @fapp.get("/api/health")
    @fapp.head("/api/health", include_in_schema=False)
    async def health() -> dict:
        return {"ok": True, "service": "twiggy-genie", "mcp_endpoint": "/mcp"}

    if (FRONTEND_DIST_DIR / "assets").exists():
        fapp.mount(
            "/assets",
            StaticFiles(directory=str(FRONTEND_DIST_DIR / "assets")),
            name="frontend-assets",
        )

    @fapp.get("/{full_path:path}")
    @fapp.head("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path == "mcp":
            return {"ok": False, "error": "NOT_FOUND"}
        index_file = FRONTEND_DIST_DIR / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return {
            "ok": True,
            "message": "Twiggy Genie API & MCP server running. Build frontend/ to serve web UI at /.",
            "docs": "/docs",
            "mcp": "/mcp",
        }

    root = MCPRouterASGI(fapp, mcp_asgi)
    fapp.state.asgi_app = root
    return root, fapp


app, fastapi_app = create_app()
