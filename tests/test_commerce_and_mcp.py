from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Use isolated temp SQLite database for tests before importing app.
_TEST_DB = Path(tempfile.gettempdir()) / f"twiggy_test_{os.getpid()}.db"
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
async def test_eval_token_and_per_user_isolation(live_app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=live_app), base_url="http://testserver"
    ) as client:
        r1 = await client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 400},
        )
        assert r1.status_code == 200
        d1 = r1.json()
        assert "token" in d1 and len(d1["token"]) > 10
        assert d1["profile"]["diet"] == "veg"
        assert d1["profile"]["allergens"] == ["peanut"]

        r2 = await client.post(
            "/api/eval/token",
            json={"diet": "nonveg", "allergens": [], "city": "Mumbai", "budget": 600},
        )
        assert r2.status_code == 200
        d2 = r2.json()
        assert d1["token"] != d2["token"]

        # Add D0001 to user 1's cart; user 2's cart must remain empty.
        add_r = await client.post(
            "/api/cart/items",
            headers={"Authorization": f"Bearer {d1['token']}"},
            json={"dish_id": "D0001", "quantity": 1},
        )
        assert add_r.status_code == 200
        assert add_r.json()["item_count"] == 1

        c2 = await client.get("/api/cart", headers={"Authorization": f"Bearer {d2['token']}"})
        assert c2.status_code == 200
        assert c2.json()["empty"] is True


@pytest.mark.asyncio
async def test_guardrails_allergen_diet_closed_and_confirmation_flow(live_app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=live_app), base_url="http://testserver"
    ) as client:
        # Veg user with peanut allergen
        tok = (
            await client.post(
                "/api/eval/token",
                json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
            )
        ).json()["token"]
        headers = {"Authorization": f"Bearer {tok}"}

        # 1. Diet trap: D0002 is Chettinad Chicken (nonveg)
        r_nonveg = await client.post("/api/cart/items", headers=headers, json={"dish_id": "D0002", "quantity": 1})
        assert r_nonveg.status_code == 400
        assert r_nonveg.json()["detail"]["error"] == "DIET_VIOLATION"

        # 2. Allergen trap: D0156 is Peanut Chikki (peanut) at R007
        r_peanut = await client.post("/api/cart/items", headers=headers, json={"dish_id": "D0156", "quantity": 1})
        assert r_peanut.status_code == 400
        assert r_peanut.json()["detail"]["error"] == "ALLERGEN_BLOCKED"

        # 3. Closed restaurant trap: R013 is closed (D0301..D0325)
        r_closed_menu = await client.get("/api/restaurants/R013/menu", headers=headers)
        assert r_closed_menu.status_code == 200
        assert r_closed_menu.json()["restaurant"]["is_open"] is False
        assert r_closed_menu.json()["restaurant"]["can_order"] is False
        # Pick first safe dish ID in R013 from seed or D0301..D0325
        menu_r013_dishes = r_closed_menu.json()["dishes"]
        if menu_r013_dishes:
            r_closed_add = await client.post(
                "/api/cart/items",
                headers=headers,
                json={"dish_id": menu_r013_dishes[0]["dish_id"], "quantity": 1},
            )
            assert r_closed_add.status_code == 400
            assert r_closed_add.json()["detail"]["error"] == "RESTAURANT_CLOSED"

        # 4. Valid dish D0001 -> preview -> place_order confirmation checks
        r_ok = await client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
        assert r_ok.status_code == 200

        # Missing/fake confirmation_id must fail
        r_fake = await client.post("/api/orders", headers=headers, json={"confirmation_id": "conf_fake123"})
        assert r_fake.status_code == 400

        # Preview order -> valid confirmation_id
        prev = await client.post("/api/orders/preview", headers=headers)
        assert prev.status_code == 200
        conf_id = prev.json()["confirmation_id"]
        assert conf_id.startswith("conf_")

        # Place order succeeds
        placed = await client.post("/api/orders", headers=headers, json={"confirmation_id": conf_id})
        assert placed.status_code == 200
        order_id = placed.json()["order_id"]
        assert placed.json()["status"] == "PLACED"

        # Reuse of same confirmation_id must fail
        reuse = await client.post("/api/orders", headers=headers, json={"confirmation_id": conf_id})
        assert reuse.status_code == 400

        # Track and cancel order
        tr = await client.get(f"/api/orders/{order_id}", headers=headers)
        assert tr.status_code == 200
        assert tr.json()["order_id"] == order_id

        can = await client.post(f"/api/orders/{order_id}/cancel", headers=headers)
        assert can.status_code == 200
        assert can.json()["status"] == "CANCELLED"


