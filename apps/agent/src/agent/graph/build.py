"""Compile the support-desk LangGraph with PostgresSaver + PostgresStore.

The router only plans. Each planned task then runs through its own agent call,
and `advance` moves to the next task until the plan is done:

    summarize → router → begin_task → (cheap_agent | main agent | refund | email) → advance → begin_task …
"""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from agent.graph.nodes.cheap import cheap_agent
from agent.graph.nodes.email import await_email_confirm, draft_email, send_email_node
from agent.graph.nodes.flow_reply import refund_reply_draft, refund_reply_outcome
from agent.graph.nodes.main_agent import (
    after_finish,
    after_main,
    finish_main,
    main_agent,
    prepare_main,
    stop_tool_loop,
)
from agent.graph.nodes.refund import (
    after_draft,
    await_refund_approval,
    draft_refund,
    issue_refund_node,
    load_refund_memory_node,
)
from agent.graph.nodes.router import advance, begin_task, respond, route_intent, route_task
from agent.graph.nodes.summarize import summarize_if_needed
from agent.graph.state import AgentState
from agent.tools import get_main_agent_tools


def build_graph(*, checkpointer: Any, store: Any):
    async def load_memory(state: AgentState) -> dict:
        return await load_refund_memory_node(state, store=store)

    async def issue_refund(state: AgentState) -> dict:
        return await issue_refund_node(state, store=store)

    builder = StateGraph(AgentState)
    builder.add_node("summarize", summarize_if_needed)
    builder.add_node("router", route_intent)
    builder.add_node("begin_task", begin_task)
    builder.add_node("cheap_agent", cheap_agent)
    builder.add_node("prepare_main", prepare_main)
    builder.add_node("main_agent", main_agent)
    builder.add_node("tools", ToolNode(get_main_agent_tools()))
    builder.add_node("stop_tool_loop", stop_tool_loop)
    builder.add_node("finish_main", finish_main)
    builder.add_node("load_refund_memory", load_memory)
    builder.add_node("draft_refund", draft_refund)
    builder.add_node("refund_reply_draft", refund_reply_draft)
    builder.add_node("await_refund_approval", await_refund_approval)
    builder.add_node("issue_refund", issue_refund)
    builder.add_node("refund_reply_outcome", refund_reply_outcome)
    builder.add_node("draft_email", draft_email)
    builder.add_node("await_email_confirm", await_email_confirm)
    builder.add_node("send_email", send_email_node)
    builder.add_node("advance", advance)
    builder.add_node("respond", respond)

    builder.add_edge(START, "summarize")
    builder.add_edge("summarize", "router")
    builder.add_edge("router", "begin_task")
    builder.add_conditional_edges(
        "begin_task",
        route_task,
        {
            "cheap_agent": "cheap_agent",
            "prepare_main": "prepare_main",
            "load_refund_memory": "load_refund_memory",
            "draft_email": "draft_email",
            "respond": "respond",
        },
    )
    builder.add_edge("cheap_agent", "advance")

    builder.add_edge("prepare_main", "main_agent")
    builder.add_conditional_edges(
        "main_agent",
        after_main,
        {"tools": "tools", "stop": "stop_tool_loop", "done": "finish_main"},
    )
    builder.add_edge("tools", "main_agent")
    builder.add_edge("stop_tool_loop", "finish_main")
    builder.add_conditional_edges(
        "finish_main",
        after_finish,
        {
            "load_refund_memory": "load_refund_memory",
            "draft_email": "draft_email",
            "advance": "advance",
        },
    )

    builder.add_edge("load_refund_memory", "draft_refund")
    builder.add_edge("draft_refund", "refund_reply_draft")
    builder.add_conditional_edges(
        "refund_reply_draft",
        after_draft,
        {"await_refund_approval": "await_refund_approval", "respond": "advance"},
    )
    builder.add_edge("await_refund_approval", "issue_refund")
    builder.add_edge("issue_refund", "refund_reply_outcome")
    builder.add_edge("refund_reply_outcome", "advance")

    builder.add_edge("draft_email", "await_email_confirm")
    builder.add_edge("await_email_confirm", "send_email")
    builder.add_edge("send_email", "advance")

    builder.add_edge("advance", "begin_task")
    builder.add_edge("respond", END)

    # Up to three tasks, each with its own tool loop, need more than the default 25 steps.
    return builder.compile(checkpointer=checkpointer, store=store).with_config(recursion_limit=100)
