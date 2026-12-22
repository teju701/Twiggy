# Twiggy Genie: Build Plan

Deadline: Sun 27 Dec 2026, 11:59 PM IST. Build: 22 to 25 Dec. Buffer: 26 and 27 Dec.

## 1. What makes us different

Everyone has the same brief, so most entries will be "chatbot + CRUD". Our pitch:
**"The LLM proposes, the code disposes, and you can see it."**

1. **Policy engine + safety receipt.** Every cart shows which checks passed. Every refusal gives a reason code and safe alternatives.
2. **Tamper-proof confirmation.** The confirmation id is bound to user, cart contents, total and profile. It is single use and expires in 5 minutes.
3. **Red-team suite.** Our own allergen, diet, budget and injection attacks, on top of the sample intents, with a public results page.
4. **Group order (bonus).** Friends join by link, each with their own diet and allergens, checked per person.
5. **Voice + Hinglish (bonus).** Only after all mandatory items work live.

Priority: M1 to M6 > deployment and tests > red team > G1, G3, G2 > bonuses. A broken bonus is worse than none.

## 2. Stack
- Backend: FastAPI, SQLAlchemy 2 (async), Alembic, Postgres (Neon), pytest.
- MCP: official `mcp` Python SDK v2, pinned (`mcp>=2.3,<3`), Streamable HTTP, mounted at `/mcp` in FastAPI.
- Agent: our own small tool-calling loop (no heavy framework, so we can explain it). Genie is a real MCP client of our `/mcp`.
- LLM: behind a thin adapter. Model name from env. Start with `gemini-2.5-flash` (or latest configured in env), with Groq as fallback.
- Frontend: React, TypeScript, Vite, Tailwind, TanStack Query, SSE for streaming.
- Deploy: one Docker service (FastAPI serves the built React app), so one URL and no CORS problems.

## 3. Repository
```
backend/app/{api,mcp,agent,policy,services,repositories,models,simulator}
backend/{alembic,tests,scripts/seed.py}
frontend/src/{pages,features/{chat,cart,auth,group},lib}
evals/{run.py,redteam.yaml,results/}
data/            # from the dataset zip
docs/{BRIEF.md,PROGRESS.md,AI_USAGE.md}
AGENTS.md  BUILD_PLAN.md  README.md  ARCHITECTURE.md  Dockerfile  .env.example
```

## 4. Design decisions

**First, read the dataset README.** Confirm field names, how egg, Jain and allergens are encoded, opening hours, location format and the intent format. Report surprises before designing tables.

**Data model:** users, profiles (address, lat/lng, diet, allergens, default budget), api_tokens (hashed), restaurants, dishes, carts (one restaurant each, with a version number), cart_items, confirmations, orders, order_events, chat_sessions (with session constraints), group_sessions, group_members.

**Diet:** `veg`, `jain`, `eggetarian`, `nonveg`. The eval token uses all four.

**ETA:** prep time + distance / average speed (configurable). Use the dataset's formula if it gives one. An eval user with only a city gets the city-centre location.

**Order status:** computed from timestamps, so it survives restarts and sleeping hosts. SSE pushes changes to the UI.

**MCP tools** (typed input and output schemas, structured errors `{code, message, suggestions}`):

| Tool | Input | Returns |
|---|---|---|
| search_restaurants | query, cuisine, veg, max_price, min_rating, max_eta_min | safe matches with ETA and open state |
| get_menu | restaurant_id | dishes, each marked allowed or blocked with reason |
| add_to_cart | dish_id, quantity (absolute; 0 removes) | cart + policy report |
| view_cart | none | cart, total, policy report |
| preview_order | none | cart, total, ETA, confirmation_id, expiry, warnings |
| place_order | confirmation_id, acknowledge_high_value? | order |
| track_order | order_id | status timeline |
| cancel_order | order_id | result (allowed only before PREPARING) |

`add_to_cart` with absolute quantity handles "make it two" and "remove the paneer". A swap is a remove plus an add.