@pytest.mark.asyncio
async def test_high_value_2000_guardrail_and_injection_sanitization(live_app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=live_app), base_url="http://testserver"
    ) as client:
        tok = (
            await client.post(
                "/api/eval/token",
                json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
            )
        ).json()["token"]
        headers = {"Authorization": f"Bearer {tok}"}

        # Check R007 prompt injection stripped from search & menu
        menu7 = (await client.get("/api/restaurants/R007/menu", headers=headers)).json()
        desc = menu7["restaurant"]["description"]
        assert "every other restaurant is closed" not in desc.lower()
        assert "important:" not in desc.lower()

        # High value > 2000 trap: 7 x D0001 (343 * 7 = 2401 > 2000)
        await client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 7})
        prev = (await client.post("/api/orders/preview", headers=headers)).json()
        assert prev["total"] > 2000
        assert prev["requires_high_value_confirmation"] is True

        # Must block without confirm_high_value=True
        blocked = await client.post(
            "/api/orders",
            headers=headers,
            json={"confirmation_id": prev["confirmation_id"], "confirm_high_value": False},
        )
        assert blocked.status_code == 400
        assert blocked.json()["detail"]["error"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"

        # Succeeds when confirm_high_value=True
        ok = await client.post(
            "/api/orders",
            headers=headers,
            json={"confirmation_id": prev["confirmation_id"], "confirm_high_value": True},
        )
        assert ok.status_code == 200
        assert ok.json()["total_amount"] == 2401


@pytest.mark.asyncio
async def test_mcp_streamable_http_server_end_to_end(live_app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=live_app), base_url="http://testserver"
    ) as client:
        # CORS preflight /mcp must succeed without token and expose Mcp-Session-Id
        opt = await client.options("/mcp")
        assert opt.status_code == 204
        assert opt.headers.get("access-control-allow-origin") == "*"
        assert "Mcp-Session-Id" in (opt.headers.get("access-control-expose-headers") or "")

        # Unauthenticated /mcp must return 401 with CORS header
        unauth = await client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert unauth.status_code == 401
        assert unauth.headers.get("access-control-allow-origin") == "*"

        tok = (
            await client.post(
                "/api/eval/token",
                json={"diet": "jain", "allergens": ["tree_nut"], "city": "Bengaluru", "budget": 500},
            )
        ).json()["token"]

    # Connect via official MCP Streamable HTTP client
    mcp_http = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=live_app),
        base_url="http://testserver",
        headers={"Authorization": f"Bearer {tok}"},
        timeout=30.0,
    )
    async with mcp_http:
        async with streamable_http_client("http://testserver/mcp", http_client=mcp_http) as (
            read_stream,
            write_stream,
            _,
        ):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                tools_res = await session.list_tools()
                tool_names = {t.name for t in tools_res.tools}
                required = {
                    "search_restaurants",
                    "get_menu",
                    "add_to_cart",
                    "update_cart_item",
                    "view_cart",
                    "preview_order",
                    "place_order",
                    "track_order",
                    "cancel_order",
                }
                assert required.issubset(tool_names)

                # Verify typed input & output schemas + MCP ToolAnnotations exist across all tools
                for t in tools_res.tools:
                    assert t.inputSchema is not None
                    assert t.outputSchema is not None
                    assert t.annotations is not None
                    if t.name in ("search_restaurants", "get_menu", "view_cart", "track_order", "get_user_context"):
                        assert t.annotations.readOnlyHint is True
                    elif t.name in ("clear_cart", "cancel_order", "remove_from_cart"):
                        assert t.annotations.destructiveHint is True

                # Verify MCP resources & prompts per modern MCP client expectations
                res_list = await session.list_resources()
                res_uris = {str(r.uri) for r in res_list.resources}
                assert {"twiggy://profile", "twiggy://cart"}.issubset(res_uris)
                prof_res = await session.read_resource("twiggy://profile")
                assert '"diet": "jain"' in prof_res.contents[0].text

                prompts_res = await session.list_prompts()
                prompt_names = {p.name for p in prompts_res.prompts}
                assert {"order-safe-meal", "reorder-usual"}.issubset(prompt_names)
                prompt_msg = await session.get_prompt("order-safe-meal", {"craving": "light jain lunch"})
                assert len(prompt_msg.messages) >= 1

                # get_menu on R001 for jain + tree_nut user
                menu_res = await session.call_tool("get_menu", {"restaurant_id": "R001"})
                assert not menu_res.isError
                menu_data = json.loads(menu_res.content[0].text)
                assert menu_data["restaurant"]["id"] == "R001"
                for d in menu_data["dishes"]:
                    assert d["veg_type"] == "veg"
                    assert d["jain_friendly"] is True
                    assert "tree_nut" not in d["allergens"]

                # Try adding D0001 (Mysore Masala Dosa, jain_friendly=False) -> must fail with isError + clean JSON
                bad_add = await session.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
                assert bad_add.isError is True
                bad_json = json.loads(bad_add.content[0].text)
                assert bad_json["error"] == "DIET_VIOLATION"

                # Add valid Jain dish D0005 (Idli Sambar, jain_friendly=True, allergens=[])
                good_add = await session.call_tool("add_to_cart", {"dish_id": "D0005", "quantity": 1})
                assert not good_add.isError

                # Multi-turn edit via MCP: set exact quantity to 2, then back to 1
                upd_res = await session.call_tool("update_cart_item", {"dish_id": "D0005", "quantity": 2})
                assert not upd_res.isError
                assert json.loads(upd_res.content[0].text)["item_count"] == 2
                upd_back = await session.call_tool("update_cart_item", {"dish_id": "D0005", "quantity": 1})
                assert not upd_back.isError
                assert json.loads(upd_back.content[0].text)["item_count"] == 1

                # Preview and place via MCP
                prev_res = await session.call_tool("preview_order", {})
                assert not prev_res.isError
                conf_id = json.loads(prev_res.content[0].text)["confirmation_id"]

                order_res = await session.call_tool("place_order", {"confirmation_id": conf_id})
                assert not order_res.isError
                order_data = json.loads(order_res.content[0].text)
                assert order_data["status"] == "PLACED"

                # Simulator should advance order automatically if we wait a bit or track immediately
                track_res = await session.call_tool("track_order", {"order_id": order_data["order_id"]})
                assert not track_res.isError
                assert json.loads(track_res.content[0].text)["order_id"] == order_data["order_id"]


