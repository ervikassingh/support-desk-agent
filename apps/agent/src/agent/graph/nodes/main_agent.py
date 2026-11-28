"""Main agent with read-tool loop (MCP). Writes are never bound."""

from __future__ import annotations

from typing import Any, Literal

from langchain_core.messages import AIMessage, SystemMessage, ToolMessage

from agent.clients import rag_retrieve
from agent.graph.state import AgentState
from agent.models import get_main_model
from agent.tools import get_main_agent_tools

_SYSTEM = """You are the main support desk agent for a fictional store.
Use a tool for every lookup. Do not answer a lookup from memory:
- order details: get_order
- shipping status: get_shipping_status
- whether an order is eligible for a refund, or a request to check eligibility only: check_refund_eligibility
- a customer record, including any CUS- id: get_customer
Answer policy questions using only the retrieved policy context.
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
            meta = (
                f"metadata: version={document.get('version')} "
                f"pages={document.get('page_start')}-{document.get('page_end')} "
                f"source={document.get('source_uri') or document.get('title')}"
            )
            body = document.get("embed_text") or document.get("content") or ""
            docs.append({"content": f"{body}\n{meta}"})
        updates["documents"] = docs
        updates["citations"] = rag.get("citations") or []
    return updates


async def main_agent(state: AgentState) -> dict[str, Any]:
    tools = get_main_agent_tools()
    model = get_main_model().bind_tools(tools)
    docs = state.get("documents") or []
    doc_block = ""
    if docs:
        doc_block = "\n\nRetrieved policy context:\n" + "\n".join(
            str(d.get("content") or d.get("answer") or d) for d in docs
        )
    messages = [
        SystemMessage(content=_SYSTEM + doc_block),
        *(state.get("messages") or []),
    ]
    resp = await model.ainvoke(messages)
    step = int(state.get("step_count") or 0) + 1
    updates: dict[str, Any] = {"messages": [resp], "step_count": step}
    if not getattr(resp, "tool_calls", None):
        text = resp.content if isinstance(resp.content, str) else str(resp.content)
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
