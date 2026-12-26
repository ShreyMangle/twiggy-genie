from __future__ import annotations

import asyncio
import json
import os
import tempfile
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

_TEST_DB = Path(tempfile.gettempdir()) / f"twiggy_spa_{os.getpid()}.db"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_TEST_DB.as_posix()}"
os.environ["SIMULATOR_STEP_SECONDS"] = "2"

from app.config import get_settings  # noqa: E402

get_settings.cache_clear()

from app.main import create_app  # noqa: E402


@pytest_asyncio.fixture(scope="module")
async def live_app():
    root_app, fapp = create_app()
    ready = asyncio.Event()
    stop = asyncio.Event()

    async def _host():
        async with fapp.router.lifespan_context(fapp):
            ready.set()
            await stop.wait()

    task = asyncio.create_task(_host())
    await ready.wait()
    try:
        yield root_app
    finally:
        stop.set()
        await task
        if _TEST_DB.exists():
            try:
                _TEST_DB.unlink()
            except OSError:
                pass


@pytest.mark.asyncio
async def test_spa_bundle_demo_login_and_chat_stream_sse(live_app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=live_app), base_url="http://testserver", timeout=60.0
    ) as client:
        # 1. SPA index & health (GET + HEAD for UptimeRobot)
        h = await client.get("/api/health")
        assert h.status_code == 200
        assert h.json()["ok"] is True
        h_head = await client.head("/api/health")
        assert h_head.status_code == 200

        root = await client.get("/")
        assert root.status_code == 200
        assert "Twiggy Genie" in root.text
        root_head = await client.head("/")
        assert root_head.status_code == 200

        # 2. Seeded demo login + preferences context
        lg = await client.post("/api/auth/login", json={"email": "demo@twiggy.in", "password": "twiggy123"})
        assert lg.status_code == 200
        tok = lg.json()["token"]
        headers = {"Authorization": f"Bearer {tok}"}

        prefs = await client.get("/api/preferences", headers=headers)
        assert prefs.status_code == 200
        assert "meal_slot" in prefs.json()["context"]

        # 3. Streaming chat SSE (if an LLM API key is configured)
        s = get_settings()
        if s.openrouter_api_key or s.groq_api_key or s.gemini_api_key:
            seen_events: list[str] = []
            done_payload: dict | None = None
            async with client.stream(
                "POST",
                "/api/chat/stream",
                headers=headers,
                json={"message": "a dessert under 150"},
            ) as resp:
                assert resp.status_code == 200
                cur_evt = None
                async for line in resp.aiter_lines():
                    if line.startswith("event:"):
                        cur_evt = line[6:].strip()
                        seen_events.append(cur_evt)
                    elif line.startswith("data:") and cur_evt == "done":
                        done_payload = json.loads(line[5:].strip())
            assert "session" in seen_events
            assert "done" in seen_events
            assert done_payload is not None
            assert done_payload["cart"]["empty"] is False
            assert done_payload["cart"]["total"] <= 150
