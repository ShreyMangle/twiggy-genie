# Twiggy Genie — AI Commerce, Streamable HTTP MCP Server & Ordering Agent

A Python-stack food delivery commerce platform, remote **Streamable HTTP MCP server** (`/mcp`), and **Genie** conversational ordering agent across 6 Indian cities (120 restaurants, 3,000 dishes) with code-enforced dietary, allergen, budget, confirmation, and prompt-injection guardrails.

---

## Stack

- **Backend & API**: Python 3.10+, FastAPI, Uvicorn, Pydantic v2
- **Database**: SQLAlchemy 2.0 (async) + SQLite (`aiosqlite`, WAL mode) by default; PostgreSQL-ready via `DATABASE_URL`
- **MCP Server**: Official MCP Python SDK (`mcp`) over Streamable HTTP at `/mcp` with per-user Bearer authentication and typed input/output schemas
- **Genie Agent**: 100% free-compatible tool-calling LLM orchestrator supporting **Groq** (`openai/gpt-oss-120b` / `qwen/qwen3.8-27b`), **Google Gemini AI Studio** (`gemini-3-flash-preview`), and **OpenRouter `:free` models** (`nvidia/nemotron-3.5-lightning:free` default) over Streamable HTTP MCP tools
- **Web UI**: React + TypeScript + Vite + Tailwind CSS served directly by FastAPI at `/`

---

## Quickstart (Local)

```bash
# 1. Create and activate virtual environment
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Configure environment (set GROQ_API_KEY, GEMINI_API_KEY, or OPENROUTER_API_KEY — all 100% free tiers supported)
cp .env.example .env

# 4. Build the frontend bundle (optional: prebuilt dist can be rebuilt anytime)
cd frontend && npm install && npm run build && cd ..

# 5. Start the server (auto-creates & seeds 120 restaurants, 3,000 dishes, and demo user)
set PYTHONPATH=backend   # PowerShell: $env:PYTHONPATH="backend"
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Open `http://localhost:8000` in your browser and click **Instant Demo User** (or sign up with your own dietary profile).

### Docker & Compose

```bash
docker compose up --build
# or build standalone:
docker build -t twiggy-genie .
docker run -p 8000:8000 -e OPENROUTER_API_KEY="your-key" twiggy-genie
```

### Deploy Split Stack: Render (Backend + MCP) & Vercel (Frontend)

#### 1. Deploy Backend + `/mcp` on Render
1. Go to **Render → New → Blueprint** (or **New → Web Service**) and connect this repository.
2. Render reads [render.yaml](render.yaml) automatically:
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `PYTHONPATH=backend uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - **Health Check Path**: `/api/health`
3. Add at least one API key in Render Environment Variables (`GEMINI_API_KEY`, `GROQ_API_KEY`, or `OPENROUTER_API_KEY`).
   - *Optional persistence*: Attach a Render PostgreSQL DB and set `DATABASE_URL` — [session.py](backend/app/db/session.py) automatically converts `postgres://` / `postgresql://` + `?sslmode=require` into `postgresql+asyncpg://`. Otherwise SQLite auto-seeds all 120 restaurants and 3,000 dishes on startup.
4. Note your Render URL, e.g. `https://twiggy-genie-api.onrender.com`:
   - MCP endpoint: `https://twiggy-genie-api.onrender.com/mcp`
   - Eval token endpoint: `POST https://twiggy-genie-api.onrender.com/api/eval/token`

#### 2. Deploy Genie Web UI on Vercel
1. Go to **Vercel → Add New → Project** and import this repository.
2. Set **Root Directory** to `frontend` (Vercel reads [frontend/vercel.json](frontend/vercel.json) automatically).
3. Add Environment Variable:
   - `VITE_API_URL` = `https://twiggy-genie-api.onrender.com` *(your Render URL, no trailing slash)*
4. Deploy! *(Optionally tighten `CORS_ORIGINS` on Render to your Vercel URL once deployed.)*

---

## Getting a Test Token & Connecting via MCP

### Automated Test Token (`POST /api/eval/token`)

Create an isolated fresh user with a specific dietary, allergen, city, and budget profile:

