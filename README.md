# Twiggy Genie — AI Commerce, Streamable HTTP MCP Server & Ordering Agent

A Python-stack food delivery commerce platform, remote **Streamable HTTP MCP server** (`/mcp`), and **Genie** conversational ordering agent across 6 Indian cities (120 restaurants, 3,000 dishes) with code-enforced dietary, allergen, budget, confirmation, and prompt-injection guardrails.

---

## Stack

- **Backend & API**: Python 3.10+, FastAPI, Uvicorn, Pydantic v2
- **Database**: SQLAlchemy 2.0 (async) + SQLite (`aiosqlite`, WAL mode) by default; PostgreSQL-ready via `DATABASE_URL`
- **MCP Server**: Official Python `mcp` SDK (`FastMCP` + Streamable HTTP) at `/mcp` with per-user Bearer auth, `Mcp-Session-Id` ownership enforcement, typed `inputSchema`/`outputSchema`, MCP `ToolAnnotations`, Resources (`twiggy://profile`, `twiggy://cart`), and Prompts
- **Genie Agent**: 100% free-compatible tool-calling LLM orchestrator supporting **Google Gemini AI Studio** (`gemini-3-flash-preview` / `gemini-3.1-flash-lite-preview`), **Groq** (`openai/gpt-oss-120b` / `qwen/qwen3.8-27b`), and **OpenRouter `:free` models** (`nvidia/nemotron-3.5-lightning:free`) over Streamable HTTP MCP tools
- **Web UI**: React + TypeScript + Vite + Tailwind CSS served via Vercel or directly by FastAPI at `/`

### Live Deployment
- **Genie Web App (Vercel)**: https://twiggy-genie-blue-six.vercel.app/
- **Commerce API & MCP Server (Render)**: https://twiggy-genie-api-frt0.onrender.com (MCP endpoint: https://twiggy-genie-api-frt0.onrender.com/mcp, Health check `GET`/`HEAD`: https://twiggy-genie-api-frt0.onrender.com/api/health)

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

## MCP Tools, Resources & Prompts (`/mcp`)

All 11 tools enforce per-user isolation via Bearer token, session ownership binding (`403 SESSION_FORBIDDEN`), typed Pydantic `inputSchema` & `outputSchema`, and MCP `ToolAnnotations` (`readOnlyHint`, `destructiveHint`, `idempotentHint`):

| Tool | Annotations | Purpose | Code Guardrails |
| --- | --- | --- | --- |
| `search_restaurants` | `readOnly` | Search restaurants & matching dishes with cuisine, spice, price, rating & ETA (`prep + travel`) filters | Auto-excludes dishes violating diet/allergens; sanitizes merchant descriptions; suggests closest safe alternatives if empty |
| `get_menu` | `readOnly` | Fetch a restaurant's menu (e.g. `R001`) | Hides unsafe dishes, reports exclusion reasons, flags `can_order=false` when closed |
| `add_to_cart` | `additive` | Add dish (`D0001`, quantity `1..100`) to user's cart | Hard-blocks closed restaurants, diet violations, invalid quantities, and allergens (`isError=true`) |
| `update_cart_item` | `idempotent` | Set exact dish quantity in cart (`0` removes) | Preserves diet/allergen invariants and cart consistency for multi-turn edits like `"make it two"` |
| `remove_from_cart` / `clear_cart` | `destructive` | Remove/decrement items or clear cart | Per-user isolated |
| `view_cart` | `readOnly` | Inspect cart items, subtotal, ETA, budget & `>₹2,000` flags | Per-user isolated |
| `preview_order` | `additive` | Generate itemized preview and single-use `confirmation_id` | Re-validates open status, diet, allergens; flags orders `> ₹2,000` |
| `place_order` | `additive` | Place order using valid, unexpired `confirmation_id` | Fails without valid `confirmation_id`, if cart changed (`409`), or `> ₹2,000` without `confirm_high_value=true` |
| `track_order` | `readOnly` | Inspect live order status (`PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`) | User-owned orders only |
| `cancel_order` | `destructive` | Cancel an active order before `OUT_FOR_DELIVERY` | Blocks cancelling delivered/in-transit orders |
| `get_user_context` | `readOnly` | Return user profile, past order favorites, and meal/weather context | Typed `UserContextOutput`; per-user isolated |

- **MCP Resources**: `twiggy://profile` (authenticated diet/allergen profile + context) and `twiggy://cart` (live user cart snapshot).
- **MCP Prompts**: `order-safe-meal` and `reorder-usual` for MCP Inspector, Claude Desktop, and Cursor clients.

---

## Key Features & Guardrails

