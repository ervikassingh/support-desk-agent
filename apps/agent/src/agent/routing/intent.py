"""Router: turns the latest customer message into an ordered plan of tasks.

The router never answers the customer. It returns tasks; each task is then run by
the cheap agent, the main agent, or the refund/email flow with its own prompt.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from agent.graph.state import Intent
from agent.models import get_cheap_model

logger = logging.getLogger(__name__)

INTENTS: tuple[str, ...] = ("chitchat", "policy", "order", "refund", "email", "out_of_scope")
MAX_TASKS = 3
READ_INTENTS = frozenset({"chitchat", "out_of_scope", "policy", "order"})
_WRITE_ORDER = {"refund": 1, "email": 2}

_SYSTEM = """You route customer support messages for a store. You never answer the customer.
Split the latest message into the separate requests it contains, in the order they appear.
Return JSON only:
{"tasks": [{"intent": "<label>", "request": "<the part of the message for this task>", "order_id": "<or null>", "customer_id": "<or null>"}]}

Labels:
- chitchat: greetings, thanks, small talk, no support task
- policy: return/shipping/account policy questions, with no specific order or customer to look up
- order: order status, tracking, what's in my order, a customer lookup (CUS- ids), or a refund eligibility check that does not ask to issue a refund
- refund: wants money back issued / cancel and refund. "Is it eligible?" is order, not refund
- email: wants an email sent (confirmation, receipt, written summary)
- out_of_scope: unrelated to this store's support

Rules:
- One task per distinct request. A message with a single request has exactly one task.
- Do not split one request into several tasks. Several order ids in one lookup stay one order task.
- A conditional such as "check if it is eligible and if so refund it" is one task for the action (refund).
- A refund or email for several orders is one task per order.
- "request" is the part of the message that task covers, copied or lightly trimmed.
- Extract ORD-#### order ids and CUS-# or CUS-GUEST customer ids when present.
- If an id is missing, or the customer says it is unknown, null, or none, return null for that field.
- Never invent an id."""

ROUTER_FAILED_REPLY = "Sorry, I couldn't process that just now. Please try sending it again."


class RouterError(RuntimeError):
    """The router model failed or returned something that is not a usable plan."""


def _read_lookup(text: str) -> Intent | None:
    """Eligibility checks and customer lookups are main-agent reads, not the refund flow."""
    lower = text.lower()
    wants_refund = any(
        phrase in lower
        for phrase in ("want a refund", "money back", "return my money", "issue a refund", "refund me")
    )
    wants_email = any(
        phrase in lower
        for phrase in ("send me an email", "email me", "email confirmation", "send email")
    )
    if not wants_refund and ("eligib" in lower or "check eligibility" in lower):
        return "order"
    if not wants_refund and not wants_email and ("customer" in lower or re.search(r"\bcus-", lower)):
        return "order"
    return None


_MISSING_IDS = frozenset({"", "null", "none", "unknown", "undefined", "n/a", "na", "nil"})


def _missing_id(value: Any) -> bool:
    if value is None:
        return True
    return str(value).strip().lower() in _MISSING_IDS


def normalize_order_id(value: Any) -> str:
    """Keep a real ORD-#### id. Null, blank, and words like 'unknown' are missing."""
    if _missing_id(value):
        return ""
    match = re.search(r"ORD-\d+", str(value), re.I)
    return match.group(0).upper() if match else ""


def normalize_customer_id(value: Any) -> str:
    """MCP ids are CUS-1 and CUS-GUEST. Accept the old CUST- prefix too."""
    if _missing_id(value):
        return ""
    text = re.sub(r"\bCUST-", "CUS-", str(value), flags=re.I)
    match = re.search(r"CUS-(?:GUEST|\d+)", text, re.I)
    return match.group(0).upper() if match else ""


def _all_order_ids(text: str) -> list[str]:
    return [m.upper() for m in re.findall(r"ORD-\d+", text, re.I)]


def _all_customer_ids(text: str) -> list[str]:
    text = re.sub(r"\bCUST-", "CUS-", text, flags=re.I)
    return [m.upper() for m in re.findall(r"CUS-(?:GUEST|\d+)", text, re.I)]


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(item for item in items if item))


def last_user_text(messages: list[Any]) -> str:
    for msg in reversed(messages):
        content = getattr(msg, "content", None) or (msg.get("content") if isinstance(msg, dict) else "")
        role = getattr(msg, "type", None) or (msg.get("role") if isinstance(msg, dict) else "")
        if role in ("human", "user"):
            return content if isinstance(content, str) else str(content)
    if messages:
        last = messages[-1]
        return str(getattr(last, "content", "") or last)
    return ""


_RETRY = re.compile(
    r"^(?:(?:please|pls|can you|could you|just|now)\s+)*"
    r"(?:(?:try|check|search|ask|answer|do|run|look it up)(?: it| that| this)?\s+)?"
    r"(?:again|once more|one more time)(?:\s+please)?$"
    r"|^(?:please\s+)?retry(?:\s+please)?$"
)