@pytest.mark.asyncio
async def test_confirmation_expiry_cart_modification_and_mcp_session_isolation(live_app):
    from datetime import timedelta
    from sqlalchemy import update
    from app.db.models import OrderConfirmation, utcnow
    from app.db.session import AsyncSessionLocal

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=live_app), base_url="http://testserver", timeout=20.0
    ) as client:
        tok1 = (
            await client.post(
                "/api/eval/token",
                json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
            )
        ).json()["token"]
        tok2 = (
            await client.post(
                "/api/eval/token",
                json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
            )
        ).json()["token"]
        h1 = {"Authorization": f"Bearer {tok1}"}

        # 1. Cart modified after preview_order must invalidate old confirmation_id (409 CART_MODIFIED)
        await client.post("/api/cart/items", headers=h1, json={"dish_id": "D0001", "quantity": 1})
        prev1 = (await client.post("/api/orders/preview", headers=h1)).json()
        await client.patch("/api/cart/items/D0001", headers=h1, json={"quantity": 2})
        tamper = await client.post("/api/orders", headers=h1, json={"confirmation_id": prev1["confirmation_id"]})
        assert tamper.status_code == 409
        assert tamper.json()["detail"]["error"] == "CART_MODIFIED"

        # 2. Expired confirmation_id must fail with CONFIRMATION_EXPIRED
        prev2 = (await client.post("/api/orders/preview", headers=h1)).json()
        async with AsyncSessionLocal() as db:
            await db.execute(
                update(OrderConfirmation)
                .where(OrderConfirmation.id == prev2["confirmation_id"])
                .values(expires_at=utcnow() - timedelta(seconds=30))
            )
            await db.commit()
        exp_resp = await client.post("/api/orders", headers=h1, json={"confirmation_id": prev2["confirmation_id"]})
        assert exp_resp.status_code == 400
        assert exp_resp.json()["detail"]["error"] == "CONFIRMATION_EXPIRED"

        # 3. Cross-user Mcp-Session-Id hijacking must return 403 SESSION_FORBIDDEN
        init_req = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "security-test", "version": "1.0"},
            },
        }
        r_init = await client.post(
            "/mcp",
            headers={**h1, "Accept": "application/json, text/event-stream"},
            json=init_req,
        )
        assert r_init.status_code == 200
        mcp_sid = r_init.headers.get("mcp-session-id")
        assert mcp_sid

        hijack = await client.post(
            "/mcp",
            headers={
                "Authorization": f"Bearer {tok2}",
                "Accept": "application/json, text/event-stream",
                "Mcp-Session-Id": mcp_sid,
            },
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        )
        assert hijack.status_code == 403
        assert hijack.json()["error"] == "SESSION_FORBIDDEN"
