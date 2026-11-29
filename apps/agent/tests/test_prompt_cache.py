"""Prompt-cache request shape. No network."""

from langchain_core.messages import HumanMessage

from agent.evals_cache import _missed_cache, load_dataset
from agent.graph.nodes.main_agent import main_messages
from agent.models.factory import openrouter_chat
from agent.prompt_cache import cache_arm, force_summarize, request_body, summary_limits
from agent.settings import settings


def test_cache_stays_off_until_enabled(monkeypatch):
    monkeypatch.setattr(settings, "prompt_cache_enabled", False)
    assert request_body("thread-1") is None


def test_enabled_request_pins_softly(monkeypatch):
    monkeypatch.setattr(settings, "prompt_cache_enabled", True)
    monkeypatch.setattr(settings, "prompt_cache_ttl", "5m")
    monkeypatch.setattr(settings, "prompt_cache_provider", "anthropic")
    monkeypatch.setattr(settings, "main_model", "anthropic/claude-sonnet-5.5")
    body = request_body("thread-1")
    assert body["session_id"] == "thread-1"
    assert body["cache_control"] == {"type": "ephemeral"}
    assert body["provider"] == {"order": ["anthropic"], "allow_fallbacks": True}


def test_hour_ttl_is_sent(monkeypatch):
    monkeypatch.setattr(settings, "prompt_cache_enabled", True)
    monkeypatch.setattr(settings, "prompt_cache_ttl", "1h")
    monkeypatch.setattr(settings, "main_model", "anthropic/claude-sonnet-5.5")
    assert request_body("thread-1")["cache_control"] == {"type": "ephemeral", "ttl": "1h"}


def test_non_anthropic_model_skips_cache_control(monkeypatch):
    monkeypatch.setattr(settings, "prompt_cache_enabled", True)
    monkeypatch.setattr(settings, "main_model", "openai/gpt-4o-mini")
    monkeypatch.setattr(settings, "prompt_cache_provider", "")
    body = request_body("thread-1")
    assert body == {"session_id": "thread-1"}


def test_eval_off_arm_pins_without_cache_fields(monkeypatch):
    monkeypatch.setattr(settings, "prompt_cache_enabled", True)
    monkeypatch.setattr(settings, "prompt_cache_provider", "anthropic")
    with cache_arm(False, strict=True):
        body = request_body("thread-1")
    assert "cache_control" not in body
    assert "session_id" not in body
    assert body["provider"]["allow_fallbacks"] is False


def test_eval_on_arm_ignores_the_env_flag(monkeypatch):
    monkeypatch.setattr(settings, "prompt_cache_enabled", False)
    monkeypatch.setattr(settings, "main_model", "anthropic/claude-sonnet-5.5")
    monkeypatch.setattr(settings, "prompt_cache_ttl", "5m")
    monkeypatch.setattr(settings, "prompt_cache_provider", "anthropic")
    with cache_arm(True, strict=True):
        body = request_body("thread-9")
    assert body["cache_control"]["type"] == "ephemeral"
    assert body["provider"]["allow_fallbacks"] is False


def test_policy_context_follows_the_cached_instruction(monkeypatch):
    monkeypatch.setattr(settings, "prompt_cache_enabled", True)
    monkeypatch.setattr(settings, "prompt_cache_ttl", "1h")
    monkeypatch.setattr(settings, "main_model", "anthropic/claude-sonnet-5.5")
    messages = main_messages({"documents": [{"content": "Returns within 30 days."}]})
    payload = openrouter_chat("anthropic/claude-sonnet-5.5")._get_request_payload(
        [*messages, HumanMessage(content="What is the return window?")]
    )
    system = payload["messages"][0]
    assert system["content"][0]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert "30 days" not in system["content"][0]["text"]
    assert payload["messages"][1]["role"] == "system"
    assert "30 days" in payload["messages"][1]["content"]
    assert "cache_control" not in payload["messages"][1]["content"]


def test_disabled_prompt_has_the_same_text(monkeypatch):
    monkeypatch.setattr(settings, "prompt_cache_enabled", False)
    messages = main_messages({"documents": [{"content": "Returns within 30 days."}]})
    assert "cache_control" not in messages[0].content[0]
    assert messages[0].content[0]["text"].startswith("You are the main support desk agent")
    assert "30 days" in messages[1].content


def test_force_summarize_is_local():
    before = summary_limits()
    with force_summarize():
        budget, ratio = summary_limits()
        assert budget < before[0]
        assert ratio < before[1]
    assert summary_limits() == before


