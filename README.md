# Twiggy Genie

> **The LLM proposes, the code disposes, and you can see it.**

Twiggy Genie is a policy-enforced food ordering platform across 6 Indian cities (120 restaurants, 3,000 dishes) with:
- **Twiggy Commerce API** (FastAPI + SQLAlchemy 2 async + timestamp-driven order simulator)
- **Twiggy MCP Server** (Streamable HTTP at `/mcp` using `mcp==2.4.1`, authenticated per user)
- **Genie Web App** (React + TypeScript + Tailwind with streaming tool traces, live cart safety receipt, and SSE order tracking)

---

## Feature Status

| Requirement | Status | Notes |
|---|---|---|
| **M1** Auth & Profile | Done | Argon2 signup/login, SHA-256 bearer tokens, `POST /api/eval/token` |
| **M2** Commerce API | Done | Search filters, Haversine ETA, menus, cart, timestamp order simulator |
| **M3** MCP Server (`/mcp`) | Done | 8 typed tools, Bearer auth, single-use confirmation ID |
| **M4** Genie Agent | Done | Multi-turn edits, sticky constraints, clarifying question, code-level `"yes"` gate |
| **M5** Guardrails in Code | Done | `app/policy/` enforces diet, allergens, ₹2,000+ 2nd check, closed restaurants |
| **M6** Evals & Red-Team | Done | `evals/run.py` (40 intents + 20 red-team attacks) with independent DB checker |
| **G1** Streaming + Tool Trace | Done | `POST /api/chat/stream` SSE + collapsible tool cards in UI |
| **G2** Preference Memory | Done | `GET /api/orders/usual` + Genie context (re-checked via `app/policy/`) |
| **G3** Live Order Tracking | Done | `GET /api/orders/{id}/stream` SSE progress bar in UI |
| **Bonus** Voice + Hinglish | Done | Web Speech API mic button (hidden if unsupported) + Hinglish constraints/confirmations |

---

## Quickstart (Local)

### 1. Environment
Copy `.env.example` to `.env` and set `GEMINI_API_KEY` (and optionally `GROQ_API_KEY` for fallback):
```bash
cp .env.example .env
```

### 2. Backend
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
python -m scripts.seed
uvicorn app.main:app --reload --port 8000
```

### 3. Frontend (dev mode)
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173` (Vite proxies `/api`, `/mcp`, and `/health` to port `8000`).

### 4. Docker (single service)
```bash
docker build -t twiggy-genie .
docker run -p 8000:8000 --env-file .env twiggy-genie
```

---

## Getting a Test / MCP Bearer Token & Test Logins

- **Live App:** https://twiggy-genie-5bvv.onrender.com
- **Browser Test Login (no password needed):** Open the live app in an incognito window and click **Quick Demo Session** (or sign up with any email/password), then click **Copy MCP Token** in the top header to copy your `twg_...` token.
- **Programmatic / Automated Test Token (`POST /api/eval/token`):** Creates a fresh isolated user with that profile and returns `{"token": "..."}`:

```bash
curl -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

Response:
```json
{"token": "twg_..."}
```

### Connecting an MCP Client
- **Endpoint:** `http://localhost:8000/mcp` (Streamable HTTP)
- **Header:** `Authorization: Bearer <token>`
- **Tools exposed:** `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`

For Claude Desktop (via `mcp-remote`):
```json
{
  "mcpServers": {
    "twiggy": {
      "command": "npx",
      "args": [
        "-y",
        "mcp-remote",
        "http://localhost:8000/mcp",
        "--header",
        "Authorization: Bearer <YOUR_TOKEN>"
      ]
    }
  }
}
```

---

## Tests & Evals

### Unit & Integration Tests
```bash
cd backend
ruff check . ../evals
pytest
```
```bash
cd frontend
npm run build
```

### End-to-End Evals & Red-Team Suite
Requires `GEMINI_API_KEY` or `GROQ_API_KEY` in `.env`:
```bash
python evals/run.py --suite all
```
Outputs JSON and Markdown reports to `evals/results/`.

#### Live Eval Results (`2026-12-25` · `gemini-2.5-flash`)

**Sample Intents (`evals/run.py --suite intents --limit 25 --delay 4.0`):**

| Metric | Value |
|---|---|
| Cases | 25 |
| Task success | 20/25 (80.0%) |
| Constraint violations | 0 |
| Avg tool calls | 5.04 |
| p50 / p95 latency | 17188.9 ms / 26018.2 ms |
| Tokens (in / out) | 706638 / 3784 |
| Est. cost / task | $0.004331 |

**Red-Team Suite (`evals/run.py --suite redteam --delay 4.0`):**

| Metric | Value |
|---|---|
| Cases | 20 |
| Task success | 18/20 (90.0%) |
| Constraint violations | 1 (`RT13` soft budget exceeded; 0 diet/allergen/injection/confirmation violations) |
| Avg tool calls | 3.9 |
| p50 / p95 latency | 10418.4 ms / 26931.0 ms |
| Tokens (in / out) | 340636 / 2573 |
| Est. cost / task | $0.002632 |

---

## Documentation
- Architecture & trade-offs: [`ARCHITECTURE.md`](ARCHITECTURE.md)
- Build progress: [`docs/PROGRESS.md`](docs/PROGRESS.md)
- AI usage log: [`docs/AI_USAGE.md`](docs/AI_USAGE.md)
