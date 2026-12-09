# agent

Python FastAPI service on `:8000` that runs each conversation as one LangGraph `StateGraph`. It routes every message, answers from RAG context or MCP read tools, and pauses refunds and emails with `interrupt()` until a human decides. Thread checkpoints and operator notes live in Postgres, so a paused run survives restarts.

Code: `apps/agent/src/agent/`. Graph in `graph/build.py`, nodes in `graph/nodes/`, routing in `routing/intent.py`, MCP adapters in `tools/mcp/`.

## Endpoints

| Method | Path | Does |
| --- | --- | --- |
| GET | `/health` | `ok` when Postgres memory is ready and the graph compiled, else `degraded` |
| POST | `/chat` | `{message, threadId?}`. Runs one turn, or resumes an open email confirmation. Returns `{reply, threadId, status: ok\|interrupted, interrupt?}` |
| POST | `/threads/{id}/resume` | `{decision: approve\|edit\|reject, amount?, note?}`. Resumes a paused refund only. 404 if nothing is paused, 400 if paused for email. Returns `outcome: issued\|failed\|rejected` |
| GET | `/threads?limit=50` | Saved chats, newest first, with status and latest approval status |
| GET | `/threads/{id}` | One chat with its messages and approvals. 404 if unknown |
| GET | `/approvals?state=pending\|decided` | Pending approvals oldest first, or decided ones newest first |
| POST | `/evals/run` | `{n=5, k=5}`. Tool-call eval through the live graph |

Everything except `/health` returns 503 if the graph did not compile. The history endpoints return 503 if their tables could not be created.

## Chat history

`history.py` keeps what the user and operator saw, separate from the LangGraph checkpoint, in three Postgres tables created at startup:

- `chat_threads`: id, title (first message), status (`active`, `awaiting_approval`, `awaiting_email`), timestamps.
- `chat_messages`: every user message and agent reply, plus the operator's result after a resume.
- `refund_approvals`: one row per refund pause, with the draft. Status `pending`, then `issued`, `failed`, or `rejected` with decision, final amount, note, and result. At most one pending row per thread.

`POST /chat` and `POST /threads/{id}/resume` write these after the graph returns. A write failure is logged and never fails the request.

## LangGraph

```mermaid
flowchart TD
  startNode([POST /chat]) --> summarize["summarize<br/>if est. tokens ≥ 70% of budget<br/>skipped while an interrupt is open"]
  summarize --> router["router · CHEAP_MODEL<br/>plans up to 3 tasks, never replies<br/>on failure: retry message, no guessing"]
  router --> begin["begin_task<br/>load task ids, pick the phase"]

  begin -->|chitchat, out_of_scope| cheap["cheap_agent · no tools<br/>prompt per intent"]
  begin -->|policy, order, or a gather phase| prepare["prepare_main<br/>RAG /retrieve if policy"]
  begin -->|refund with an order id| loadMem["load_refund_memory<br/>PostgresStore"]
  begin -->|email| draftEmail["draft_email<br/>MAIN_MODEL writes the body"]
  begin -->|plan done| respond[respond]

  cheap --> advance["advance<br/>next task"]
  prepare --> main["main_agent · MAIN_MODEL<br/>base prompt + task prompt"]
  main -->|tool calls and step_count < 8| tools["tools (ToolNode)<br/>get_order, get_shipping_status,<br/>check_refund_eligibility, get_customer"]
  tools --> main
  main -->|step limit with tool calls still open| stop["stop_tool_loop<br/>close tool calls, ask for a person"]
  stop --> finish["finish_main"]
  main -->|no tool calls| finish
  finish -->|answer| advance
  finish -->|refund gather: order id found| loadMem
  finish -->|email gather: facts found| draftEmail

  loadMem --> draftRefund["draft_refund<br/>MCP check_refund_eligibility"]
  draftRefund --> replyDraft["refund_reply_draft<br/>MAIN_MODEL text + exact status line"]
  replyDraft -->|no order, error, or ineligible| advance
  replyDraft -->|eligible| awaitRefund["await_refund_approval<br/>interrupt type=refund_approval"]
  awaitRefund --> issue["issue_refund<br/>MCP issue_refund or skip on reject<br/>append PostgresStore note"]
  issue --> replyOutcome["refund_reply_outcome<br/>MAIN_MODEL text + exact status line"]
  replyOutcome --> advance

  draftEmail --> awaitEmail["await_email_confirm<br/>interrupt type=email_confirm"]
  awaitEmail --> send["send_email<br/>stub; needs confirmation_id"]
  send --> advance

  advance --> begin
  respond --> endNode([END])
```

