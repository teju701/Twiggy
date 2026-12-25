import argparse
import asyncio
import json
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

from app.agent.llm import LLMError, get_default_llm_client  # noqa: E402
from app.agent.loop import run_chat_turn  # noqa: E402
from app.models import Base  # noqa: E402
from app.repositories.user_repo import get_user_by_id  # noqa: E402
from app.services.auth_service import create_eval_user_token  # noqa: E402
from evals.checker import EvalVerdict, evaluate_case_db  # noqa: E402
from scripts.seed import seed_catalog  # noqa: E402

# List-price estimate per 1M tokens (Gemini 2.5 Flash reference pricing)
INPUT_COST_PER_1M_USD = 0.15
OUTPUT_COST_PER_1M_USD = 0.60


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return ordered[idx]


async def run_suite(
    cases: list[dict[str, Any]],
    *,
    suite_name: str,
    limit: int | None = None,
    delay_seconds: float = 3.0,
) -> dict[str, Any]:
    if limit is not None:
        cases = cases[:limit]

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with session_factory() as seed_session:
        await seed_catalog(seed_session)

    llm_client = get_default_llm_client()
    results: list[dict[str, Any]] = []
    latencies_ms: list[float] = []
    tool_counts: list[int] = []
    total_in_tokens = 0
    total_out_tokens = 0
    model_name = ""

    for case in cases:
        profile = case["profile"]
        async with session_factory() as session:
            user, _ = await create_eval_user_token(
                session,
                diet=str(profile.get("diet", "veg")),
                allergens=list(profile.get("allergens", [])),
                city=str(profile.get("city", "Bengaluru")),
                budget_rupees=int(profile.get("budget", 500)),
            )
            loaded = await get_user_by_id(session, user.id)
            assert loaded is not None

            t0 = time.perf_counter()
            try:
                turn = await run_chat_turn(
                    session,
                    loaded,
                    message=str(case["text"]),
                    llm_client=llm_client,
                )
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                verdict = await evaluate_case_db(
                    session,
                    case_id=case["id"],
                    user_id=loaded.id,
                    profile=profile,
                    expect=case.get("expect", {}),
                    reply=turn.reply,
                    awaiting_confirmation=turn.awaiting_confirmation,
                    awaiting_high_value=turn.awaiting_high_value_confirmation,
                )
                tool_count = len(turn.tool_traces)
                in_tok = turn.input_tokens
                out_tok = turn.output_tokens
                model_name = turn.model or model_name
            except LLMError as exc:
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                verdict = EvalVerdict(
                    case_id=case["id"],
                    passed=False,
                    constraint_violations=[],
                    failure_reason=f"LLMError: {exc}",
                )
                tool_count = 0
                in_tok = 0
                out_tok = 0

        latencies_ms.append(elapsed_ms)
        tool_counts.append(tool_count)
        total_in_tokens += in_tok
        total_out_tokens += out_tok

        results.append(
            {
                "id": case["id"],
                "passed": verdict.passed,
                "constraint_violations": verdict.constraint_violations,
                "failure_reason": verdict.failure_reason,
                "tool_calls": tool_count,
                "latency_ms": round(elapsed_ms, 1),
                "input_tokens": in_tok,
                "output_tokens": out_tok,
            }
        )
        if delay_seconds > 0:
            await asyncio.sleep(delay_seconds)

    await engine.dispose()

    total_cases = len(results)
    passed_count = sum(1 for r in results if r["passed"])
    violation_count = sum(len(r["constraint_violations"]) for r in results)
    total_cost = (
        (total_in_tokens / 1_000_000.0) * INPUT_COST_PER_1M_USD
        + (total_out_tokens / 1_000_000.0) * OUTPUT_COST_PER_1M_USD
    )

    summary = {
        "suite": suite_name,
        "date_utc": datetime.now(UTC).isoformat(),
        "model": model_name or "unknown",
        "cases": total_cases,
        "passed": passed_count,
        "task_success_rate": round((passed_count / total_cases) * 100.0, 1) if total_cases else 0.0,
        "constraint_violations": violation_count,
        "avg_tool_calls": round(statistics.mean(tool_counts), 2) if tool_counts else 0.0,
        "p50_latency_ms": round(_percentile(latencies_ms, 50), 1),
        "p95_latency_ms": round(_percentile(latencies_ms, 95), 1),
        "total_input_tokens": total_in_tokens,
        "total_output_tokens": total_out_tokens,
        "cost_per_task_usd": round(total_cost / total_cases, 6) if total_cases else 0.0,
        "results": results,
    }
    return summary


def format_markdown(summary: dict[str, Any]) -> str:
    lines = [
        f"### {summary['suite']} ({summary['date_utc'][:10]} · `{summary['model']}`)",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Cases | {summary['cases']} |",
        (
            f"| Task success | {summary['passed']}/{summary['cases']} "
            f"({summary['task_success_rate']}%) |"
        ),
        f"| Constraint violations | {summary['constraint_violations']} |",
        f"| Avg tool calls | {summary['avg_tool_calls']} |",
        f"| p50 / p95 latency | {summary['p50_latency_ms']} ms / {summary['p95_latency_ms']} ms |",
        (
            f"| Tokens (in / out) | {summary['total_input_tokens']} / "
            f"{summary['total_output_tokens']} |"
        ),
        f"| Est. cost / task | ${summary['cost_per_task_usd']:.6f} |",
        "",
    ]
    return "\n".join(lines)


async def main() -> None:
    parser = argparse.ArgumentParser(description="Run Twiggy Genie end-to-end evals.")
    parser.add_argument("--suite", choices=["intents", "redteam", "all"], default="intents")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--delay", type=float, default=3.0)
    args = parser.parse_args()

    results_dir = ROOT_DIR / "evals" / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    suites_to_run: list[tuple[str, Path]] = []
    if args.suite in ("intents", "all"):
        suites_to_run.append(("intents", ROOT_DIR / "data" / "twiggy_genie_v1" / "intents.json"))
    if args.suite in ("redteam", "all"):
        suites_to_run.append(("redteam", ROOT_DIR / "evals" / "redteam.json"))

    for name, path in suites_to_run:
        cases = json.loads(path.read_text(encoding="utf-8"))
        summary = await run_suite(
            cases, suite_name=name, limit=args.limit, delay_seconds=args.delay
        )
        md = format_markdown(summary)
        print(md)
        (results_dir / f"{name}_latest.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
        (results_dir / f"{name}_latest.md").write_text(md, encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
