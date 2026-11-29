import asyncio

import httpx

from rag.answer import _combine_usage
from rag.billing import capture_costs, cost_totals
from rag.evals.judge import _record_ragas_call


def test_usage_adds_billed_answer_and_embedding():
    usage = _combine_usage({"prompt_tokens": 5, "cost_usd": 0.0001}, {"called": True, "cost_usd": 0.002})
    assert usage["cost_usd"] == 0.0021
    assert usage["cost_missing"] == 0


def test_usage_counts_a_missing_answer_cost():
    usage = _combine_usage({"cost_usd": 0.0001}, {"called": True, "cost_usd": None})
    assert usage["cost_usd"] == 0.0001
    assert usage["cost_missing"] == 1


def test_refusal_has_only_the_embedding_cost():
    usage = _combine_usage({"cost_usd": 0.0001}, None)
    assert usage == {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "embedding_tokens": 0,
        "cost_usd": 0.0001,
        "cost_missing": 0,
    }


def test_ragas_responses_are_billed_to_the_judge():
    request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    response = httpx.Response(
        200,
        json={"id": "gen-9", "choices": [], "usage": {"cost": 0.003}},
        request=request,
    )
    with capture_costs() as costs:
        asyncio.run(_record_ragas_call(response))
    assert cost_totals(costs) == {"cost_usd": 0.003, "cost_missing": 0, "cost_by_source": {"judge": 0.003}}
    assert costs[0]["generation_id"] == "gen-9"