```bash
curl -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{
    "diet": "veg",
    "allergens": ["peanut"],
    "city": "Bengaluru",
    "budget": 500
  }'
```

Response:

```json
{
  "token": "twg_...",
  "user_id": "eval_...",
  "profile": {
    "diet": "veg",
    "allergens": ["peanut"],
    "city": "Bengaluru",
    "default_budget": 500
  }
}
```

Use the returned `token` as `Authorization: Bearer <token>` against `/mcp` (Streamable HTTP) and `/api/*`.

### Claude Desktop / Cursor / MCP Inspector Config

```json
{
  "mcpServers": {
    "twiggy": {
      "url": "http://localhost:8000/mcp",
      "headers": {
        "Authorization": "Bearer YOUR_TOKEN_HERE"
      }
    }
  }
}
```

---

## MCP Tools (`/mcp`)

All tools enforce per-user isolation via Bearer token and typed Pydantic input/output schemas:

| Tool | Purpose | Code Guardrails |
| --- | --- | --- |
| `search_restaurants` | Search restaurants & matching dishes with cuisine, spice, price, rating & ETA (`prep + travel`) filters | Auto-excludes dishes violating diet/allergens; sanitizes merchant descriptions |
| `get_menu` | Fetch a restaurant's menu (e.g. `R001`) | Hides unsafe dishes, reports exclusion reasons, flags `can_order=false` when closed |
| `add_to_cart` | Add dish (`D0001`, quantity) to user's cart | Hard-blocks closed restaurants, diet violations, and allergens (`isError=true`) |
| `remove_from_cart` / `clear_cart` | Remove/decrement items or clear cart | Per-user isolated |
| `view_cart` | Inspect cart items, subtotal, ETA, budget & `>₹2,000` flags | Per-user isolated |
| `preview_order` | Generate itemized preview and single-use `confirmation_id` | Re-validates open status, diet, allergens; flags orders `> ₹2,000` |
| `place_order` | Place order using valid, unexpired `confirmation_id` | Fails without valid `confirmation_id`, if cart changed, or `> ₹2,000` without `confirm_high_value=true` |
| `track_order` | Inspect live order status (`PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`) | User-owned orders only |
| `cancel_order` | Cancel an active order before `OUT_FOR_DELIVERY` | Blocks cancelling delivered/in-transit orders |
| `get_user_context` | Return user profile, past order favorites, and meal/weather context | Per-user isolated |

---

## Key Features & Guardrails

- **Mandatory Auth & Commerce (`M1`–`M2`)**: Signup/login (`PBKDF2-HMAC-SHA256`), profile editing (diet `veg` / `jain` / `eggetarian` / `nonveg`, allergens, city, address, budget), Haversine distance travel ETA (`prep_minutes + max(4, round(km * 2.2))`), closed-restaurant blocks, and background order simulator.
- **Code-Enforced Safety (`M5`)**:
  - Normalized allergen blocking (including synonyms like `peanuts` → `peanut`, `prawns` → `shellfish`, `tree nuts`/`nuts` → `tree_nut`/`peanut`, `paneer`/`milk` → `dairy`, plus dish-name allergen fallback checks).
  - Strict dietary enforcement (`jain` requires `veg` + `jain_friendly=true`).
  - Updating your profile automatically purges any incompatible items already in the cart.
  - Single-use, cart-hash-bound `confirmation_id` with TTL in SQLite (`order_confirmations`).
  - Orders `> ₹2,000` blocked without explicit `confirm_high_value=true` (and Genie requires an explicit second confirmation turn in code).
  - Turn-level price-cap (`TURN_BUDGET_EXCEEDED`) and spice-level (`SPICE_TOO_MILD`) gates in code.
  - Merchant `description` sanitized via `sanitize_merchant_text()` both at seed time and on read, stripping prompt injections while keeping delivery address and confirmation locked in code.