def is_retry(text: str) -> bool:
    """True for a message that only asks to repeat the last request, e.g. "try again"."""
    return bool(_RETRY.match(re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", text)).strip().lower()))


def resolve_retry(messages: list[Any]) -> str:
    """The text to route. A bare "try again" stands for the last real request before it.

    Alone it reads as chitchat, so the turn would skip retrieval and tool lookups.
    """
    humans: list[str] = []
    for msg in messages:
        role = getattr(msg, "type", None) or (msg.get("role") if isinstance(msg, dict) else "")
        if role in ("human", "user"):
            content = getattr(msg, "content", None) or (msg.get("content") if isinstance(msg, dict) else "")
            humans.append(content if isinstance(content, str) else str(content))
    if len(humans) > 1 and is_retry(humans[-1]):
        for earlier in reversed(humans[:-1]):
            if not is_retry(earlier):
                return earlier
    return last_user_text(messages)


def parse_tasks(raw: str, message: str) -> list[dict[str, Any]]:
    """Parse the router JSON. Raises RouterError when there is no usable task."""
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        raise RouterError("router returned no JSON object")
    try:
        data = json.loads(raw[start : end + 1])
    except json.JSONDecodeError as exc:
        raise RouterError(f"router returned invalid JSON: {exc}") from exc
    items = data.get("tasks")
    if not items and data.get("intent"):
        items = [data]
    if not isinstance(items, list):
        raise RouterError("router JSON has no tasks list")

    tasks: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict) or item.get("intent") not in INTENTS:
            continue
        request = str(item.get("request") or "").strip() or message
        tasks.append(
            {
                "intent": item["intent"],
                "request": request,
                "order_id": normalize_order_id(item.get("order_id")),
                "customer_id": normalize_customer_id(item.get("customer_id")),
            }
        )
    if not tasks:
        raise RouterError("router returned no valid task")
    return tasks


def build_plan(raw_tasks: list[dict[str, Any]], message: str) -> tuple[list[dict[str, Any]], bool]:
    """Turn the router's tasks into the ordered list the graph runs.

    Fixes tasks the model filed as refund/out_of_scope when they are read lookups, fills ids
    from the task text, drops chitchat next to real work, merges same-intent read tasks,
    runs reads before writes (refund, then email), and keeps at most MAX_TASKS.
    Returns the tasks and whether any were left out.
    """
    tasks: list[dict[str, Any]] = []
    for raw in raw_tasks:
        request = str(raw.get("request") or message)
        intent = raw["intent"]
        if intent in ("refund", "out_of_scope") and _read_lookup(request) == "order":
            intent = "order"
        order_ids = _unique([normalize_order_id(raw.get("order_id")), *_all_order_ids(request)])
        customer_ids = _unique([normalize_customer_id(raw.get("customer_id")), *_all_customer_ids(request)])
        tasks.append(
            {
                "intent": intent,
                "request": request,
                "order_id": order_ids[0] if order_ids else "",
                "customer_id": customer_ids[0] if customer_ids else "",
                "order_ids": order_ids,
                "customer_ids": customer_ids,
            }
        )

    if any(task["intent"] != "chitchat" for task in tasks):
        tasks = [task for task in tasks if task["intent"] != "chitchat"]

    merged: list[dict[str, Any]] = []
    for task in tasks:
        twin = next(
            (m for m in merged if m["intent"] == task["intent"] and task["intent"] in READ_INTENTS),
            None,
        )
        if twin is None:
            merged.append(task)
            continue
        twin["request"] = f"{twin['request']} {task['request']}".strip()
        twin["order_ids"] = _unique([*twin["order_ids"], *task["order_ids"]])
        twin["customer_ids"] = _unique([*twin["customer_ids"], *task["customer_ids"]])
        twin["order_id"] = twin["order_ids"][0] if twin["order_ids"] else ""
        twin["customer_id"] = twin["customer_ids"][0] if twin["customer_ids"] else ""

    merged.sort(key=lambda task: _WRITE_ORDER.get(task["intent"], 0))
    return merged[:MAX_TASKS], len(merged) > MAX_TASKS


async def classify_intent(messages: list[Any]) -> list[dict[str, Any]]:
    """Ask the cheap model for the task list. Raises RouterError on any failure."""
    message = resolve_retry(messages)
    try:
        model = get_cheap_model()
        resp = await model.ainvoke([SystemMessage(content=_SYSTEM), HumanMessage(content=message)])
    except Exception as exc:  # noqa: BLE001
        raise RouterError(f"router model failed: {exc}") from exc
    raw = resp.content if isinstance(resp.content, str) else str(resp.content)
    return parse_tasks(raw, message)


async def plan_message(messages: list[Any]) -> tuple[list[dict[str, Any]], bool]:
    raw = await classify_intent(messages)
    return build_plan(raw, resolve_retry(messages))
