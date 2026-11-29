"""LLM clients via OpenRouter (OpenAI-compatible). One key, any model slug per agent."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from langchain_openai import ChatOpenAI

from agent.settings import settings


class OpenRouterChat(ChatOpenAI):
    """ChatOpenAI that keeps the generation id and a reasoning flag from stream chunks.

    LangChain drops the chat-completions id while streaming. The cache eval looks
    that id up on OpenRouter. The reasoning flag is removed before the message
    is checkpointed, so it is not sent back on the next turn.
    """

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
        generation_id = chunk.get("id")
        if generation_id:
            generation.message.response_metadata["id"] = generation_id
        choices = chunk.get("choices") or []
        delta = (choices[0] or {}).get("delta") if choices else None
        if isinstance(delta, dict) and (
            delta.get("reasoning") or delta.get("reasoning_content")
        ):
            generation.message.additional_kwargs["_reasoning"] = True
        return generation


def openrouter_chat(model: str) -> OpenRouterChat:
    """Chat model addressed by an OpenRouter id, e.g. anthropic/claude-sonnet-5.5."""
    return OpenRouterChat(
        model=model,
        temperature=0,
        api_key=settings.openrouter_api_key or "missing-openrouter-key",
        base_url=settings.openrouter_base_url,
        stream_usage=True,
        use_responses_api=False,
    )


@lru_cache(maxsize=1)
def get_cheap_model() -> OpenRouterChat:
    return openrouter_chat(settings.cheap_model)


@lru_cache(maxsize=1)
def get_main_model() -> OpenRouterChat:
    return openrouter_chat(settings.main_model)