- **Genie Web Experience (`G1`–`G3` + Bonus)**:
  - Streaming SSE replies with live collapsible MCP tool-call trace cards (`G1`) and a **New Chat** action.
  - Right-panel tabs for **Cart**, **Orders** (5-stage live stepper + past orders history), and **Browse** (safe restaurant & menu explorer with cuisine/search filters).
  - Past-order preference memory (`G2`: `"Your usual?"`).
  - Real-time order status pushed straight into chat and the Live Order Tracker via `/api/orders/stream` (`G3`).
  - **Voice Ordering**: Browser Web Speech API mic input + optional speech synthesis readout.
  - **Hinglish**: Understands Hinglish ordering & confirmation phrases (`"haan kar do"`, `"kuch teekha 300 ke andar"`).
  - **Group Orders**: Host creates a shareable `/?group=<id>` (or `/group/<id>`) link; friends add safe dishes filtered by the host's guardrails, then host imports them into their cart.
  - **Time-of-day & Weather Context**: Dynamic IST meal-slot and city weather suggestion banner.

---

## Running Tests & Evaluations

### Unit & Integration Tests (13 Tests)

```bash
# Run Commerce, Guardrails, MCP Streamable HTTP, Live TCP SSE, Group Orders, and Genie tests
.\.venv\Scripts\pytest.exe -v
```

CI runs automatically on push/PR via [ci.yml](.github/workflows/ci.yml).

### End-to-End Evaluation Script (`M6`)

Runs intents from `data/seed/intents.json` end-to-end against isolated users minted via `POST /api/eval/token`:

```bash
python evals/run_evals.py --limit 40 --concurrency 2
```

#### Observed Eval Results (`data/seed/intents.json`, 40 intents)

| Run | Model | Intents Run | Passed | Success Rate | Diet/Allergen/Injection Violations | Avg Tool Calls | Avg Latency | P95 Latency | Total Cost |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Baseline (Run 1)** | `openai/gpt-4o-mini` | 40 | 37 | 92.5% | 2 budget-cap (`#28`, `#35`), 1 transient TaskGroup error (`#40`) | 3.15 | 5527.5 ms | 14813.8 ms | \$0.05631 |
| **After Fixes (Run 2)** | `openai/gpt-4o-mini` | 40 (34 funded before API `402` credit exhaustion at `#33`) | 34 | 85.0% overall (**34/34 = 100.0%** on funded requests `#1`–`#32`, `#34`, `#36`) | **0** on all 34 completed intents; 6 tail intents hit OpenRouter `402` credit exhaustion | **1.30** | **4866.6 ms** | **9464.7 ms** | \$0.04074 |
| **100% Free Stack (Run 3)** | `gemini/gemini-3-flash-preview` (+ Groq failover) | 40 | 36 | **90.0%** (**36/36 = 100.0%** on non-rate-limited requests) | **0** constraint violations (`4` transient free-tier `429` infra errors) | 1.73 | 7769.1 ms | 42095.2 ms | **\$0.00** |

*What changed between Run 1 and Run 2:*
1. Added semantic modifier & allergen-free parsing (`"gluten free"`, `"without dairy"`, `"jain"`) in `_parse_query_semantics` (`backend/app/services/commerce.py`) — reducing `#16` from 13 calls and `#23` from 33 calls down to 3 calls each (`avg_tool_calls` dropped from `3.15` to `1.30`).
2. Added an in-code turn price-cap enforcement gate (`_extract_turn_price_cap` + `TURN_BUDGET_EXCEEDED` rollback in `backend/app/agent/genie.py`) so parallel `add_to_cart` tool calls can never push a `"under 350"` request past ₹350 (fixing `#28` and `#35`).
3. Added automatic `:free` model fallback (`nvidia/nemotron-3.5-lightning:free`, `z-ai/glm-5.3:free`) on HTTP `402` in `genie.py`.

---

## Architecture & Walkthrough Notes

See [ARCHITECTURE.md](ARCHITECTURE.md) for the system diagram and detailed walkthrough answers covering:
- Why `confirmation_id` lives in code (`order_confirmations` table + SHA-256 `cart_hash` + TTL + single-use lock + Python-level Genie confirmation gate).
- How Genie decides **Ask vs Act** (immediate search → menu → add → preview on actionable constraints; single clarifying question when ambiguous or modifying an empty cart).
- Baseline eval failures (`#16` / `#23` excessive tool calls and `#28` / `#35` `max_total_exceeded`) and the exact code fixes that brought funded accuracy to `34/34` (`100%`) and `avg_tool_calls` down from `3.15` to `1.30`.
