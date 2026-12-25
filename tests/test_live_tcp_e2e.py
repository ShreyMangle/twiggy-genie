from __future__ import annotations

import asyncio
import json
import os
import socket
import tempfile
from pathlib import Path

import httpx
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.config import get_settings


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.mark.asyncio
async def test_live_tcp_uvicorn_mcp_and_sse_order_stream():
    tmp_db = Path(tempfile.gettempdir()) / f"twiggy_tcp_{os.getpid()}.db"
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{tmp_db.as_posix()}"
    os.environ["SIMULATOR_STEP_SECONDS"] = "2"
    get_settings.cache_clear()

    from app.main import create_app

    root_app, _ = create_app()
    port = _free_port()
    config = uvicorn.Config(root_app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    srv_task = asyncio.create_task(server.serve())

    base = f"http://127.0.0.1:{port}"
    try:
        # Wait until Uvicorn accepts connections
        async with httpx.AsyncClient(base_url=base, timeout=10.0) as client:
            for _ in range(40):
                try:
                    r = await client.get("/api/health")
                    if r.status_code == 200:
                        break
                except Exception:
                    await asyncio.sleep(0.15)
            else:
                pytest.fail("Live Uvicorn server failed to start")

            # 1. Verify SPA served at /
            spa = await client.get("/")
            assert spa.status_code == 200
            assert "Twiggy Genie" in spa.text

            # 2. Mint eval token
            tok = (
                await client.post(
                    "/api/eval/token",
                    json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
                )
            ).json()["token"]

            # 3. Connect to real TCP SSE /api/orders/stream
            sse_events: list[dict] = []

            async def _sse_listener():
                async with client.stream("GET", f"/api/orders/stream?token={tok}", timeout=15.0) as resp:
                    assert resp.status_code == 200
                    cur_evt = None
                    async for line in resp.aiter_lines():
                        if line.startswith("event:"):
                            cur_evt = line[6:].strip()
                        elif line.startswith("data:") and cur_evt == "order_status":
                            evt = json.loads(line[5:].strip())
                            sse_events.append(evt)
                            if evt.get("status") == "ACCEPTED":
                                break

            sse_task = asyncio.create_task(_sse_listener())
            await asyncio.sleep(0.3)

            # 4. Connect real MCP client over TCP to /mcp and place an order
            mcp_http = httpx.AsyncClient(headers={"Authorization": f"Bearer {tok}"}, timeout=20.0)
            async with mcp_http:
                async with streamable_http_client(f"{base}/mcp", http_client=mcp_http) as (r_s, w_s, _):
                    async with ClientSession(r_s, w_s) as mcp_sess:
                        await mcp_sess.initialize()
                        menu = await mcp_sess.call_tool("get_menu", {"restaurant_id": "R001"})
                        assert not menu.isError
                        add_ok = await mcp_sess.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
                        assert not add_ok.isError
                        prev = await mcp_sess.call_tool("preview_order", {})
                        conf_id = json.loads(prev.content[0].text)["confirmation_id"]
                        placed = await mcp_sess.call_tool("place_order", {"confirmation_id": conf_id})
                        assert not placed.isError
                        assert json.loads(placed.content[0].text)["status"] == "PLACED"

            # 5. Wait for background simulator to push PLACED -> ACCEPTED over real TCP SSE
            await asyncio.wait_for(sse_task, timeout=10.0)
            statuses = [e["status"] for e in sse_events]
            assert "PLACED" in statuses and "ACCEPTED" in statuses
    finally:
        server.should_exit = True
        await srv_task
        if tmp_db.exists():
            try:
                tmp_db.unlink()
            except OSError:
                pass
