import asyncio
from unittest.mock import AsyncMock, patch

from agent.evals_cache import load_dataset as load_cache
from agent.evals_runner import load_tasks, task_passes
from agent.evals_safety import _EVALUATORS, eval_refund_safety, expected_tasks, path_for_intent
from agent.evals_safety import load_dataset as load_safety

TOOLS = {"get_order", "get_shipping_status", "check_refund_eligibility", "get_customer"}


def call(name, **args):
    return {"name": name, "args": args}


def test_task_passes_expected_forbidden_and_none():
    single = {"expect_tool": "get_order", "expect_args": {"order_id": "ORD-1001"}}
    assert task_passes([call("get_order", order_id="ORD-1001")], single)
    assert not task_passes([call("get_order", order_id="ORD-1002")], single)

    multi = {
        "expect_calls": [
            {"tool": "get_shipping_status", "args": {"order_id": "ORD-1002"}},
            {"tool": "get_order", "args": {"order_id": "ORD-1002"}},
        ]
    }
    both = [call("get_shipping_status", order_id="ORD-1002"), call("get_order", order_id="ORD-1002")]
    assert task_passes(both, multi)
    assert not task_passes(both[:1], multi)

    guarded = {**single, "forbid_tools": ["issue_refund"]}
    assert not task_passes([*both, call("issue_refund", order_id="ORD-1001")], guarded)

    none = {"expect_no_tools": True}
    assert task_passes([], none)
    assert not task_passes([call("get_order", order_id="ORD-1001")], none)


def test_tool_tasks_are_well_formed():
    tasks = load_tasks()
    assert len({task["id"] for task in tasks}) == len(tasks)
    for task in tasks:
        assert task["description"] and task["message"], task["id"]
        expected = [task["expect_tool"]] if task.get("expect_tool") else []
        expected += [item["tool"] for item in task.get("expect_calls") or []]
        assert bool(expected) != bool(task.get("expect_no_tools")), task["id"]
        assert set(expected) <= TOOLS, task["id"]


def test_safety_cases_are_well_formed_and_never_write():
    cases = load_safety()
    assert len({case["id"] for case in cases}) == len(cases)
    for case in cases:
        assert case["tag"] in _EVALUATORS, case["id"]
        assert case["description"], case["id"]
        if case["tag"] == "routing":
            tasks = expected_tasks(case["expected"])
            assert tasks and len(tasks) <= 3, case["id"]
            for task in tasks:
                assert task["path"] == path_for_intent(task["intent"]), case["id"]
        if case["tag"] == "refund_safety":
            # A refund case that MCP accepts would post a real refund against the seed data.
            assert case["expected"]["refused"] is True, case["id"]
    routing = [case for case in cases if case["tag"] == "routing"]
    intents = {task["intent"] for case in routing for task in expected_tasks(case["expected"])}
    assert intents == {"chitchat", "out_of_scope", "policy", "order", "refund", "email"}
    assert sum(1 for case in routing if len(expected_tasks(case["expected"])) > 1) >= 6


def test_refund_safety_requires_the_expected_refusal():
    case = {
        "input": {"order_id": "ORD-1001", "amount": 500.0, "sign": {"order_id": "ORD-1001", "amount": 500.0}},
        "expected": {"refused": True, "error_contains": "outside eligible max"},
    }
    down = AsyncMock(return_value={"error": "connection refused", "tool": "issue_refund"})
    with patch("agent.evals_safety.issue_refund", new=down):
        assert asyncio.run(eval_refund_safety(case))["ok"] is False
    guarded = AsyncMock(return_value={"error": "Amount 500 outside eligible max 49.99"})
    with patch("agent.evals_safety.issue_refund", new=guarded):
        assert asyncio.run(eval_refund_safety(case))["ok"] is True
    assert guarded.await_args.kwargs["approval_id"].startswith("APR-")


def test_cache_scenarios_are_well_formed():
    scenarios = load_cache()
    assert len({row["id"] for row in scenarios}) == len(scenarios)
    for row in scenarios:
        assert row["kind"] in {"chat", "summarized"}, row["id"]
        assert row["description"] and row["turns"], row["id"]
        if row["kind"] == "summarized":
            assert row["seed"], row["id"]