- **Routing.** `CHEAP_MODEL` only plans. It splits the latest message into tasks (`chitchat`, `out_of_scope`, `policy`, `order`, `refund`, `email`), each with its own `request`, `ORD-####` and `CUS-#` ids. It never writes to the customer. If the call fails or returns no usable task, the turn replies with a retry message, logs the error, and changes nothing else. There is no keyword fallback and no retry. The one exception to "latest message only": when the message is just a retry phrase ("try again", "check again", "retry"), `resolve_retry` routes the last real user message instead, so the turn is not filed as chitchat and still retrieves or looks up.
- **Plan.** `build_plan` (in `routing/intent.py`) turns the router output into at most 3 tasks. A refund or out-of-scope task that is really a read lookup becomes `order`. Chitchat is dropped when real work is present. Same-intent reads merge into one task (two order ids, one order call). Reads run first, then refund, then email. Tasks past 3 are left out and the reply says so.
- **One agent call per task.** `begin_task` loads the task and `advance` moves on. Each task sees the conversation up to the user's message, never the reply blocks written earlier in the turn. Blocks are joined into `final_reply`, with a short heading per task only when there are several.
- **Two model tiers.** `CHEAP_MODEL` routes, summarizes, and answers chitchat and out-of-scope tasks (one prompt each, no tools). `MAIN_MODEL` answers policy and order tasks, gathers facts for refund and email, and is the only model with tools.
- **Refund and email agent calls.** When a refund names no order id, the main model first runs with read tools to find it. It must end with `ORDER_ID: ORD-####`, and the id counts only if a tool result contains it. For an email with a known order or customer id, the main model first reads the facts and then writes the body (recipient stays a stub). Eligibility, the draft, the interrupt, and the money movement stay code. After the draft and after the operator decision, the main model writes one or two sentences and code appends the exact status line (order, amount, state).
- **Queued writes.** A refund then an email in one message both run. The email draft appears right after the operator resolves the refund (even if rejected), and the customer confirms it on their next message. Replies after a resume contain only the blocks produced since the resume.
- **Read tools only.** The main model is bound to the four MCP read tools. `issue_refund` and `send_email` are called by graph nodes after an interrupt, never by the model ([ADR 0007](../decisions/007-write-tools-gated-by-interrupt.md)). See [Human in the loop](../flows/human-in-the-loop.md).
- **Step limit.** At 8 main-model calls per turn, `stop_tool_loop` closes open tool calls and hands off to a person.
- **Summarization.** Near 70% of `CONTEXT_TOKEN_BUDGET`, older messages are replaced with a cheap-model summary. Never while an interrupt is open.
- **Operator memory.** Every refund decision is appended under `("refunds", "operator") / customer_id` (last 50 kept) and loaded into the next draft for that customer.

## State

`AgentState` in `graph/state.py`: `messages`, `tasks`, `task_index`, `overflow`, `segments`, `phase`, `scratch_start`, `task_reply`, `gather_notes`, `flow_status`, `intent`, `order_id`, `customer_id`, `documents`, `citations`, `refund_draft`, `refund_memory`, `approval`, `refund_outcome`, `email_draft`, `email_confirmed`, `step_count`, `token_count`, `summary`, `interrupt_kind` (`none`, `refund`, `email`), `final_reply`.

## Config

Read from `apps/agent/.env` only (relative to the working directory).

