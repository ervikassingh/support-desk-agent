"""Tool-call accuracy, pass@k, and pass^k against the live agent graph."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage

from agent.billing import capture_costs, cost_totals, fill_missing_costs
from agent.evals_metrics import pass_at_k, pass_hat_k

_TASKS = Path(__file__).resolve().parents[2] / "evals" / "tool_call_eval_dataset.json"


def load_tasks() -> list[dict[str, Any]]:
    return json.loads(_TASKS.read_text())


def tool_calls_of(state: dict[str, Any]) -> list[dict[str, Any]]:
    calls = []
    for message in state.get("messages") or []:
        for call in getattr(message, "tool_calls", None) or []:
            calls.append({"name": call.get("name"), "args": call.get("args") or {}})
    return calls


def call_matches(calls: list[dict[str, Any]], tool: str, args: dict[str, Any]) -> bool:
    for call in calls:
        if call["name"] != tool:
            continue
        if all(str(call["args"].get(key)) == str(value) for key, value in args.items()):
            return True
    return False


def task_passes(calls: list[dict[str, Any]], task: dict[str, Any]) -> bool:
    """Every expected call made, no forbidden tool used, and no calls at all when none are expected."""
    expected = list(task.get("expect_calls") or [])
    if task.get("expect_tool"):
        expected.insert(0, {"tool": task["expect_tool"], "args": task.get("expect_args") or {}})
    if not all(call_matches(calls, item["tool"], item.get("args") or {}) for item in expected):
        return False
    forbidden = set(task.get("forbid_tools") or [])
    if any(call["name"] in forbidden for call in calls):
        return False
    return not (task.get("expect_no_tools") and calls)


def usage_of(state: dict[str, Any]) -> tuple[int, int]:
    prompt = 0
    completion = 0
    for message in state.get("messages") or []:
        meta = getattr(message, "usage_metadata", None) or {}
        prompt += int(meta.get("input_tokens") or 0)
        completion += int(meta.get("output_tokens") or 0)
    return prompt, completion


async def run_agent_evals(
    graph,
    *,
    n: int = 5,
    k: int = 5,
    on_progress: Callable[[int], Awaitable[None]] | None = None,
) -> dict[str, Any]:
    if k > n:
        raise ValueError("k cannot be larger than n")
    tasks = load_tasks()
    task_rows = []
    for task in tasks:
        runs = []
        for _ in range(n):
            if on_progress is not None:
                await on_progress(len(task_rows) * n + len(runs))
            thread_id = f"eval-{uuid.uuid4().hex[:10]}"
            started = time.perf_counter()
            with capture_costs() as costs:
                state = await graph.ainvoke(
                    {"messages": [HumanMessage(content=task["message"])]},
                    {"configurable": {"thread_id": thread_id}},
                )
            elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
            calls = tool_calls_of(state)
            prompt, completion = usage_of(state)
            runs.append(
                {
                    "ok": task_passes(calls, task),
                    "tool_calls": calls,
                    "latency_ms": elapsed_ms,
                    "prompt_tokens": prompt,
                    "completion_tokens": completion,
                    "costs": costs,
                }
            )
        correct = sum(1 for run in runs if run["ok"])
        prompt_tokens = sum(run["prompt_tokens"] for run in runs)
        completion_tokens = sum(run["completion_tokens"] for run in runs)
        task_rows.append(
            {
                "id": task["id"],
                "correct": correct,
                "n": n,
                "tool_call_accuracy": correct / n,
                "pass_at_1": pass_at_k(n, correct, 1),
                f"pass_at_{k}": pass_at_k(n, correct, k),
                f"pass_hat_{k}": pass_hat_k(n, correct, k),
                "latency_ms_mean": round(sum(run["latency_ms"] for run in runs) / n, 1),
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "runs": runs,
            }
        )

    every = [entry for row in task_rows for run in row["runs"] for entry in run["costs"]]
    await fill_missing_costs(every)
    for row in task_rows:
        for run in row["runs"]:
            run.update(cost_totals(run["costs"]))
        row.update(cost_totals([entry for run in row["runs"] for entry in run["costs"]]))
    totals = cost_totals(every)

    def avg(key: str) -> float:
        return round(sum(row[key] for row in task_rows) / len(task_rows), 4) if task_rows else 0.0

    return {
        "n": n,
        "k": k,
        "tool_call_accuracy": avg("tool_call_accuracy"),
        "pass_at_1": avg("pass_at_1"),
        f"pass_at_{k}": avg(f"pass_at_{k}"),
        f"pass_hat_{k}": avg(f"pass_hat_{k}"),
        "latency_ms_mean": round(sum(row["latency_ms_mean"] for row in task_rows) / len(task_rows), 1)
        if task_rows
        else 0,
        "e2e_ms_mean": round(sum(row["latency_ms_mean"] for row in task_rows) / len(task_rows), 1)
        if task_rows
        else 0,
        "prompt_tokens": sum(row["prompt_tokens"] for row in task_rows),
        "completion_tokens": sum(row["completion_tokens"] for row in task_rows),
        "cost_usd": totals["cost_usd"],
        "cost_missing": totals["cost_missing"],
        "cost_by_source": totals["cost_by_source"],
        "tasks": task_rows,
    }
