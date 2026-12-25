# AI Usage Log

| Date | Area | How AI was used | Human verification |
|---|---|---|---|
| 2026-12-22 | Feature 1 (Repo & Docs) | Scaffolded repo structure, `.gitignore`, `.env.example`, and documentation files | Reviewed files, dataset schema, and git status |
| 2026-12-22 | Feature 2 (App Shell & CI) | Created FastAPI `/health`, React + Tailwind shell, `Dockerfile`, and CI workflow | Ran `ruff`, `pytest`, `tsc --noEmit`, and `vite build` locally |
| 2026-12-22 | Feature 3 (DB & Seed) | Designed async SQLAlchemy models, Alembic setup, and idempotent JSON seeder | Verified migration and `test_seed.py` (120 restaurants, 3,000 dishes) |
| 2026-12-23 | Feature 4 (Auth & Eval Token) | Built Argon2 auth, bearer token repo/service, profile API, and `/api/eval/token` | Ran `ruff` and `pytest` (5 tests passing, including 4-diet eval isolation) |
| 2026-12-23 | Feature 5 (Policy Engine) | Implemented `app/policy/rules.py` and fail-closed unit tests | Ran `ruff` and `pytest` (10 tests passing across all diets, allergens, IST hours) |
| 2026-12-23 | Feature 6 (Search & Menus) | Implemented catalog repo, search/ETA/menu service, and REST routes | Ran `ruff` and `pytest` (12 tests passing including closed & allergen checks) |
| 2026-12-23 | Feature 7 (Cart, Orders & Simulator) | Built cart/order repo & service, atomic confirmation flow, and timestamp simulator | Ran `ruff` and `pytest` (15 tests passing including tamper/expiry/reuse/high-value) |
| 2026-12-23 | Feature 8 (MCP Server) | Inspected `mcp==2.4.1` API, built Bearer ASGI auth and 8 MCP tools at `/mcp` | Ran `ruff` and `pytest` (17 tests passing with real `ClientSession` over `/mcp/`) |
| 2026-12-23 | Feature 9 (MCP Security & Routing) | Replaced `Mount` with direct `/mcp` & `/mcp/` `Route`s and added 6 confirmation attack tests | Ran `ruff` and `pytest` (18 tests passing over `streamable_http_client`) |
| 2026-12-23 | Feature 11 (Genie Agent Loop) | Built Gemini/Groq adapter, sticky constraints, tool bridge, and `/api/chat` | Ran `ruff` and `pytest` (20 tests passing with scripted multi-turn agent tests) |
| 2026-12-23 | Feature 12 (Streaming & High-Value Gate) | Added SSE endpoints for chat & order tracking, fixed JSON `flag_modified` bug | Ran `ruff` and `pytest` (22 tests passing including 2-step >₹2,000 gate & SSE) |
| 2026-12-23 | Feature 13 (Chat & Auth UI) | Built strict-TS React AuthPanel, ChatPanel, and `ReadableStream` SSE client | Ran `tsc --noEmit && vite build` (0 errors, 32 modules built) |
| 2026-12-23 | Feature 14 (Cart & Order UI) | Built `CartPanel` with Safety Receipt and `AbortController` SSE order tracker | Ran `tsc --noEmit && vite build` (0 errors, 33 modules built) |
| 2026-12-23 | Feature 15 (Evals & Red-Team) | Built `evals/run.py`, independent `evals/checker.py`, and 20 red-team cases | Ran `ruff` and `pytest` (23 tests passing including independent checker tests) |
| 2026-12-25 | Feature 16 (Docs & Architecture) | Drafted `README.md` and `ARCHITECTURE.md` with Mermaid diagram and walkthrough notes | Ran full `ruff`, `pytest` (23/23), and `tsc --noEmit && vite build` |
| 2026-12-25 | Live Evals (M6 & Red-Team) | Fixed `thoughtSignature` & retry backoff in `GeminiClient`, ran `evals/run.py` | Verified 25 intents (`20/25`, `0` violations) and 20 red-team (`18/20`) on `gemini-2.5-flash` |
| 2026-12-25 | G2, Voice/Hinglish & Docker | Added `get_usual_items`, Web Speech mic, Hinglish patterns, and Docker auto-seed | Ran `ruff`, `pytest` (25/25), and `tsc --noEmit && vite build` |
