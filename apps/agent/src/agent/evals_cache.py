"""Golden prompt-cache run. Each scenario goes through the live graph twice.

The off arm pins the provider and sends no cache fields. The on arm pins the
same provider with no fallback and turns caching on, whatever PROMPT_CACHE_ENABLED
says. Cost is OpenRouter's billed `usage.cost` from the stream, which already
includes the cache write surcharge and the cache read discount.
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

_DATASET = Path(__file__).resolve().parents[2] / "evals" / "cache_eval_dataset.json"
_CACHE_MIN_TOKENS = 512
# Generation stats lag the response by a few seconds.
_LOOKUP_DELAYS = (1.0, 2.0, 3.0, 5.0, 8.0)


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


def _total(values: list[float | None]) -> float | None:
    if not values or any(value is None for value in values):
        return None
    return round(sum(values), 6)


def _seed_messages(seed: list[dict[str, str]]) -> list[HumanMessage | AIMessage]:
    messages: list[HumanMessage | AIMessage] = []
    for item in seed:
        content = item["content"]
        if item["role"] == "ai":
            messages.append(AIMessage(content=content))
        else:
            messages.append(HumanMessage(content=content))
    return messages


async def _lookup_cost(client: httpx.AsyncClient, generation_id: str) -> dict[str, Any]:
    url = f"{settings.openrouter_base_url.rstrip('/')}/generation"
    headers = {"Authorization": f"Bearer {settings.openrouter_api_key}"}
    for delay in (0.0, *_LOOKUP_DELAYS):
        if delay:
            await asyncio.sleep(delay)
        try:
            response = await client.get(url, params={"id": generation_id}, headers=headers)
        except httpx.HTTPError:
            continue
        if response.status_code == 404:
            continue
        if response.status_code >= 400:
            return {}
        body = response.json()
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, dict):
            return {}
        cost = data.get("total_cost")
        return {
            "cost_usd": None if cost is None else float(cost),
            "provider": data.get("provider_name"),
        }
    return {}


async def _fill_missing_costs(cases: list[dict[str, Any]]) -> None:
    """Fallback for calls whose stream ended without usage.cost."""
    missing = [
        call
        for case in cases
        for arm in ("off", "on")
        for turn in case[arm]["turns"]
        for call in turn["calls"]
        if call.get("cost_usd") is None and call.get("generation_id")
    ]
    if not missing or not settings.openrouter_api_key:
        return
    async with httpx.AsyncClient(timeout=20) as client:
        found = await asyncio.gather(
            *(_lookup_cost(client, str(call["generation_id"])) for call in missing)
        )
    for call, extra in zip(missing, found, strict=True):
        if extra.get("cost_usd") is not None:
            call["cost_usd"] = extra["cost_usd"]
        if extra.get("provider") and not call.get("provider"):
            call["provider"] = extra["provider"]


def _turn_metrics(turn: dict[str, Any]) -> dict[str, Any]:
    calls = turn.get("calls") or []
    reply = next((call for call in reversed(calls) if call.get("ttft_text_ms") is not None), None)
    return {
        "ttft_any_ms": calls[0].get("ttft_any_ms") if calls else None,
        "ttft_text_ms": reply.get("ttft_text_ms") if reply else None,
        "model_ms": round(sum(float(call.get("model_ms") or 0) for call in calls), 1),
        "prompt_tokens": sum(int(call.get("prompt_tokens") or 0) for call in calls),
        "cached_tokens": sum(int(call.get("cached_tokens") or 0) for call in calls),
        "cache_write_tokens": sum(int(call.get("cache_write_tokens") or 0) for call in calls),
        "cost_usd": _total([call.get("cost_usd") for call in calls]),
    }


def _arm_metrics(turns: list[dict[str, Any]]) -> dict[str, Any]:
    for turn in turns:
        turn.update(_turn_metrics(turn))
    calls = [call for turn in turns for call in turn.get("calls") or []]
    hits = sum(1 for call in calls if int(call.get("cached_tokens") or 0) > 0)
    providers: list[str] = []
    for call in calls:
        provider = call.get("provider")
        if provider and provider not in providers:
            providers.append(provider)
    errors = [turn["error"] for turn in turns if turn.get("error")]
    return {
        "ttft_any_ms": _mean([call.get("ttft_any_ms") for call in calls]),
        "ttft_text_ms": _mean([call.get("ttft_text_ms") for call in calls]),
        "e2e_ms": _mean([turn.get("e2e_ms") for turn in turns]),
        "prompt_tokens": sum(int(call.get("prompt_tokens") or 0) for call in calls),
        "completion_tokens": sum(int(call.get("completion_tokens") or 0) for call in calls),
        "cached_tokens": sum(int(call.get("cached_tokens") or 0) for call in calls),
        "cache_write_tokens": sum(int(call.get("cache_write_tokens") or 0) for call in calls),
        "cost_usd": _total([call.get("cost_usd") for call in calls]),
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
    first = True
    with cache_arm(enabled, strict=True):
        for message in scenario["turns"]:
            if on_turn is not None:
                await on_turn()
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
            turns.append(turn)
            first = False
    return {"turns": turns}


def _combine(key: str, cases: list[dict[str, Any]], arm: str) -> float | None:
    values = [case[arm].get(key) for case in cases]
    if any(value is None for value in values):
        return None
    if key in {"prompt_tokens", "completion_tokens", "cached_tokens", "cache_write_tokens"}:
        return float(sum(values))
    if key == "cost_usd":
        return round(sum(values), 6)
    if key == "cache_hit_rate":
        calls = sum(case[arm].get("calls") or 0 for case in cases)
        if not calls:
            return 0.0
        hits = sum((case[arm].get("cache_hit_rate") or 0) * (case[arm].get("calls") or 0) for case in cases)
        return round(hits / calls, 4)
    return _mean([float(value) for value in values])


def _saving(off: float | None, on: float | None) -> tuple[float | None, float | None]:
    if off is None or on is None:
        return None, None
    saved = round(off - on, 6)
    return saved, round(saved / off, 4) if off else None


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
        cases.append({"id": scenario["id"], "kind": scenario["kind"], **arms})

    await _fill_missing_costs(cases)
    for case in cases:
        for arm in ("off", "on"):
            case[arm].update(_arm_metrics(case[arm]["turns"]))
        case["failing"] = _missed_cache(case["on"], case["on"]["turns"])
        case["saved_usd"], case["saved_pct"] = _saving(case["off"]["cost_usd"], case["on"]["cost_usd"])

    def side(arm: str, key: str) -> float | None:
        return _combine(key, cases, arm)

    saved_usd, saved_pct = _saving(side("off", "cost_usd"), side("on", "cost_usd"))
    ttft_off, ttft_on = side("off", "ttft_any_ms"), side("on", "ttft_any_ms")
    summary = {
        "scenarios": len(cases),
        "ttft_any_ms_off": ttft_off,
        "ttft_any_ms_on": ttft_on,
        "ttft_text_ms_off": side("off", "ttft_text_ms"),
        "ttft_text_ms_on": side("on", "ttft_text_ms"),
        "e2e_ms_off": side("off", "e2e_ms"),
        "e2e_ms_on": side("on", "e2e_ms"),
        "cost_usd_off": side("off", "cost_usd"),
        "cost_usd_on": side("on", "cost_usd"),
        "saved_usd": saved_usd,
        "saved_pct": saved_pct,
        "prompt_tokens_on": side("on", "prompt_tokens"),
        "completion_tokens_on": side("on", "completion_tokens"),
        "cached_tokens_on": side("on", "cached_tokens"),
        "cache_write_tokens_on": side("on", "cache_write_tokens"),
        "cache_hit_rate_on": side("on", "cache_hit_rate"),
        "main_calls_on": sum(case["on"].get("calls") or 0 for case in cases),
    }
    return {
        "summary": summary,
        "cases": cases,
        "model": settings.main_model,
        "ttl": settings.prompt_cache_ttl,
        "provider": settings.prompt_cache_provider,
    }
