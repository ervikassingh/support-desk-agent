"""Router plan and the per-task graph. No network: models, MCP, and storage are faked."""

import asyncio
import json
from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, SystemMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command

from agent.graph import build_graph
from agent.graph.context import add_segment, plain_history, task_messages
from agent.graph.nodes.main_agent import finish_main, main_messages
from agent.graph.nodes.router import begin_task, respond, route_task
from agent.routing.intent import (
    ROUTER_FAILED_REPLY,
    RouterError,
    build_plan,
    is_retry,
    parse_tasks,
    resolve_retry,
)


def raw(intent, request="", order_id=None, customer_id=None):
    return {"intent": intent, "request": request, "order_id": order_id, "customer_id": customer_id}


def intents(plan):
    return [task["intent"] for task in plan[0]]


def test_parse_tasks_reads_a_task_list_and_the_old_single_shape():
    text = '```json\n{"tasks": [{"intent": "order", "request": "where is ORD-1", "order_id": "ord-1"}]}\n```'
    task = parse_tasks(text, "msg")[0]
    assert task["intent"] == "order" and task["order_id"] == "ORD-1"
    assert parse_tasks('{"intent": "policy", "order_id": null}', "msg")[0]["request"] == "msg"


@pytest.mark.parametrize("bad", ["no json", "{not json}", '{"tasks": []}', '{"tasks": [{"intent": "nope"}]}'])
def test_parse_tasks_rejects_unusable_output(bad):
    with pytest.raises(RouterError):
        parse_tasks(bad, "msg")


@pytest.mark.parametrize(
    "text",
    ["Try again", "try again.", "Please try again!", "retry", "check again", "can you try that again?", "again", "do it again", "one more time"],
)
def test_retry_phrases_are_recognised(text):
    assert is_retry(text)


@pytest.mark.parametrize(
    "text",
    ["hi", "thanks", "what is the return window?", "refund ORD-1001 again", "I tried again and it failed", "where is ORD-1002"],
)
def test_real_messages_are_not_retries(text):
    assert not is_retry(text)


def test_retry_routes_the_last_real_request():
    ask = HumanMessage(content="How long do I have to request a refund?")
    miss = AIMessage(content="I don't have that policy.")
    assert resolve_retry([ask, miss, HumanMessage(content="Try again")]) == ask.content
    # Skips earlier retries, and ignores assistant text.
    assert resolve_retry([ask, miss, HumanMessage(content="try again"), miss, HumanMessage(content="Try again")]) == ask.content
    # Nothing to repeat, or not a retry: the message itself.
    assert resolve_retry([HumanMessage(content="Try again")]) == "Try again"
    assert resolve_retry([ask, miss, HumanMessage(content="thanks")]) == "thanks"


def test_plan_drops_chitchat_next_to_real_work_but_keeps_it_alone():
    assert intents(build_plan([raw("chitchat", "thanks"), raw("order", "ORD-1001")], "m")) == ["order"]
    assert intents(build_plan([raw("chitchat", "hi"), raw("chitchat", "thanks")], "m")) == ["chitchat"]


def test_plan_merges_same_intent_reads_but_never_writes():
    plan, _ = build_plan(
        [raw("order", "status of ORD-1001"), raw("order", "and ORD-1002", order_id="ORD-1002")], "m"
    )
    assert len(plan) == 1 and plan[0]["order_ids"] == ["ORD-1001", "ORD-1002"]
    plan, _ = build_plan([raw("refund", "refund ORD-1001"), raw("refund", "refund ORD-1002")], "m")
    assert [task["order_id"] for task in plan] == ["ORD-1001", "ORD-1002"]


def test_plan_runs_reads_first_then_refund_then_email():
    plan, _ = build_plan(
        [raw("email", "email me"), raw("refund", "refund it"), raw("policy", "return window")], "m"
    )
    assert [task["intent"] for task in plan] == ["policy", "refund", "email"]


def test_plan_keeps_three_tasks_and_reports_the_rest():
    plan, overflow = build_plan(
        [raw("policy", "a"), raw("order", "ORD-1"), raw("out_of_scope", "x"), raw("refund", "r")], "m"
    )
    assert len(plan) == 3 and overflow is True
    assert build_plan([raw("policy", "a")], "m")[1] is False


def test_plan_relabels_a_read_lookup_filed_as_refund_or_out_of_scope():
    plan, _ = build_plan([raw("refund", "is ORD-1001 eligible? eligibility only")], "m")
    assert plan[0]["intent"] == "order"
    plan, _ = build_plan([raw("refund", "I want a refund for ORD-1001")], "m")
    assert plan[0]["intent"] == "refund"


