"""OpenRouter-billed cost for every model call made inside a capture scope.

Cost is OpenRouter's `usage.cost`. Calls whose response left it out keep their
generation id so `fill_missing_costs` can ask `GET /generation` afterwards.
Outside a scope, `record_cost` does nothing. Mirrors agent.billing.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

import httpx

from rag.settings import get_settings

# Generation stats lag the response by a few seconds.
_LOOKUP_DELAYS = (1.0, 2.0, 3.0, 5.0, 8.0)

_ledger: ContextVar[list[dict[str, Any]] | None] = ContextVar("billing_ledger", default=None)


@contextmanager
def capture_costs() -> Iterator[list[dict[str, Any]]]:
    entries: list[dict[str, Any]] = []
    token = _ledger.set(entries)
    try:
        yield entries
    finally:
        _ledger.reset(token)


def record_cost(
    source: str,
    cost: Any,
    generation_id: str | None = None,
    provider: str | None = None,
) -> None:
    sink = _ledger.get()
    if sink is None:
        return
    sink.append(
        {
            "source": source,
            "cost_usd": None if cost is None else float(cost),
            "generation_id": generation_id,
            "provider": provider,
        }
    )


def record_response(source: str, body: Any) -> None:
    """Record a non-streamed OpenRouter response body."""
    if not isinstance(body, dict):
        return
    usage = body.get("usage") or {}
    record_cost(source, usage.get("cost"), body.get("id"), body.get("provider"))


async def _lookup_cost(client: httpx.AsyncClient, generation_id: str) -> dict[str, Any]:
    settings = get_settings()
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


async def fill_missing_costs(entries: list[dict[str, Any]]) -> None:
    """Fallback for calls whose response ended without usage.cost."""
    missing = [e for e in entries if e.get("cost_usd") is None and e.get("generation_id")]
    if not missing or not get_settings().openrouter_api_key:
        return
    async with httpx.AsyncClient(timeout=20) as client:
        found = await asyncio.gather(
            *(_lookup_cost(client, str(entry["generation_id"])) for entry in missing)
        )
    for entry, extra in zip(missing, found, strict=True):
        if extra.get("cost_usd") is not None:
            entry["cost_usd"] = extra["cost_usd"]
        if extra.get("provider") and not entry.get("provider"):
            entry["provider"] = extra["provider"]


def cost_totals(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Sum of the known costs, how many calls had none, and the split by source."""
    known = [e for e in entries if e.get("cost_usd") is not None]
    by_source: dict[str, float] = {}
    for entry in known:
        source = str(entry.get("source") or "model")
        by_source[source] = round(by_source.get(source, 0.0) + float(entry["cost_usd"]), 6)
    missing = len(entries) - len(known)
    total = round(sum(float(e["cost_usd"]) for e in known), 6)
    return {
        "cost_usd": None if not known and missing else total,
        "cost_missing": missing,
        "cost_by_source": by_source,
    }
