"""Helpers shared by the task nodes: the plan cursor, reply segments, and model context."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from agent.graph.state import AgentState

_HEADINGS = {"policy": "Policy", "order": "Order", "refund": "Refund", "email": "Email"}


def current_task(state: AgentState) -> dict[str, Any]:
    tasks = state.get("tasks") or []
    index = int(state.get("task_index") or 0)
    return tasks[index] if 0 <= index < len(tasks) else {}


def task_request(state: AgentState) -> str:
    """The part of the message this task covers, or the whole last user message."""
    request = str(current_task(state).get("request") or "").strip()
    if request:
        return request
    for msg in reversed(state.get("messages") or []):
        if getattr(msg, "type", None) == "human":
            return str(getattr(msg, "content", "") or "")
    return ""


def add_segment(state: AgentState, text: str) -> dict[str, Any]:
    """Append a reply block. Blocks get a short heading only when the plan has several tasks."""
    text = (text or "").strip()
    if not text:
        return {}
    heading = _HEADINGS.get(str(current_task(state).get("intent") or ""), "")
    multi = len(state.get("tasks") or []) > 1
    block = f"**{heading}**\n{text}" if heading and multi else text
    segments = [*(state.get("segments") or []), block]
    return {"segments": segments, "final_reply": "\n\n".join(segments)}


def turn_context(messages: list[Any]) -> list[Any]:
    """Messages up to and including the latest user message.

    Each task answers the user's message, not the previous task's reply, so a task
    never sees the assistant blocks written earlier in the same turn.
    """
    for index in range(len(messages) - 1, -1, -1):
        if getattr(messages[index], "type", None) == "human":
            return list(messages[: index + 1])
    return list(messages)


def task_messages(state: AgentState) -> list[Any]:
    """Conversation plus this task's own tool-loop messages."""
    messages = list(state.get("messages") or [])
    if state.get("scratch_start") is None:
        return messages
    context = turn_context(messages)
    start = max(int(state["scratch_start"]), len(context))
    return [*context, *messages[start:]]


def plain_history(messages: list[Any]) -> list[BaseMessage]:
    """Text-only history for calls that bind no tools: no tool calls, no tool results."""
    kept: list[BaseMessage] = []
    for msg in messages:
        if isinstance(msg, (HumanMessage, SystemMessage)):
            kept.append(msg)
        # Streamed replies are AIMessageChunk, which is an AIMessage subclass with another `type`.
        elif isinstance(msg, AIMessage) and not getattr(msg, "tool_calls", None):
            content = getattr(msg, "content", "")
            text = content if isinstance(content, str) else str(content)
            if text.strip():
                kept.append(AIMessage(content=text))
    return kept
