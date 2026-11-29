"""Main agent with read-tool loop (MCP). Writes are never bound."""

from __future__ import annotations

import time
from typing import Any, Literal

from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig

from agent.clients import rag_retrieve
from agent.graph.state import AgentState
from agent.models import get_main_model
from agent.prompt_cache import active_arm, cache_control, record_model_call, request_body
from agent.tools import get_main_agent_tools

_SYSTEM = """You are the main support desk agent for a fictional store.
Use a tool for every lookup. Do not answer a lookup from memory:
- order details: get_order
- shipping status: get_shipping_status
- whether an order is eligible for a refund, or a request to check eligibility only: check_refund_eligibility
- a customer record, including any CUS- id: get_customer
Answer policy questions using only the retrieved policy context.
Each policy block shows when its document was uploaded. If blocks disagree, answer from the most
recently uploaded one and add one short sentence saying an older document says otherwise.
Do not repeat the older details.
If no policy context is provided and the question is not a lookup, say you don't have that policy.
Never claim you issued a refund or sent an email — those require human confirmation flows.
Be concise and cite order ids when relevant.
Checking eligibility is not a refund request. If the customer wants a refund issued or an email sent,
tell them to ask explicitly for that so the dedicated flow can run (or continue if already in progress)."""

MAX_STEPS = 8


async def prepare_main(state: AgentState) -> dict[str, Any]:
    """Optional RAG retrieve for policy intent."""
    updates: dict[str, Any] = {"step_count": 0}
    if state.get("intent") == "policy":
        last = ""
        for msg in reversed(state.get("messages") or []):
            if getattr(msg, "type", None) == "human":
                last = getattr(msg, "content", "") or ""
                break
        rag = await rag_retrieve(str(last))
        docs = []
        for document in rag.get("documents") or []:
            uploaded = document.get("uploaded_at")
            label = uploaded[:16].replace("T", " ") + " UTC" if uploaded else "unknown"
            meta = (
                f"metadata: uploaded={label} "
                f"pages={document.get('page_start')}-{document.get('page_end')} "
                f"source={document.get('source_uri') or document.get('title')}"
            )
            body = document.get("embed_text") or document.get("content") or ""
            docs.append({"content": f"{body}\n{meta}"})
        updates["documents"] = docs
        updates["citations"] = rag.get("citations") or []
    return updates


def main_messages(state: AgentState) -> list[BaseMessage]:
    """Stable instruction block first. Retrieved policy follows it, uncached.

    The two stay separate so a policy question does not change the cached prefix.
    cache_control is added only while caching is on, so the text itself matches
    the off arm of the eval.
    """
    instruction: dict[str, Any] = {"type": "text", "text": _SYSTEM}
    control = cache_control()
    if control is not None:
        instruction["cache_control"] = control
    messages: list[BaseMessage] = [SystemMessage(content=[instruction])]
    docs = state.get("documents") or []
    if docs:
        body = "\n".join(str(d.get("content") or d.get("answer") or d) for d in docs)
        messages.append(SystemMessage(content=f"Retrieved policy context:\n{body}"))
    messages.extend(state.get("messages") or [])
    return messages


def _chunk_signal(chunk: Any) -> tuple[bool, bool]:
    """Whether this chunk has any output token, and whether that token is reply text."""
    content = getattr(chunk, "content", "") or ""
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict):
                parts.append(str(part.get("text") or ""))
        text = "".join(parts)
    else:
        text = ""
    visible = bool(text.strip())
    reasoning = bool((getattr(chunk, "additional_kwargs", None) or {}).get("_reasoning"))
    tools = bool(getattr(chunk, "tool_call_chunks", None) or getattr(chunk, "tool_calls", None))
    return visible or reasoning or tools, visible


def _usage_counts(usage: dict[str, Any] | None) -> tuple[int, int, int, int]:
    usage = usage or {}
    details = usage.get("input_token_details") or {}
    return (
        int(usage.get("input_tokens") or 0),
        int(usage.get("output_tokens") or 0),
        int(details.get("cache_read") or 0),
        int(details.get("cache_creation") or 0),
    )


async def main_agent(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    tools = get_main_agent_tools()
    model = get_main_model().bind_tools(tools)
    thread_id = str((config.get("configurable") or {}).get("thread_id") or "thread-unknown")
    extra = request_body(thread_id)
    if extra is not None:
        model = model.bind(extra_body=extra)
    messages = main_messages(state)

    started = time.perf_counter()
    first_any: float | None = None
    first_text: float | None = None
    usage: dict[str, Any] | None = None
    generation_id: str | None = None
    cost: float | None = None
    provider: str | None = None
    assembled: Any = None
    async for chunk in model.astream(messages):
        now = time.perf_counter()
        any_token, visible = _chunk_signal(chunk)
        if any_token and first_any is None:
            first_any = now
        if visible and first_text is None:
            first_text = now
        if getattr(chunk, "usage_metadata", None):
            usage = dict(chunk.usage_metadata)
        meta = getattr(chunk, "response_metadata", None) or {}
        if meta.get("id"):
            generation_id = str(meta["id"])
        billing = meta.pop("openrouter", None) or {}
        if billing.get("cost") is not None:
            cost = float(billing["cost"])
        if billing.get("provider"):
            provider = str(billing["provider"])
        assembled = chunk if assembled is None else assembled + chunk

    if assembled is None:
        assembled = AIMessage(content="")
    assembled.additional_kwargs.pop("_reasoning", None)
    if usage is not None:
        assembled.usage_metadata = usage
    if generation_id:
        assembled.response_metadata["id"] = generation_id

    prompt, completion, cached, written = _usage_counts(usage)
    finished = time.perf_counter()
    record_model_call(
        {
            "cache_enabled": active_arm().enabled,
            "ttft_any_ms": round((first_any - started) * 1000, 1) if first_any else None,
            "ttft_text_ms": round((first_text - started) * 1000, 1) if first_text else None,
            "model_ms": round((finished - started) * 1000, 1),
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "cached_tokens": cached,
            "cache_write_tokens": written,
            "cost_usd": cost,
            "provider": provider,
            "generation_id": generation_id,
        }
    )

    step = int(state.get("step_count") or 0) + 1
    updates: dict[str, Any] = {"messages": [assembled], "step_count": step}
    if not getattr(assembled, "tool_calls", None):
        text = assembled.content if isinstance(assembled.content, str) else str(assembled.content)
        updates["final_reply"] = text
    return updates


def after_main(state: AgentState) -> Literal["tools", "stop", "respond"]:
    messages = state.get("messages") or []
    if not messages:
        return "respond"
    last = messages[-1]
    if isinstance(last, AIMessage) and last.tool_calls:
        if int(state.get("step_count") or 0) < MAX_STEPS:
            return "tools"
        return "stop"
    return "respond"


async def stop_tool_loop(state: AgentState) -> dict[str, Any]:
    """Close unanswered tool calls so the next turn is a valid message list."""
    last = (state.get("messages") or [])[-1]
    calls = getattr(last, "tool_calls", None) or []
    notes = [
        ToolMessage(
            content="Stopped: the tool step limit was reached.",
            tool_call_id=str(call.get("id") or index),
        )
        for index, call in enumerate(calls)
    ]
    text = "I couldn't finish that lookup within the step limit. A person can take it from here."
    return {"messages": notes, "final_reply": text}
