"""LLM clients via OpenRouter (OpenAI-compatible). One key, any model slug per agent."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import openai
from langchain_core.outputs import ChatResult
from langchain_openai import ChatOpenAI

from agent.billing import record_cost
from agent.settings import settings


class OpenRouterChat(ChatOpenAI):
    """ChatOpenAI that keeps OpenRouter stream fields LangChain drops.

    Keeps the generation id, the billed cost and provider from the final usage
    chunk, and a reasoning flag. The reasoning flag is removed before the message
    is checkpointed, so it is not sent back on the next turn. Every streamed or
    plain response is also recorded in the billing ledger under `cost_label`.
    """

    cost_label: str = "model"

    def _create_chat_result(
        self,
        response: dict | openai.BaseModel,
        generation_info: dict | None = None,
    ) -> ChatResult:
        result = super()._create_chat_result(response, generation_info)
        body = response if isinstance(response, dict) else response.model_dump(warnings=False)
        usage = body.get("usage") or {}
        record_cost(self.cost_label, usage.get("cost"), body.get("id"), body.get("provider"))
        return result

    def _convert_chunk_to_generation_chunk(
        self,
        chunk: dict,
        default_chunk_class: type,
        base_generation_info: dict | None,
    ) -> Any:
        generation = super()._convert_chunk_to_generation_chunk(
            chunk, default_chunk_class, base_generation_info
        )
        if generation is None:
            return None
        meta = generation.message.response_metadata
        generation_id = chunk.get("id")
        if generation_id:
            meta["id"] = generation_id
        usage = chunk.get("usage") or {}
        if usage.get("cost") is not None or chunk.get("provider"):
            meta["openrouter"] = {"cost": usage.get("cost"), "provider": chunk.get("provider")}
        if chunk.get("usage"):
            record_cost(self.cost_label, usage.get("cost"), generation_id, chunk.get("provider"))
        choices = chunk.get("choices") or []
        delta = (choices[0] or {}).get("delta") if choices else None
        if isinstance(delta, dict) and (
            delta.get("reasoning") or delta.get("reasoning_content")
        ):
            generation.message.additional_kwargs["_reasoning"] = True
        return generation


def openrouter_chat(model: str, cost_label: str = "model") -> OpenRouterChat:
    """Chat model addressed by an OpenRouter id, e.g. anthropic/claude-sonnet-5.5."""
    return OpenRouterChat(
        model=model,
        temperature=0,
        api_key=settings.openrouter_api_key or "missing-openrouter-key",
        base_url=settings.openrouter_base_url,
        stream_usage=True,
        use_responses_api=False,
        cost_label=cost_label,
    )


@lru_cache(maxsize=1)
def get_cheap_model() -> OpenRouterChat:
    return openrouter_chat(settings.cheap_model, "cheap")


@lru_cache(maxsize=1)
def get_main_model() -> OpenRouterChat:
    return openrouter_chat(settings.main_model, "main")