def test_begin_task_picks_gather_only_when_it_helps():
    base = {"messages": [HumanMessage(content="hi")], "task_index": 0}
    refund_no_id = {**base, "tasks": [{"intent": "refund", "order_id": "", "customer_id": "CUS-1"}]}
    refund_id = {**base, "tasks": [{"intent": "refund", "order_id": "ORD-1001", "customer_id": ""}]}
    email_id = {**base, "tasks": [{"intent": "email", "order_id": "ORD-1001", "customer_id": ""}]}
    email_none = {**base, "tasks": [{"intent": "email", "order_id": "", "customer_id": ""}]}
    assert asyncio.run(begin_task(refund_no_id))["phase"] == "gather_refund"
    assert asyncio.run(begin_task(refund_id))["phase"] == "answer"
    assert asyncio.run(begin_task(email_id))["phase"] == "gather_email"
    assert asyncio.run(begin_task(email_none))["phase"] == "answer"
    assert route_task({**refund_id, "phase": "answer"}) == "load_refund_memory"
    assert route_task({**refund_no_id, "phase": "gather_refund"}) == "prepare_main"
    assert route_task({**email_none, "phase": "answer"}) == "draft_email"
    assert route_task({**base, "tasks": [{"intent": "chitchat"}], "phase": "answer"}) == "cheap_agent"
    assert route_task({**base, "tasks": [{"intent": "policy"}], "task_index": 1}) == "respond"


def test_segments_get_headings_only_with_several_tasks():
    one = {"tasks": [{"intent": "order"}], "task_index": 0}
    assert add_segment(one, "Shipped.")["final_reply"] == "Shipped."
    two = {"tasks": [{"intent": "policy"}, {"intent": "order"}], "task_index": 1, "segments": ["**Policy**\nA"]}
    assert add_segment(two, "Shipped.")["final_reply"] == "**Policy**\nA\n\n**Order**\nShipped."
    oos = {"tasks": [{"intent": "order"}, {"intent": "out_of_scope"}], "task_index": 1}
    assert add_segment(oos, "Sorry, no.")["final_reply"] == "Sorry, no."


def test_overflow_note_is_added_once_at_the_end():
    state = {"overflow": True, "segments": ["A"], "tasks": [{"intent": "order"}]}
    update = asyncio.run(respond(state))
    assert update["overflow"] is False and "first requests" in update["final_reply"]
    assert asyncio.run(respond({"overflow": False})) == {}


def test_each_task_sees_the_user_message_not_the_earlier_replies():
    messages = [
        HumanMessage(content="policy and order"),
        AIMessage(content="**Policy** reply"),
        AIMessage(content="", tool_calls=[{"id": "1", "name": "get_order", "args": {}}]),
        ToolMessage(content="{}", tool_call_id="1"),
    ]
    state = {"messages": messages, "scratch_start": 2}
    seen = task_messages(state)
    assert [type(m).__name__ for m in seen] == ["HumanMessage", "AIMessage", "ToolMessage"]
    assert seen[1].tool_calls
    history = plain_history(messages + [AIMessageChunk(content="streamed text")])
    assert [m.content for m in history] == ["policy and order", "**Policy** reply", "streamed text"]


def test_task_prompt_follows_the_cached_base_and_policy_gets_no_lookup_tools():
    state = {
        "tasks": [{"intent": "policy", "request": "return window"}, {"intent": "order"}],
        "task_index": 0,
        "phase": "answer",
        "documents": [{"content": "Returns within 30 days."}],
        "messages": [HumanMessage(content="return window and ORD-1")],
    }
    messages = main_messages(state)
    assert messages[0].content[0]["text"].startswith("You are the main support desk agent")
    second = messages[1].content
    assert "Do not call lookup tools" in second and "Handle only this part: return window" in second
    assert "30 days" in second and "30 days" not in messages[0].content[0]["text"]


def test_refund_gather_only_accepts_an_id_a_tool_returned():
    tool = ToolMessage(content='{"recent_orders": ["ORD-1003"]}', tool_call_id="1")

    def state(text):
        return {"phase": "gather_refund", "task_reply": text, "scratch_start": 1, "messages": [HumanMessage(content="x"), tool]}

    assert asyncio.run(finish_main(state("ORDER_ID: ORD-1003")))["order_id"] == "ORD-1003"
    assert "order_id" not in asyncio.run(finish_main(state("ORDER_ID: ORD-9999")))
    assert "order_id" not in asyncio.run(finish_main(state("ORDER_ID: NONE")))


# ---- whole graph with fake models --------------------------------------------------------------