def test_cache_dataset_covers_chat_and_summary():
    rows = load_dataset()
    kinds = {row["kind"] for row in rows}
    assert {"chat", "summarized"} <= kinds
    summarized = next(row for row in rows if row["kind"] == "summarized")
    assert len(summarized["seed"]) > 9
    assert len(summarized["turns"]) >= 2


def test_short_prefix_is_not_a_cache_miss():
    arm = {"error": None, "cached_tokens": 0}
    turns = [{"calls": [{"prompt_tokens": 100}, {"prompt_tokens": 200}]}]
    assert _missed_cache(arm, turns) is False


def test_stream_keeps_openrouter_cost_and_provider():
    from langchain_core.messages import AIMessageChunk

    model = openrouter_chat(settings.main_model)
    text = model._convert_chunk_to_generation_chunk(
        {"id": "gen-1", "provider": "Anthropic", "choices": [{"delta": {"content": "hi"}}]},
        AIMessageChunk,
        {},
    )
    final = model._convert_chunk_to_generation_chunk(
        {
            "id": "gen-1",
            "provider": "Anthropic",
            "choices": [],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12, "cost": 0.0021},
        },
        AIMessageChunk,
        {},
    )
    assert final.message.response_metadata["openrouter"] == {"cost": 0.0021, "provider": "Anthropic"}
    merged = text.message + final.message
    assert merged.response_metadata["id"] == "gen-1"


def test_stream_records_billed_cost_once():
    from langchain_core.messages import AIMessageChunk

    from agent.billing import capture_costs

    model = openrouter_chat(settings.main_model, "main")
    with capture_costs() as costs:
        model._convert_chunk_to_generation_chunk(
            {"id": "gen-1", "choices": [{"delta": {"content": "hi"}}]}, AIMessageChunk, {}
        )
        model._convert_chunk_to_generation_chunk(
            {"id": "gen-1", "choices": [], "usage": {"prompt_tokens": 1, "completion_tokens": 1, "cost": 0.01}},
            AIMessageChunk,
            {},
        )
    assert costs == [{"source": "main", "cost_usd": 0.01, "generation_id": "gen-1", "provider": None}]


def test_plain_response_records_billed_cost():
    from agent.billing import capture_costs

    model = openrouter_chat(settings.cheap_model, "cheap")
    response = {
        "id": "gen-2",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4, "cost": 0.0005},
    }
    with capture_costs() as costs:
        model._create_chat_result(response)
    assert costs[0]["source"] == "cheap"
    assert costs[0]["cost_usd"] == 0.0005


def test_cost_totals_add_known_costs_and_count_missing():
    from agent.billing import cost_totals

    totals = cost_totals(
        [
            {"source": "main", "cost_usd": 0.002},
            {"source": "cheap", "cost_usd": 0.0001},
            {"source": "main", "cost_usd": None},
        ]
    )
    assert totals == {"cost_usd": 0.0021, "cost_missing": 1, "cost_by_source": {"main": 0.002, "cheap": 0.0001}}
    assert cost_totals([{"source": "main", "cost_usd": None}])["cost_usd"] is None
    assert cost_totals([])["cost_usd"] == 0.0


def test_arm_metrics_keep_turn_calls_and_sum_cost():
    from agent.evals_cache import _arm_metrics

    turns = [
        {
            "message": "hi",
            "e2e_ms": 900.0,
            "calls": [
                {"ttft_any_ms": 300.0, "prompt_tokens": 800, "cached_tokens": 0, "cost_usd": 0.002},
                {"ttft_any_ms": 200.0, "ttft_text_ms": 250.0, "prompt_tokens": 900, "cached_tokens": 700, "cost_usd": 0.001},
            ],
            "costs": [
                {"source": "cheap", "cost_usd": 0.0002},
                {"source": "main", "cost_usd": 0.002},
                {"source": "main", "cost_usd": 0.001},
            ],
        }
    ]
    metrics = _arm_metrics(turns)
    _arm_metrics(turns)
    assert isinstance(turns[0]["calls"], list)
    assert turns[0]["main_cost_usd"] == 0.003
    assert turns[0]["cost_usd"] == 0.0032
    assert metrics["main_cost_usd"] == 0.003
    assert metrics["cost_by_source"] == {"cheap": 0.0002, "main": 0.003}
    assert turns[0]["ttft_any_ms"] == 300.0
    assert turns[0]["ttft_text_ms"] == 250.0
    assert metrics["calls"] == 2
    assert metrics["cache_hit_rate"] == 0.5


def test_long_prefix_without_a_read_is_a_miss():
    arm = {"error": None, "cached_tokens": 0}
    turns = [{"calls": [{"prompt_tokens": 800}, {"prompt_tokens": 900}]}]
    assert _missed_cache(arm, turns) is True