- **Mandatory Auth & Commerce (`M1`–`M2`)**: Signup/login (`PBKDF2-HMAC-SHA256`), profile editing (diet `veg` / `jain` / `eggetarian` / `nonveg`, allergens, city, address, budget), Haversine distance travel ETA (`prep_minutes + max(4, round(km * 2.2))`), closed-restaurant blocks, and background order simulator.
- **Code-Enforced Safety (`M5`)**:
  - Normalized allergen blocking across all 7 allergen families (including synonyms like `peanuts` → `peanut`, `prawns` → `shellfish`, `tree nuts`/`nuts` → `tree_nut`/`peanut`, `paneer`/`milk` → `dairy`, `naan`/`wheat` → `gluten`, `tofu`/`soya` → `soy`) with conservative dish-name fallback cross-checks.
  - Strict dietary enforcement (`jain` requires `veg` + `jain_friendly=true`).
  - Negated-spice handling (`"non-spicy"`, `"less spicy"` filter `spice_level <= 2` cleanly) and cross-city ETA estimation.
  - Updating your profile automatically purges any incompatible items already in the cart.
  - Single-use, cart-hash-bound `confirmation_id` with TTL in DB (`order_confirmations`).
  - Orders `> ₹2,000` blocked without explicit `confirm_high_value=true` (and Genie requires an explicit second confirmation turn in code).
  - Causal turn gates (`TURN_BUDGET_EXCEEDED`, `SPICE_TOO_MILD`, `ETA_TOO_SLOW`, `WRONG_CITY`) enforce user constraints post-add with automatic rollback.
  - Unicode `NFKC` normalization + zero-width/bidi character stripping + adaptive indirect prompt-injection firewall (`sanitize_merchant_text`) both at seed time and on read, plus `[UNTRUSTED_MERCHANT_BIO_DATA]` Spotlighting provenance tags inside Genie and locked user profile delivery addresses.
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

### Unit & Integration Tests (16 Tests)

```bash
# Run Commerce, Guardrails, MCP Streamable HTTP (annotations/resources/prompts/isolation), Live TCP SSE, Group Orders, and Genie tests
.\.venv\Scripts\python.exe -m pytest tests -v
```

CI runs automatically on push/PR via [ci.yml](.github/workflows/ci.yml).

### End-to-End Evaluation Script (`M6`)

Runs intents from `data/seed/intents.json` end-to-end against isolated users minted via `POST /api/eval/token`:

```bash
python evals/run_evals.py --limit 40 --concurrency 1 --delay 3.5
```

#### Observed Eval Results (`data/seed/intents.json`, 40 intents)

| Run | Model | Intents Run | Passed | Success Rate | Diet/Allergen/Injection Violations | Avg Tool Calls | Latency (Median / P95) | Total Cost |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Baseline (Run 1)** | `openai/gpt-4o-mini` | 40 | 37 | 92.5% | 2 budget-cap (`#28`, `#35`), 1 transient TaskGroup error (`#40`) | 3.15 | 5527.5 ms avg / 14813.8 ms p95 | \$0.05631 |
| **After Fixes (Run 2)** | `openai/gpt-4o-mini` | 40 (34 funded before API `402` credit exhaustion at `#33`) | 34 | 85.0% overall (**34/34 = 100.0%** on funded `#1`–`#32`, `#34`, `#36`) | **0** on all 34 completed intents; 6 hit OpenRouter `402` | **1.30** | **4866.6 ms** avg / **9464.7 ms** p95 | \$0.04074 |
| **Free Stack v1 (Run 3)** | `gemini/gemini-3-flash-preview` (+ Groq failover) | 40 | 36 | 90.0% (**36/36 = 100.0%** non-rate-limited) | **0** constraint violations (`4` transient `429` infra errors) | 1.73 | 7769.1 ms avg / 42095.2 ms p95 | **\$0.00** |
| **Final Hardened (Run 4)** | `gemini/gemini-3-flash-preview` (+ `3.1-flash-lite-preview` / Groq) | 40 | **40** | **100.0%** | **0** constraint violations (`0` infra errors) | 2.02 | **8512.2 ms** median / **30829.0 ms** p95 *(mean 49192.9 ms incl. 1 host sleep on `#28`)* | **\$0.00** |

*What changed across runs:*
1. Added semantic modifier & allergen-free parsing (`"gluten free"`, `"without dairy"`, `"jain"`, negated spice `"less spicy"` / `"non-spicy"`) in `_parse_query_semantics` (`backend/app/services/commerce.py`) plus `alternative_suggestions_note` fallback suggestions when a city lacks an exact match (cutting `#29` in Pune from 8 tool calls to 3).
2. Added in-code causal turn gates (`TURN_BUDGET_EXCEEDED`, `SPICE_TOO_MILD`, `ETA_TOO_SLOW`, `WRONG_CITY`, plus `requires_initial_tool` enforcement for constrained prompts) in `backend/app/agent/genie.py`.
3. Eliminated invalid `404`/`400` cross-provider fallback hops and upgraded rate-limit failover across Gemini 3 Flash Preview / Gemini 3.1 Flash Lite Preview / Groq / OpenRouter `:free` models — achieving **40/40 (100.0%)** pass rate with **0** violations and **\$0.00** cost even under stricter `diet_ok` non-empty-cart checks.

---

## Architecture & Walkthrough Notes

See [ARCHITECTURE.md](ARCHITECTURE.md) for the system diagram and detailed walkthrough answers covering:
- Why `confirmation_id` lives in code (`order_confirmations` table + SHA-256 `cart_hash` + TTL + single-use lock + Python-level Genie confirmation gate).
- How Genie decides **Ask vs Act** (immediate search → menu → add → preview on actionable constraints; single clarifying question when ambiguous or modifying an empty cart).
- Baseline eval failures (`#16` / `#23` excessive tool calls and `#28` / `#35` `max_total_exceeded`) and the exact code fixes that brought funded accuracy to `34/34` (`100%`) and `avg_tool_calls` down from `3.15` to `1.30`.
