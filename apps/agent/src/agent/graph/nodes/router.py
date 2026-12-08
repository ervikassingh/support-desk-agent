"""Router and plan cursor. The router only plans; task nodes write the replies."""

from __future__ import annotations

import logging
from typing import Any, Literal

from langchain_core.messages import AIMessage

from agent.graph.context import add_segment
from agent.graph.state import AgentState
from agent.routing.intent import (
    ROUTER_FAILED_REPLY,
    RouterError,
    normalize_customer_id,
    normalize_order_id,
    plan_message,
)

logger = logging.getLogger(__name__)

OVERFLOW_NOTE = "That was a lot at once. I handled the first requests above; please send the rest in a new message."


async def route_intent(state: AgentState) -> dict[str, Any]:
    reset: dict[str, Any] = {
        "task_index": 0,
        "overflow": False,
        "segments": [],
        "interrupt_kind": "none",
        "final_reply": "",
    }
    try:
        tasks, overflow = await plan_message(list(state.get("messages") or []))
    except RouterError as exc:
        # No guessing: the turn makes no state change except a polite retry reply.
        logger.error("Router failed: %s", exc)
        return {
            **reset,
            "tasks": [],
            "segments": [ROUTER_FAILED_REPLY],
            "final_reply": ROUTER_FAILED_REPLY,
            "messages": [AIMessage(content=ROUTER_FAILED_REPLY)],
        }
    return {**reset, "tasks": tasks, "overflow": overflow}


async def begin_task(state: AgentState) -> dict[str, Any]:
    """Load the current task into state and pick how it runs."""
    tasks = state.get("tasks") or []
    index = int(state.get("task_index") or 0)
    if index >= len(tasks):
        return {}
    task = tasks[index]
    intent = task["intent"]
    # A refund or email with no id of its own keeps the last known one, as before.
    order_id = normalize_order_id(task.get("order_id")) or normalize_order_id(state.get("order_id"))
    customer_id = normalize_customer_id(task.get("customer_id")) or normalize_customer_id(
        state.get("customer_id")
    )
    phase = "answer"
    if intent == "refund" and not order_id:
        phase = "gather_refund"
    elif intent == "email" and (order_id or customer_id):
        phase = "gather_email"
    return {
        "intent": intent,
        "order_id": order_id,
        "customer_id": customer_id,
        "phase": phase,
        "scratch_start": len(state.get("messages") or []),
        "step_count": 0,
        "task_reply": "",
        "gather_notes": "",
        "flow_status": "",
    }


def route_task(
    state: AgentState,
) -> Literal["cheap_agent", "prepare_main", "load_refund_memory", "draft_email", "respond"]:
    tasks = state.get("tasks") or []
    index = int(state.get("task_index") or 0)
    if index >= len(tasks):
        return "respond"
    intent = tasks[index]["intent"]
    phase = state.get("phase") or "answer"
    if intent in ("chitchat", "out_of_scope"):
        return "cheap_agent"
    if phase in ("gather_refund", "gather_email"):
        return "prepare_main"
    if intent == "refund":
        return "load_refund_memory"
    if intent == "email":
        return "draft_email"
    return "prepare_main"


async def advance(state: AgentState) -> dict[str, Any]:
    return {"task_index": int(state.get("task_index") or 0) + 1}


async def respond(state: AgentState) -> dict[str, Any]:
    """End of the plan. Say so when the router left tasks out."""
    if not state.get("overflow"):
        return {}
    return {"overflow": False, **add_segment({**state, "tasks": []}, OVERFLOW_NOTE)}
