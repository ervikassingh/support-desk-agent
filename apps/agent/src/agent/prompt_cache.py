"""Prompt-cache request fields for the main agent, and eval-only overrides.

Production follows PROMPT_CACHE_ENABLED. The cache eval sets an override per arm
so one run can measure the same scenario with caching off and on. The override
is a context var because the graph node runs in the request task.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from agent.settings import settings

logger = logging.getLogger(__name__)

_EXPLICIT_CACHE_PREFIXES = ("anthropic/", "google/")
_SUMMARY_BUDGET = 2_000
_SUMMARY_RATIO = 0.25


@dataclass(frozen=True)
class CacheArm:
    enabled: bool
    strict_provider: bool = False


_arm: ContextVar[CacheArm | None] = ContextVar("prompt_cache_arm", default=None)
_summary: ContextVar[tuple[int, float] | None] = ContextVar("prompt_cache_summary", default=None)
_calls: ContextVar[list[dict[str, Any]] | None] = ContextVar("prompt_cache_calls", default=None)


def active_arm() -> CacheArm:
    override = _arm.get()
    if override is not None:
        return override
    return CacheArm(enabled=settings.prompt_cache_enabled, strict_provider=False)


def cache_control() -> dict[str, str] | None:
    """Anthropic/Google breakpoint. Other models cache on their own, or not at all."""
    if not active_arm().enabled:
        return None
    model = settings.main_model
    if not model.startswith(_EXPLICIT_CACHE_PREFIXES):
        return None
    control = {"type": "ephemeral"}
    if settings.prompt_cache_ttl.strip() == "1h":
        control["ttl"] = "1h"
    return control


def request_body(thread_id: str) -> dict[str, Any] | None:
    """Top-level chat-completions fields. None when this call should look normal.

    The OpenAI SDK merges `extra_body` into the JSON body, which is where
    OpenRouter reads cache_control, session_id, and provider.
    """
    arm = active_arm()
    body: dict[str, Any] = {}
    if arm.enabled:
        body["session_id"] = thread_id[:256]
        control = cache_control()
        if control is not None:
            body["cache_control"] = control
    provider = settings.prompt_cache_provider.strip()
    if provider and (arm.enabled or arm.strict_provider):
        body["provider"] = {"order": [provider], "allow_fallbacks": not arm.strict_provider}
    return body or None


def summary_limits() -> tuple[int, float]:
    override = _summary.get()
    if override is not None:
        return override
    return settings.context_token_budget, settings.summarize_threshold_ratio


def record_model_call(call: dict[str, Any]) -> None:
    logger.info(
        "main_agent cache_enabled=%s ttft_any_ms=%s ttft_text_ms=%s "
        "cached_tokens=%s cache_write_tokens=%s generation=%s",
        call.get("cache_enabled"),
        call.get("ttft_any_ms"),
        call.get("ttft_text_ms"),
        call.get("cached_tokens"),
        call.get("cache_write_tokens"),
        call.get("generation_id"),
    )
    sink = _calls.get()
    if sink is not None:
        sink.append(call)


@contextmanager
def cache_arm(enabled: bool, *, strict: bool = False) -> Iterator[None]:
    token = _arm.set(CacheArm(enabled=enabled, strict_provider=strict))
    try:
        yield
    finally:
        _arm.reset(token)


@contextmanager
def force_summarize() -> Iterator[None]:
    """Shrink the summary threshold for the eval thread only."""
    token = _summary.set((_SUMMARY_BUDGET, _SUMMARY_RATIO))
    try:
        yield
    finally:
        _summary.reset(token)


@contextmanager
def capture_calls() -> Iterator[list[dict[str, Any]]]:
    calls: list[dict[str, Any]] = []
    token = _calls.set(calls)
    try:
        yield calls
    finally:
        _calls.reset(token)