class FakeCheap:
    def __init__(self, plan=None, fail=False):
        self.plan, self.fail, self.calls = plan, fail, []

    async def ainvoke(self, messages):
        self.calls.append(messages)
        if self.fail:
            raise RuntimeError("down")
        if "You route customer support" in str(messages[0].content):
            return AIMessage(content=json.dumps({"tasks": self.plan}))
        return AIMessage(content="Sorry, I can only help with this store.")


class FakeMain:
    """Streams a tool call first, then an answer, chosen by the task prompt."""

    def __init__(self, gather_id="ORD-1003"):
        self.gather_id = gather_id
        self.writers = 0

    def bind_tools(self, _tools):
        return self

    def bind(self, **_kwargs):
        return self

    async def ainvoke(self, messages):
        self.writers += 1
        return AIMessage(content="Thanks, your refund request is moving along.")

    async def astream(self, messages):
        system = " ".join(str(m.content) for m in messages if isinstance(m, SystemMessage))
        after_tool = isinstance(messages[-1], ToolMessage)
        if "ORDER_ID" in system:
            if after_tool:
                yield AIMessageChunk(content=f"ORDER_ID: {self.gather_id}")
            else:
                yield AIMessageChunk(content="", tool_calls=[_call("get_customer", {"customer_id": "CUS-1"})])
        elif "collect facts for an email" in system:
            if after_tool:
                yield AIMessageChunk(content="ORD-1001 was delivered. Total $49.99.")
            else:
                yield AIMessageChunk(content="", tool_calls=[_call("get_order", {"order_id": "ORD-1001"})])
        elif "Task: policy question" in system:
            yield AIMessageChunk(content="Returns are accepted within 30 days.")
        elif after_tool:
            yield AIMessageChunk(content="ORD-1002 is in transit.")
        else:
            yield AIMessageChunk(content="", tool_calls=[_call("get_order", {"order_id": "ORD-1002"})])


def _call(name, args):
    return {"name": name, "args": args, "id": f"call-{name}", "type": "tool_call"}


async def fake_mcp(name, arguments):
    if name == "get_order":
        return {"order_id": arguments["order_id"], "customer_id": "CUS-1", "status": "shipped"}
    if name == "get_customer":
        return {"customer_id": "CUS-1", "recent_orders": [{"order_id": "ORD-1003"}]}
    if name == "check_refund_eligibility":
        return {"eligible": True, "max_amount": 49.99}
    return {"error": f"unexpected {name}"}


def run_graph(cheap, main, scenario):
    """Patch every model and network edge, build the real graph, then run `scenario(graph)`."""

    async def go():
        graph = build_graph(checkpointer=InMemorySaver(), store=InMemoryStore())
        return await scenario(graph)

    mcp = AsyncMock(side_effect=fake_mcp)
    with (
        patch("agent.routing.intent.get_cheap_model", return_value=cheap),
        patch("agent.graph.nodes.cheap.get_cheap_model", return_value=cheap),
        patch("agent.graph.nodes.main_agent.get_main_model", return_value=main),
        patch("agent.graph.nodes.flow_reply.get_main_model", return_value=main),
        patch("agent.graph.nodes.main_agent.rag_retrieve", new=AsyncMock(return_value={"documents": []})),
        patch("agent.graph.nodes.refund.call_mcp_tool", new=mcp),
        patch("agent.tools.mcp.adapters.call_mcp_tool", new=mcp),
        patch(
            "agent.graph.nodes.refund.issue_refund",
            new=AsyncMock(return_value={"ok": True}),
        ),
        patch(
            "agent.graph.nodes.email.send_email",
            return_value={"ok": True, "status": "sent", "email_id": "E1"},
        ),
    ):
        return asyncio.run(go()), mcp


def cfg(name):
    return {"configurable": {"thread_id": name}}


def test_two_read_tasks_run_separately_and_share_one_reply():
    plan = [raw("policy", "return window?"), raw("order", "where is ORD-1002", order_id="ORD-1002")]

    async def scenario(graph):
        return await graph.ainvoke({"messages": [HumanMessage(content="return window? where is ORD-1002")]}, cfg("t1"))

    (state, mcp) = run_graph(FakeCheap(plan), FakeMain(), scenario)
    reply = state["final_reply"]
    assert reply.index("**Policy**") < reply.index("**Order**")
    assert "30 days" in reply and "in transit" in reply
    assert [call.args[0] for call in mcp.await_args_list] == ["get_order"]


