from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    port: int = 8000
    rag_url: str = "http://localhost:8001"
    mcp_url: str = "http://localhost:3001/mcp"
    database_url: str = "postgresql://support:support@localhost:5432/agent_data"

    openrouter_api_key: str | None = None
    openrouter_base_url: str = "https://openrouter.ai/api/v1"

    # OpenRouter model ids. Swap either slug without changing code.
    cheap_model: str = "anthropic/claude-haiku-5.5"
    main_model: str = "anthropic/claude-sonnet-5.5"
    # Main-agent prompt caching. Off sends a normal request. On sends session_id,
    # a soft provider pin, and cache_control for Anthropic and Google models.
    prompt_cache_enabled: bool = False
    prompt_cache_ttl: str = "5m"  # 5m | 1h
    prompt_cache_provider: str = "anthropic"
    context_token_budget: int = 128_000
    summarize_threshold_ratio: float = 0.7
    keep_recent_messages: int = 8

    email_provider: str = "stub"  # stub | resend (resend not wired yet)
    # Required. api recomputes the same HMAC. No code default.
    approval_secret: str
    # Required. Sent as Authorization: Bearer on every MCP request.
    mcp_auth_token: str
    # Required on every request except /health.
    agent_auth_token: str
    # Required. Sent to RAG.
    rag_auth_token: str
    langsmith_tracing: bool = False
    langsmith_api_key: str | None = None
    langsmith_project: str = "support-agent"
    chat_input_usd_per_million: float | None = None
    chat_output_usd_per_million: float | None = None


settings = Settings()
