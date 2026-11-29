"""Answer a question from retrieved chunks, with a streaming variant for time-to-first-token."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
from langsmith import traceable

from rag.billing import record_cost
from rag.retrieve import retrieve
from rag.settings import get_settings

_SYSTEM = """You answer support-policy questions using only the context below.
If the context does not contain the answer, say you don't know. Do not guess.
Each block shows when its document was uploaded. If blocks disagree, answer from the most
recently uploaded one and add one short sentence saying an older document says otherwise.
Do not repeat the older details.
Cite the context blocks you used as [n].

{context}
"""


def uploaded_label(value: str | None) -> str:
    """ISO UTC timestamp as 'YYYY-MM-DD HH:MM UTC'."""
    return f"{value[:16].replace('T', ' ')} UTC" if value else "unknown"


def context_block(index: int, document: dict[str, Any]) -> str:
    meta = (
        f"metadata: uploaded={uploaded_label(document.get('uploaded_at'))} "
        f"pages={document.get('page_start')}-{document.get('page_end')} "
        f"source={document.get('source_uri') or document.get('title')} "
        f"type={document.get('source_type')}"
    )
    body = document.get("embed_text") or document.get("content") or ""
    return f"[{index}] {body}\n{meta}"


def _combine_usage(embedding: dict[str, Any], chat: dict[str, Any] | None) -> dict[str, Any]:
    """OpenRouter-billed cost of the query embedding plus the answer, when there was one."""
    chat = chat or {}
    costs = [embedding.get("cost_usd")]
    if chat.get("called"):
        costs.append(chat.get("cost_usd"))
    known = [float(cost) for cost in costs if cost is not None]
    return {
        "prompt_tokens": int(chat.get("prompt_tokens") or 0),
        "completion_tokens": int(chat.get("completion_tokens") or 0),
        "embedding_tokens": int(embedding.get("prompt_tokens") or 0),
        "cost_usd": round(sum(known), 6) if known else None,
        "cost_missing": len(costs) - len(known),
    }


async def answer_events(question: str, top_k: int = 5) -> AsyncIterator[dict[str, Any]]:
    found = await retrieve(question, top_k=top_k)
    documents = found["documents"]
    citations = found["citations"]
    if not documents:
        yield {
            "type": "done",
            "question": question,
            "answer": "I don't have a policy document that covers that.",
            "citations": [],
            "refused": True,
            "usage": _combine_usage(found.get("usage") or {}, None),
        }
        return

    context = "\n\n".join(
        context_block(index, document) for index, document in enumerate(documents, start=1)
    )
    settings = get_settings()
    payload = {
        "model": settings.main_model,
        "temperature": 0,
        "stream": True,
        "stream_options": {"include_usage": True},
        "messages": [
            {"role": "system", "content": _SYSTEM.format(context=context)},
            {"role": "user", "content": question},
        ],
    }
    url = f"{settings.openrouter_base_url.rstrip('/')}/chat/completions"
    parts: list[str] = []
    chat_usage: dict[str, Any] = {"called": True}
    generation_id: str | None = None
    provider: str | None = None
    async with httpx.AsyncClient(timeout=120.0) as client:
        async with client.stream(
            "POST",
            url,
            headers={"Authorization": f"Bearer {settings.openrouter_api_key or ''}"},
            json=payload,
        ) as response:
            if response.status_code >= 400:
                detail = (await response.aread()).decode()[:400]
                raise RuntimeError(f"Answer request failed ({response.status_code}): {detail}")
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line.removeprefix("data:").strip()
                if data == "[DONE]":
                    break
                event = json.loads(data)
                generation_id = event.get("id") or generation_id
                provider = event.get("provider") or provider
                usage = event.get("usage")
                if usage:
                    chat_usage.update(
                        prompt_tokens=usage.get("prompt_tokens") or 0,
                        completion_tokens=usage.get("completion_tokens") or 0,
                        cost_usd=usage.get("cost"),
                    )
                choices = event.get("choices") or []
                if not choices:
                    continue
                delta = (choices[0].get("delta") or {}).get("content") or ""
                if delta:
                    parts.append(delta)
                    yield {"type": "token", "text": delta}

    record_cost("answer", chat_usage.get("cost_usd"), generation_id, provider)
    answer = "".join(parts).strip()
    yield {
        "type": "done",
        "question": question,
        "answer": answer,
        "citations": citations,
        "refused": False,
        "usage": _combine_usage(found.get("usage") or {}, chat_usage),
    }


@traceable(name="rag.answer", run_type="chain")
async def answer(question: str, top_k: int = 5) -> dict[str, Any]:
    final: dict[str, Any] = {}
    async for event in answer_events(question, top_k=top_k):
        if event["type"] == "done":
            final = event
    final.pop("type", None)
    return final