def test_try_again_routes_the_earlier_question_and_retrieves_for_it():
    class RouterByText(FakeCheap):
        async def ainvoke(self, messages):
            self.calls.append(messages)
            if "You route customer support" in str(messages[0].content):
                text = messages[1].content
                intent = "chitchat" if text.lower().startswith("try again") else "policy"
                return AIMessage(content=json.dumps({"tasks": [raw(intent, text)]}))
            return AIMessage(content="Hello!")

    async def scenario(graph):
        config = cfg("t-retry")
        await graph.ainvoke({"messages": [HumanMessage(content="How long do I have to request a refund?")]}, config)
        return await graph.ainvoke({"messages": [HumanMessage(content="Try again")]}, config)

    (state, _) = run_graph(RouterByText(), FakeMain(), scenario)
    assert state["tasks"][0]["intent"] == "policy"
    assert state["tasks"][0]["request"] == "How long do I have to request a refund?"


def test_router_failure_gives_a_retry_reply_and_calls_no_agent():
    cheap, main = FakeCheap(fail=True), FakeMain()

    async def scenario(graph):
        return await graph.ainvoke({"messages": [HumanMessage(content="hello")]}, cfg("t2"))

    (state, _) = run_graph(cheap, main, scenario)
    assert state["final_reply"] == ROUTER_FAILED_REPLY
    assert main.writers == 0 and len(cheap.calls) == 1


def test_out_of_scope_part_gets_a_cheap_decline_after_the_order_answer():
    plan = [raw("order", "where is ORD-1002", order_id="ORD-1002"), raw("out_of_scope", "who won the match")]

    async def scenario(graph):
        return await graph.ainvoke({"messages": [HumanMessage(content="where is ORD-1002? who won the match?")]}, cfg("t3"))

    (state, _) = run_graph(FakeCheap(plan), FakeMain(), scenario)
    assert state["final_reply"].endswith("Sorry, I can only help with this store.")
    assert "**Order**" in state["final_reply"] and "**Out" not in state["final_reply"]


def test_refund_then_email_queue_runs_through_both_approvals():
    plan = [raw("email", "email me a confirmation", order_id="ORD-1001"), raw("refund", "refund ORD-1001", order_id="ORD-1001")]
    main = FakeMain()

    async def scenario(graph):
        config = cfg("t4")
        first = await graph.ainvoke({"messages": [HumanMessage(content="refund ORD-1001 and email me")]}, config)
        paused_first = (await graph.aget_state(config)).tasks[0].interrupts[0].value["type"]
        second = await graph.ainvoke(Command(resume={"decision": "approve"}), config)
        paused_second = (await graph.aget_state(config)).tasks[0].interrupts[0].value["type"]
        third = await graph.ainvoke(Command(resume={"confirmed": True}), config)
        return first, paused_first, second, paused_second, third

    (first, paused_first, second, paused_second, third), _ = run_graph(FakeCheap(plan), main, scenario)

    # Refund runs before email even though the customer said email first. Model text, then the exact status line.
    assert paused_first == "refund_approval"
    assert first["final_reply"].startswith("**Refund**\nThanks, your refund request is moving along.")
    assert "Refund draft ready for ORD-1001 ($49.99)" in first["final_reply"]
    assert "Email" not in first["final_reply"].split("Refund draft")[0]

    # After the operator approves: only new blocks, and the queued email draft appears with the refund outcome first.
    assert paused_second == "email_confirm"
    assert "Refund issued for ORD-1001 ($49.99" in second["final_reply"]
    assert "Refund draft ready" not in second["final_reply"]
    assert "I've drafted this email for you" in second["final_reply"]
    assert second["final_reply"].index("Refund issued") < second["final_reply"].index("drafted this email")

    # After the customer confirms: just the send result.
    assert third["final_reply"].startswith("**Email**\nEmail sent")
    assert "drafted" not in third["final_reply"]


def test_refund_without_an_order_id_gathers_it_from_a_tool_result():
    plan = [raw("refund", "refund my last order", customer_id="CUS-1")]

    async def scenario(graph):
        config = cfg("t5")
        state = await graph.ainvoke({"messages": [HumanMessage(content="refund my last order, I'm CUS-1")]}, config)
        return state, (await graph.aget_state(config)).values["refund_draft"]

    ((state, draft), _) = run_graph(FakeCheap(plan), FakeMain("ORD-1003"), scenario)
    assert draft["order_id"] == "ORD-1003"
    assert "Refund draft ready for ORD-1003" in state["final_reply"]


def test_refund_gather_cannot_invent_an_order_id():
    plan = [raw("refund", "refund my last order", customer_id="CUS-1")]

    async def scenario(graph):
        return await graph.ainvoke({"messages": [HumanMessage(content="refund my last order, I'm CUS-1")]}, cfg("t6"))

    (state, _) = run_graph(FakeCheap(plan), FakeMain("ORD-9999"), scenario)
    assert "ORD-9999" not in state["final_reply"]
    assert "I can draft a refund once I have the order id." in state["final_reply"]
