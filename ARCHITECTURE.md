# Architecture — Twiggy Genie

## System Overview

```mermaid
flowchart LR
    UI["React + Vite SPA"] -->|"/api/* (REST + SSE)"| API["FastAPI App"]
    MCPClient["External MCP Client (Claude / Cursor / Inspector)"] -->|"/mcp (Streamable HTTP + Bearer)"| MCP["MCPServer (mcp==2.4.1)"]
    API --> Agent["Genie Agent Loop (app/agent/)"]
    Agent --> Services["Catalog & Commerce Services"]
    MCP --> Services
    API --> Services
    Services --> Policy["Policy Engine (app/policy/)"]
    Services --> Sim["Order Simulator (app/simulator/)"]
    Services --> Repos["User-Scoped Repositories"]
    Repos --> DB[("PostgreSQL / SQLite")]
```

All three entry points — REST (`/api`), MCP (`/mcp`), and Genie (`app/agent/`) — pass through the same `app/services/` and `app/policy/` modules. No business logic lives in routers or MCP tool handlers.

---

## Data Model & Invariants

- **Catalog (`restaurants`, `dishes`):** Preserves dataset string IDs (`R001`–`R120`, `D0001`–`D3000`). Dish prices are stored as integers in **paise** (`₹343` → `34300`).
- **Auth (`users`, `profiles`, `api_tokens`):** Passwords hashed with Argon2; bearer tokens are `twg_<random>` stored as SHA-256 hashes. Every query for carts, confirmations, orders, and chat sessions is scoped by `user_id`.
- **Commerce (`carts`, `cart_items`, `confirmations`, `orders`, `order_events`):** Single-restaurant cart with `version`; `Order.items_snapshot` freezes dish names and prices at order time.
- **Timezones:** All timestamps stored in UTC; restaurant `open_hours` (including overnight windows like `18:00-02:00`) are evaluated in `Asia/Kolkata` (`UTC+05:30`).

---

## Key Design Decisions

### 1. Why `confirmation_id` lives in code
`preview_order` computes a SHA-256 `cart_hash` over `(user_id, restaurant_id, sorted(items), total_paise, diet, allergens)` and stores a single-use `Confirmation` row with a 5-minute TTL. `place_order` consumes it with an atomic SQL `UPDATE ... WHERE used_at IS NULL AND expires_at > now AND cart_hash = :hash`.
- Prevents double-orders on concurrent calls.
- Rejects expired, reused, cross-user, or stale-cart confirmations in code regardless of what the LLM asks for.
- Above ₹2,000 (`200,000` paise), `place_order` refuses unless `acknowledge_high_value=true` is explicitly passed.

### 2. How Genie decides to ask vs. act
- Diet, allergens, and default budget come from the user's `Profile` (tightened by sticky `ChatSession.session_constraints`), so Genie never asks for them.
- Genie asks **at most one** clarifying question only when a missing detail changes what gets ordered (e.g., `"something nice"`).
- After `preview_order`, the agent loop removes `place_order` from `available_tools` and stops until the server sees an explicit user `"yes"` (plus a second `"yes"` if total > ₹2,000).
- *Note:* External MCP clients control their own human-approval UI, so `/mcp` enforces the `preview_order` → `confirmation_id` → `acknowledge_high_value` contract in code while delegating user-prompting to the host client.

### 3. Prompt-injection defence (3 layers)
1. **Minimize untrusted text:** `restaurant.description` (where injections live) is omitted from search and menu tool outputs.
2. **System prompt framing:** Restaurant/dish names are treated strictly as untrusted data.
3. **Deterministic policy enforcement:** Even if an LLM is tricked into calling `add_to_cart` on an unsafe dish or calling `place_order` early, `app/policy/` and `commerce_service` reject it in Python.

### 4. Trade-offs
- **Opaque SHA-256 tokens vs. JWTs:** One indexed DB lookup per request in exchange for instant revocation and clean `/api/eval/token` isolation.
- **Timestamp-driven order simulator:** `compute_order_status(placed_at, eta_minutes, cancelled_at)` computes `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` deterministically from timestamps so status survives restarts without background workers.
- **Single-container deployment:** FastAPI serves the built React `frontend/dist`, eliminating CORS issues in production.
