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


def test_long_prefix_without_a_read_is_a_miss():
    arm = {"error": None, "cached_tokens": 0}
    turns = [{"calls": [{"prompt_tokens": 800}, {"prompt_tokens": 900}]}]
    assert _missed_cache(arm, turns) is True
