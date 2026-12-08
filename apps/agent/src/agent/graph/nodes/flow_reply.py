"""Agent calls for the refund and email flows.

The flows stay code: eligibility checks, the draft, the approval interrupts, and the
money movement never go through a model. The main model only writes words around the
facts those steps produce. For refunds, code appends an exact status line after the
model text, so order ids, amounts, and states are never left to the model.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from langchain_core.messages import AIMessage, SystemMessage

from agent.graph.context import add_segment, plain_history, task_request, turn_context
from agent.graph.state import AgentState
from agent.models import get_main_model

logger = logging.getLogger(__name__)

_REFUND_SYSTEM = """You write the customer-facing chat message for a refund request at a store's support desk.
The system already did the work (checked the order, drafted the refund, or recorded the operator's decision).
You only explain it. The facts are below.
- Write one or two short, warm sentences.
- Never state order ids, amounts, or approval ids. An exact status line is added after your text.
- Never say a refund was issued unless the stage is "issued". Never promise a date or an outcome.
- Operators approve refunds in the dashboard. Do not ask the customer to approve anything.
- If the stage is "stopped", say what the customer can do next, based on the status line."""

_EMAIL_SYSTEM = """You write the body of an email from a store's support desk to a customer.
Write plain text, no markdown, at most 120 words.
- Start with "Hello," and end with "Thank you for contacting us."
- Use only the facts below. Do not invent order details, dates, or amounts.
- Do not say a refund was issued unless the earlier results say it was.
- No placeholders, no subject line, no signature block."""

_CLAIMS_DONE = re.compile(r"\b(issued|refunded|processed)\b", re.IGNORECASE)


async def _write(system: str, facts: dict[str, Any], state: AgentState) -> str:
    """One main-model call, no tools. Returns "" when the model fails."""
    lines = "\n".join(f"- {key}: {value}" for key, value in facts.items() if value not in ("", None, [], {}))
    messages = [
        SystemMessage(content=f"{system}\n\nFacts:\n{lines}"),
        *plain_history(turn_context(list(state.get("messages") or []))),
    ]
    try:
        resp = await get_main_model().ainvoke(messages)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Flow reply model failed (%s); using the status line only", exc)
        return ""
    return (resp.content if isinstance(resp.content, str) else str(resp.content)).strip()


async def _refund_reply(state: AgentState, stage: str) -> dict[str, Any]:
    status = str(state.get("flow_status") or "").strip()
    draft = state.get("refund_draft") or {}
    approval = state.get("approval") or {}
    facts = {
        "stage": stage,
        "customer request": task_request(state),
        "status line (added after your text)": status,
        "order": draft.get("order_id") or state.get("order_id"),
        "operator note": approval.get("note") if stage in ("issued", "rejected", "failed") else "",
        "earlier notes on the order": state.get("gather_notes"),
    }
    text = await _write(_REFUND_SYSTEM, facts, state)
    if stage != "issued" and _CLAIMS_DONE.search(text):
        text = ""
    reply = f"{text}\n\n{status}".strip()
    return {"messages": [AIMessage(content=reply)], **add_segment(state, reply)}


async def refund_reply_draft(state: AgentState) -> dict[str, Any]:
    """After draft_refund: a draft waiting for approval, or the reason there is none."""
    has_draft = bool((state.get("refund_draft") or {}).get("order_id"))
    return await _refund_reply(state, "draft" if has_draft else "stopped")


async def refund_reply_outcome(state: AgentState) -> dict[str, Any]:
    """After the operator decision: issued, failed, or rejected."""
    return await _refund_reply(state, str(state.get("refund_outcome") or "failed"))


async def write_email_body(state: AgentState, order_id: str, fallback: str) -> str:
    """Email body from the gathered facts and this turn's earlier results. Falls back to the template."""
    facts = {
        "customer request": task_request(state),
        "order": order_id,
        "order and customer facts": state.get("gather_notes"),
        "earlier results this turn": "\n".join(state.get("segments") or []),
    }
    text = await _write(_EMAIL_SYSTEM, facts, state)
    return text or fallback
