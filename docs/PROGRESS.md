# Build Progress

- **2026-12-22**: Feature 1 — Initialized repo, `.gitignore`, `.env.example`, `AGENTS.md`, `BUILD_PLAN.md`, `docs/BRIEF.md`, directory skeleton, and downloaded dataset.
- **2026-12-22**: Feature 2 — Added FastAPI `/health` endpoint, React + Vite + Tailwind strict-TS shell, multi-stage `Dockerfile`, and GitHub Actions CI.
- **2026-12-22**: Feature 3 — Added SQLAlchemy 2 async models, Alembic initial migration, and idempotent dataset seed script (120 restaurants, 3,000 dishes).
- **2026-12-23**: Feature 4 — Added Argon2 signup/login, profile endpoints, SHA-256 bearer tokens, city-centre geo helper, and `POST /api/eval/token`.
- **2026-12-23**: Feature 5 — Built `app/policy/` engine (diet, allergens, stricter-only overrides, open/closed IST hours, ₹2,000+ high-value) with unit tests.
- **2026-12-23**: Feature 6 — Added restaurant search (`GET /api/restaurants`), delivery ETA calculation, and policy-checked menus (`GET /api/restaurants/{id}/menu`).
- **2026-12-23**: Feature 7 — Added cart, `preview_order` tamper-proof confirmation, `place_order` (>₹2,000 gate), `cancel_order`, and timestamp-driven order simulator.
- **2026-12-23**: Feature 8 — Added Streamable HTTP `/mcp` server (`mcp==2.4.1`) with per-user Bearer auth middleware and all 8 typed tools.
- **2026-12-23**: Feature 9 — Eliminated `/mcp` `307` redirect and added full MCP confirmation security test suite (fake, cross-user, high-value, stale, reused, expired).
- **2026-12-23**: Feature 11 — Built Genie LLM adapter (Gemini/Groq), sticky session constraints, 8-tool agent loop, code-level `"yes"` gate, and `/api/chat`.
- **2026-12-23**: Feature 12 — Added SSE streaming (`/api/chat/stream`, `/api/orders/{id}/stream`) and fixed & tested 2-step `>₹2,000` `"yes"` gate.
- **2026-12-23**: Feature 13 — Built React Auth/Demo login panel and streaming Genie chat UI with live tool-call trace (`G1`).
- **2026-12-23**: Feature 14 — Added Live Cart panel with Safety Receipt and SSE order status tracker (`G3`).
- **2026-12-23**: Feature 15 — Added end-to-end eval runner (`evals/run.py`), independent DB constraint checker (`evals/checker.py`), and 20-attack red-team suite (`evals/redteam.json`).
- **2026-12-25**: Feature 16 — Added `README.md` (setup, `/api/eval/token`, MCP config, eval instructions) and `ARCHITECTURE.md` (diagram, invariants, trade-offs).
- **2026-12-25**: Live Evals — Fixed Gemini 2.5 Flash `thoughtSignature` + 429/network retry, ran 25 intents (`20/25`, `0` violations) and 20 red-team attacks (`18/20`), and updated `README.md`.
- **2026-12-25**: G2, Voice/Hinglish & Docker Boot — Added policy-checked `GET /api/orders/usual`, Web Speech API voice input, Hinglish constraints, and auto-migrate/seed in `Dockerfile`.