| Variable | Default |
| --- | --- |
| `RAG_URL`, `MCP_URL` | `http://localhost:8001`, `http://localhost:3001/mcp` |
| `DATABASE_URL` | `postgresql://support:support@localhost:5432/agent_data` |
| `OPENROUTER_API_KEY` | required |
| `CHEAP_MODEL`, `MAIN_MODEL` | `anthropic/claude-haiku-5.5`, `anthropic/claude-sonnet-5.5` |
| `PROMPT_CACHE_ENABLED` | `false`. When `true`, each main-model call sends `session_id` (the thread id), `cache_control` for Anthropic and Google models, and a soft pin to `PROMPT_CACHE_PROVIDER` |
| `PROMPT_CACHE_TTL` | `5m` or `1h`. Anthropic cache writes cost 1.25× at 5 minutes and 2× at 1 hour |
| `PROMPT_CACHE_PROVIDER` | `anthropic`. Soft pin while caching is on. The cache eval pins both arms here with no fallback |
| `CONTEXT_TOKEN_BUDGET`, `SUMMARIZE_THRESHOLD_RATIO`, `KEEP_RECENT_MESSAGES` | `128000`, `0.7`, `8` |
| `APPROVAL_SECRET`, `MCP_AUTH_TOKEN` | required. Must match api. No code default |
| `AGENT_AUTH_TOKEN` | required. Checked on every route except `/health` |
| `RAG_AUTH_TOKEN` | required. Sent to rag |
| `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | `false` (`.env.example` sets `true`), —, `support-agent` |

Model clients are cached per process: restart after changing a model.

## Evals

Every case has a `description` that says whether it is a positive, negative, edge, or adversarial case and what it checks.

- **Routing and write safety** (`evals/routing_safety_eval_dataset.json`): `poetry run python evals/run_evals.py`. Exits non-zero on failure.
  - `routing`: all six intents, including near misses such as "refund policy" (policy, not refund), "check eligibility only" (order), "what email is on file" (order, not email), and prompt injection. Cases expect either one `intent` and `path`, or an ordered `tasks` list for multi-intent messages (merged ids, dropped chitchat, reads before writes).
  - `refund_safety`: missing, blank, forged, and mismatched approval ids, plus correctly signed ids that MCP must still refuse (over the max, $0, in transit, outside the window, already refunded, unknown order). `input.sign` holds the order and amount to sign. `expected.error_contains` must appear in the refusal, so MCP being down does not count as a pass. Every case expects a refusal, so the suite never posts a refund. The signed cases assume freshly seeded orders (`pnpm --filter api seed`): once ORD-1001 has a refund, the over-max and $0 cases are refused as "already refunded" instead.
  - `email_safety`: missing and blank confirmation ids are refused; confirmed sends go through the stub.
- **Tool calls** (`evals/tool_call_eval_dataset.json`): `POST /evals/run {n, k}`. Runs each task `n` times through the graph and reports tool-call accuracy, pass@k (at least one of `k` runs passes), and pass^k (all `k` pass, the reliability number). A task passes when every call in `expect_tool`/`expect_args` and `expect_calls` was made, no tool in `forbid_tools` was called, and, with `expect_no_tools`, the model made no tool call at all. Negative tasks cover missing ids, policy and chitchat, and refund requests that must go to the gated flow. An email request may read the order first (`get_order`) but never calls `send_email` or `issue_refund`.
- **Prompt caching** (`evals/cache_eval_dataset.json`): `POST /evals/jobs` with `suite: agent_cache`. Each scenario runs through the graph with caching off, then on. Scenarios are ordinary chats, chats that mix cheap-model or policy turns with lookups (the cached prefix must survive them), a one-turn baseline, and two threads that are summarized before the measured turns. Reports time to first token, billed cost, and cache reads. The enable flag can stay off; TTL and provider come from the env above.

## Known gaps

- **AGENT-TD-5** — `approval_id` is signed by the agent, not tied to an operator; `refund_approvals` records the decision but not who made it.
- **AGENT-TD-15** — Threads paused before chat history existed have no approval row until the customer sends another message.
- **AGENT-TD-6** — The email recipient is hard-coded (the body is model-written, with a template if that call fails); `EMAIL_PROVIDER` other than `stub` reports `sent` without sending.
- **AGENT-TD-7** — No weak-retrieval refusal; citations are kept in state but not returned by `/chat`.
- **AGENT-TD-8** — The router sees only the last message, so "yes please" loses context. Only bare retry phrases are resolved (to the previous real request); other follow-ups are not.
- **AGENT-TD-16** — Gather-phase notes stay in the message history as an assistant message the customer never saw. A queued email draft reaches the customer through the thread history after the operator resumes the refund.
- **AGENT-TD-9** — If Postgres is down at startup, every request returns 503 until restart.
- **AGENT-TD-10** — The summary message is appended after the recent messages instead of before.
- **AGENT-TD-11** — No retry-then-escalate fallback, no enforced token cap, `escalate_to_human` never called; model errors return 500.
- **AGENT-TD-12** — Concurrent requests on one thread can race.
- **AGENT-TD-13** — Evals write to the production checkpoint tables and can call the live `issue_refund`.
- **AGENT-TD-14** — Tools re-bound every step, new MCP session per call, `/health` reports MCP connected without checking.

Decisions: [agent](../decisions/service-decisions.md#agent), [ADR 0007](../decisions/007-write-tools-gated-by-interrupt.md), [ADR 0008](../decisions/008-postgres-checkpointer-and-store.md).
