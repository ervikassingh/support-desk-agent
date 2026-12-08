"""Shared LangGraph agent state."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from langgraph.graph.message import add_messages
from typing_extensions import TypedDict

Intent = Literal["chitchat", "policy", "order", "refund", "email", "out_of_scope"]

# "answer": the main agent writes the reply. "gather_*": the main agent only reads,
# and its notes feed the refund or email flow that runs next.
Phase = Literal["answer", "gather_refund", "gather_email"]


class AgentState(TypedDict, total=False):
    messages: Annotated[list[Any], add_messages]
    # Plan for the current turn, set by the router. `task_index` is the task that runs now.
    tasks: list[dict[str, Any]]
    task_index: int
    overflow: bool
    # Reply blocks produced this turn (or since the last approval resume), joined into final_reply.
    segments: list[str]
    intent: Intent
    phase: Phase
    scratch_start: int
    task_reply: str
    gather_notes: str
    flow_status: str
    customer_id: str
    order_id: str
    documents: list[dict[str, Any]]
    citations: list[dict[str, Any]]
    refund_draft: dict[str, Any]
    email_draft: dict[str, Any]
    refund_memory: list[dict[str, Any]]
    approval: dict[str, Any]
    refund_outcome: Literal["issued", "failed", "rejected"]
    email_confirmed: bool
    step_count: int
    token_count: int
    summary: str
    final_reply: str
    interrupt_kind: Literal["none", "refund", "email"]