**Confirmation:** store a hash of (user, cart items, prices, total, profile). Consume it atomically in the same transaction that creates the order, so a double call cannot create two orders. Any cart or profile change invalidates it.

**Over ₹2,000:** `preview_order` flags it; `place_order` refuses without `acknowledge_high_value=true`.

**Genie's "yes" gate (in code):** after `preview_order`, the agent loop stops. `place_order` is removed from the model's tools until the server sees an explicit yes from the user (button or a strict match such as "yes"). Over ₹2,000 needs a second yes. Note in ARCHITECTURE.md that external MCP clients control their own user approval, so the server can enforce the preview step but cannot prove a human said yes.

**Ask or act:** ask exactly one question only when a missing detail changes what gets ordered (several equally good matches, unclear quantity). Otherwise act and state the assumption. Budget, diet and allergens come from the profile, so do not ask for them.

**Injection defence:** (1) pass the model only the fields it needs, (2) label restaurant text as untrusted data and strip instruction-like content, (3) the policy engine makes a successful injection harmless anyway. Layer 3 is the real protection.

**Security:** argon2 passwords, short-lived web sessions, random bearer tokens stored hashed, rate limits on auth, chat and `/api/eval/token`, and a daily LLM spend cap. No cross-user access: test it.

## 5. Schedule
Each line is one feature and one commit (or a few).

### Day 1 (Tue 22): foundation and commerce API
1. Public repo (created after 21 Dec 12 AM), .gitignore, AGENTS.md, this plan, brief, skeleton.
2. FastAPI + React hello world, Dockerfile, CI, **deployed today**. `/health` endpoint.
3. Models, migrations, seed script.
4. Sign up, log in, profile, `POST /api/eval/token`.
5. Search with all filters, ETA, menus, open/closed.
6. Policy engine with exhaustive unit tests.
7. Cart, preview, confirmation, place, cancel, simulator.

**Gate:** a full order works through the API on the live URL.

### Day 2 (Wed 23): MCP and Genie
8. `/mcp` with bearer auth and the 8 tools.
9. Tests: expired, reused, other-user and stale-cart confirmation ids all fail.
10. Verify in MCP Inspector, then Claude Desktop (via `mcp-remote` with an Authorization header) or Cursor. Screenshot for the README.
11. LLM adapter and agent loop with multi-turn state and session constraints ("no peanuts" persists).
12. Yes gate and clarifying-question behaviour.

**Gate:** the brief's example sentence works end to end.

### Day 3 (Thu 24): UI and evals
13. Chat with streaming and readable tool trace (G1).
14. Live cart panel with safety receipt, order tracking over SSE (G3).
15. Eval runner: all 40 intents (minimum 25), seeded clean user per case.
16. Red-team suite of at least 20 attacks.
17. Fix failures. Record one failure, its cause and the fix.

**Gate:** zero constraint violations. Task success reported honestly.

### Day 4 (Fri 25): stand out
18. "Your usual" from past orders, still policy checked (G2).
19. Group order by shared link.
20. Voice (browser Web Speech API, hidden if unsupported) and Hinglish eval cases.
21. UI polish: mobile layout, loading, empty and error states, demo login.
22. README.md and ARCHITECTURE.md.

### Buffer (26 and 27): no new features after 26 noon
Fresh-clone setup test, incognito test, secret scan of the full history, uptime monitor on `/health`, re-run evals, submit on the 27th by evening.

## 6. Evals
`python evals/run.py` outputs JSON and a Markdown table: task success, constraint violations, average tool calls, p50 and p95 latency, tokens and cost per task (at list price, even on a free tier), model name and date. Judge success from database state, not from the model's words. Constraint violations are checked by separate code from the policy engine where possible. Add retry with backoff for rate limits.

## 7. Definition of done
- [ ] All M1 to M6 work on the live URL in an incognito window
- [ ] Eval token works as an MCP bearer token
- [ ] MCP works from a real client
- [ ] README: setup, .env.example, test logins, token steps, feature status, eval results, AI usage log
- [ ] ARCHITECTURE.md: diagram, data model, trade-offs
- [ ] No secrets in history; link stays up until 31 Jan
