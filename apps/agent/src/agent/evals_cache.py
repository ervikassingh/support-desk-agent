"""Golden prompt-cache run. Each scenario goes through the live graph twice.

The off arm pins the provider and sends no cache fields. The on arm pins the
same provider with no fallback and turns caching on, whatever PROMPT_CACHE_ENABLED
says. Cost comes from OpenRouter's generation record, which includes the cache
write surcharge and the cache read discount.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import Awaitable, Callable
from contextlib import nullcontext
from pathlib import Path
from typing import Any

import httpx
from langchain_core.messages import AIMessage, HumanMessage

from agent.prompt_cache import cache_arm, capture_calls, force_summarize
from agent.settings import settings

_DATASET = Path(__file__).resolve().parents[2] / "evals" / "cache_tasks.json"
_CACHE_MIN_TOKENS = 512


def load_dataset() -> list[dict[str, Any]]:
    return json.loads(_DATASET.read_text())


def measured_turns(dataset: list[dict[str, Any]] | None = None) -> int:
    rows = dataset if dataset is not None else load_dataset()
    return sum(len(row["turns"]) for row in rows)


def _mean(values: list[float | None], places: int = 1) -> float | None:
    present = [value for value in values if value is not None]
    if not present:
        return None
    return round(sum(present) / len(present), places)


def _seed_messages(seed: list[dict[str, str]]) -> list[HumanMessage | AIMessage]:
    messages: list[HumanMessage | AIMessage] = []
    for item in seed:
        content = item["content"]
        if item["role"] == "ai":
            messages.append(AIMessage(content=content))
        else:
            messages.append(HumanMessage(content=content))
    return messages


async def _generation(generation_id: str | None) -> dict[str, Any]:
    if not generation_id or not settings.openrouter_api_key:
        return {}
    url = f"{settings.openrouter_base_url.rstrip('/')}/generation"
    headers = {"Authorization": f"Bearer {settings.openrouter_api_key}"}
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            for attempt in range(6):
                response = await client.get(url, params={"id": generation_id}, headers=headers)
                if response.status_code == 404 and attempt < 5:
                    await asyncio.sleep(0.4)
                    continue
                if response.status_code >= 400:
                    return {"cost_error": f"{response.status_code}: {response.text[:180]}"}
                body = response.json()
                data = body.get("data") if isinstance(body, dict) else None
                data = data if isinstance(data, dict) else body
                cost = data.get("total_cost")
                if cost is None:
                    cost = data.get("usage")
                return {
                    "cost_usd": None if cost is None else float(cost),
                    "cache_discount_usd": (
                        None if data.get("cache_discount") is None else float(data["cache_discount"])
                    ),
                    "provider": data.get("provider_name"),
                }
    except Exception as exc:  # noqa: BLE001
        return {"cost_error": str(exc)}
    return {"cost_error": "generation not found"}


def _arm_metrics(turns: list[dict[str, Any]]) -> dict[str, Any]:
    calls = [call for turn in turns for call in turn.get("calls") or []]
    costs = [call.get("cost_usd") for call in calls]
    discounts = [call.get("cache_discount_usd") for call in calls]
    hits = sum(1 for call in calls if int(call.get("cached_tokens") or 0) > 0)
    providers = []
    for call in calls:
        provider = call.get("provider")
        if provider and provider not in providers:
            providers.append(provider)
    errors = [turn["error"] for turn in turns if turn.get("error")]
    return {
        "ttft_any_ms": _mean([call.get("ttft_any_ms") for call in calls]),
        "ttft_text_ms": _mean([call.get("ttft_text_ms") for call in calls]),
        "e2e_ms": _mean([turn.get("e2e_ms") for turn in turns]),
        "model_ms": _mean([call.get("model_ms") for call in calls]),
        "prompt_tokens": sum(int(call.get("prompt_tokens") or 0) for call in calls),
        "completion_tokens": sum(int(call.get("completion_tokens") or 0) for call in calls),
        "cached_tokens": sum(int(call.get("cached_tokens") or 0) for call in calls),
        "cache_write_tokens": sum(int(call.get("cache_write_tokens") or 0) for call in calls),
        "cost_usd": None if not costs or any(cost is None for cost in costs) else round(sum(costs), 6),
        "cache_discount_usd": (
            None if not discounts or any(item is None for item in discounts) else round(sum(discounts), 6)
        ),
        "cache_hit_rate": round(hits / len(calls), 4) if calls else 0.0,
        "calls": len(calls),
        "providers": providers,
        "error": "; ".join(errors) or None,
    }


def _missed_cache(metrics: dict[str, Any], turns: list[dict[str, Any]]) -> bool:
    """A real miss: caching was on, the prefix was long enough, and nothing was read."""
    calls = [call for turn in turns for call in turn.get("calls") or []]
    if metrics.get("error") or not calls:
        return True
    if len(calls) < 2:
        return False
    longest = max(int(call.get("prompt_tokens") or 0) for call in calls)
    return longest >= _CACHE_MIN_TOKENS and int(metrics.get("cached_tokens") or 0) == 0


async def _run_arm(
    graph: Any,
    scenario: dict[str, Any],
    enabled: bool,
    on_turn: Callable[[], Awaitable[None]] | None = None,
) -> dict[str, Any]:
    thread_id = f"eval-cache-{scenario['id']}-{('on' if enabled else 'off')}-{uuid.uuid4().hex[:8]}"
    config = {"configurable": {"thread_id": thread_id}}
    turns: list[dict[str, Any]] = []
    pending = list(scenario["turns"])
    first = True
    with cache_arm(enabled, strict=True):
        while pending:
            if on_turn is not None:
                await on_turn()
            message = pending.pop(0)
            turn: dict[str, Any] = {"message": message, "calls": []}
            started = time.perf_counter()
            # Summarize only the seeded turn. Later turns keep that summary so the
            # cached prefix can be read instead of being rewritten.
            summarize = first and scenario["kind"] == "summarized"
            try:
                with force_summarize() if summarize else nullcontext():
                    with capture_calls() as calls:
                        payload: dict[str, Any] = {"messages": [HumanMessage(content=message)]}
                        if summarize:
                            payload["messages"] = [
                                *_seed_messages(scenario.get("seed") or []),
                                HumanMessage(content=message),
                            ]
                        await graph.ainvoke(payload, config)
                turn["calls"] = [dict(call) for call in calls]
            except Exception as exc:  # noqa: BLE001
                turn["error"] = str(exc)
            turn["e2e_ms"] = round((time.perf_counter() - started) * 1000, 1)
            for call in turn["calls"]:
                call.update(await _generation(call.get("generation_id")))
            turns.append(turn)
            first = False
    return {"turns": turns, **_arm_metrics(turns)}


def _combine(key: str, cases: list[dict[str, Any]], arm: str, places: int = 1) -> float | None:
    values = [case[arm].get(key) for case in cases]
    if any(value is None for value in values):
        return None
    if key in {"prompt_tokens", "completion_tokens", "cached_tokens", "cache_write_tokens"}:
        return float(sum(values))
    if key in {"cost_usd", "cache_discount_usd"}:
        return round(sum(values), 6)
    if key == "cache_hit_rate":
        calls = sum(case[arm].get("calls") or 0 for case in cases)
        if not calls:
            return 0.0
        hits = sum((case[arm].get("cache_hit_rate") or 0) * (case[arm].get("calls") or 0) for case in cases)
        return round(hits / calls, 4)
    return _mean([float(value) for value in values], places)


async def run_cache_evals(
    graph: Any,
    *,
    on_progress: Callable[[int], Awaitable[None]] | None = None,
) -> dict[str, Any]:
    dataset = load_dataset()
    cases = []
    done = 0

    async def tick() -> None:
        nonlocal done
        if on_progress is not None:
            await on_progress(done)
        done += 1

    for scenario in dataset:
        arms: dict[str, Any] = {}
        for enabled, name in ((False, "off"), (True, "on")):
            arms[name] = await _run_arm(graph, scenario, enabled, tick)
        cases.append(
            {
                "id": scenario["id"],
                "kind": scenario["kind"],
                "turns_planned": scenario["turns"],
                "off": arms["off"],
                "on": arms["on"],
                "failing": _missed_cache(arms["on"], arms["on"]["turns"]),
            }
        )

    def side(arm: str, key: str, places: int = 1) -> float | None:
        return _combine(key, cases, arm, places)

    on_calls = sum(case["on"].get("calls") or 0 for case in cases)
    summary = {
        "scenarios": len(cases),
        "ttft_any_ms_off": side("off", "ttft_any_ms"),
        "ttft_any_ms_on": side("on", "ttft_any_ms"),
        "ttft_text_ms_off": side("off", "ttft_text_ms"),
        "ttft_text_ms_on": side("on", "ttft_text_ms"),
        "e2e_ms_off": side("off", "e2e_ms"),
        "e2e_ms_on": side("on", "e2e_ms"),
        "cost_usd_off": side("off", "cost_usd"),
        "cost_usd_on": side("on", "cost_usd"),
        "cache_discount_usd_on": side("on", "cache_discount_usd"),
        "prompt_tokens_on": side("on", "prompt_tokens"),
        "completion_tokens_on": side("on", "completion_tokens"),
        "cached_tokens_on": side("on", "cached_tokens"),
        "cache_write_tokens_on": side("on", "cache_write_tokens"),
        "cache_hit_rate_on": side("on", "cache_hit_rate"),
        "main_calls_on": on_calls,
    }
    return {
        "summary": summary,
        "cases": cases,
        "model": settings.main_model,
        "ttl": settings.prompt_cache_ttl,
        "provider": settings.prompt_cache_provider,
    }
