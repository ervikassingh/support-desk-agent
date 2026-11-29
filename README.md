# Support desk agent

A customer support agent for a fictional store. It answers policy questions from ingested help-center documents, looks up orders through MCP tools, and drafts refunds and emails. Anything that spends money or contacts a customer pauses for a human to approve. Paused runs are checkpointed in Postgres, so a pause can last days and survive a restart.

## Architecture

```mermaid
flowchart LR
  browser[Browser] --> web[web :3000<br/>Next.js]
  browser --> api[api :3001<br/>NestJS BFF]
  api --> agent[agent :8000<br/>LangGraph]
  api --> rag[rag :8001<br/>ingest + search]
  api -->|ingest jobs| redis[(Redis)]
  redis --> rag
  agent -->|/retrieve| rag
  agent -->|MCP /mcp| api
  agent --> pg[(ParadeDB)]
  rag --> pg
  agent --> llm{{OpenRouter}}
  rag --> llm
```

| Service | Stack | Owns |
| --- | --- | --- |
| [web](docs/services/web.md) | Next.js 15 | Chat (with saved chats), Orders (test orders), Documents, Approvals (queue and decision history), and Evals pages |
| [api](docs/services/api.md) | NestJS 12 | The only browser-facing API; forwards to agent and rag; hosts the [order tools](docs/services/mcp-server.md) at `/mcp` |
| [agent](docs/services/agent.md) | Python, FastAPI, LangGraph | Conversation graph, routing, human-in-the-loop pauses, checkpoints |
| [rag](docs/services/rag.md) | Python, FastAPI | Documents, parsing, chunking, embeddings, hybrid search, RAG evals |

Postgres (ParadeDB, with pgvector and BM25) holds agent checkpoints and rag chunks in `agent_data`, and orders in a separate `support_data` database on the same instance. Redis carries the ingest queue. Every model call goes through OpenRouter. LangSmith tracing is optional.

## Docs

| Folder | Contents |
| --- | --- |
| [`docs/services/`](docs/services) | One page per service: what it does, endpoints, main diagrams (including the [LangGraph](docs/services/agent.md#langgraph)), config, known gaps |
| [`docs/flows/`](docs/flows) | [Chat](docs/flows/chat.md), [human in the loop](docs/flows/human-in-the-loop.md) (refund approval and email confirmation), [document ingest](docs/flows/document-ingest.md) |
| [`docs/decisions/`](docs/decisions) | Numbered ADRs for cross-service choices, plus [service decisions](docs/decisions/service-decisions.md) |

`data/seed/` and `data/uploads/` are runtime data used by rag, not documentation.

## Setup

Requires Node 20+, pnpm, Python 3.11, Poetry, Docker, and an [OpenRouter](https://openrouter.ai) API key.

```bash
pnpm setup                                   # TS + Python deps, copies every .env.example
docker compose up -d postgres redis          # creates agent_data and support_data on a fresh volume
pnpm --filter api exec prisma migrate deploy # order tables in support_data
pnpm --filter api seed                       # four demo orders
```

Set `OPENROUTER_API_KEY` in **both** `apps/agent/.env` and `apps/rag/.env`. The agent reads only its own `.env`; rag reads the root `.env` then its own.

Load the sample policy documents, then start everything:

```bash
(cd apps/rag && poetry run rag-seed --ingest)
pnpm dev:all
```

## Try it

Open <http://localhost:3000> and send, in one chat:

1. `How long do I have to request a refund?` — answered from the policy documents.
2. `Where is order ORD-1002?` — answered with an MCP order tool.
3. `I'd like a refund for ORD-1001` — drafts a $49.99 refund and pauses.
4. Click **Review on Approvals**, choose **Approve**, and submit. The refund is posted.

Sample orders live in the `support_data` database. `pnpm --filter api seed` inserts them into an empty database and does nothing if customers already exist. `pnpm --filter api db:reset` wipes the database, reapplies migrations, and reseeds, which restores them after a refund.

## Common tasks

**Run one service.** `pnpm dev:web`, `dev:api`, `dev:agent`, or `dev:rag`. `pnpm dev` runs web and api. Run Python commands from `apps/agent` or `apps/rag`.

**Health checks.** `curl localhost:<port>/health` on 3001, 8000, 8001.

**Add a policy document.** Upload a PDF, DOCX, HTML, Markdown, or text file (or a URL) on <http://localhost:3000/documents>. Each upload is stored with its upload time, and earlier uploads stay searchable. When documents disagree, answers follow the most recent upload. To start over with just the seed corpus, run `poetry run rag-seed --ingest --reset` in `apps/rag`.

**Approve from the API.** `curl -XPOST localhost:3001/approvals/<threadId> -H 'content-type: application/json' -d '{"decision":"edit","amount":30}'`. `decision` is `approve`, `edit`, or `reject`.

**Change models.** Set `CHEAP_MODEL` / `MAIN_MODEL` in `apps/agent/.env`, or `MAIN_MODEL` / `JUDGE_MODEL` / `EMBEDDING_MODEL` + `EMBEDDING_DIM` in `apps/rag/.env`, then restart. After an embedding change, run `poetry run rag-reindex` in `apps/rag`.

**Approval secret.** The agent signs refund approvals and the API verifies them. Set the same `APPROVAL_SECRET` in `apps/agent/.env` and `apps/api/.env`. The agent also sends `MCP_AUTH_TOKEN` to `/mcp`. Both are required; there is no code default.

**Evals.**

```bash
cd apps/rag && poetry run rag-seed --ingest
curl -XPOST localhost:8001/evals/run -H 'content-type: application/json' -d '{"answer":true,"judge":true}'
cd apps/agent && poetry run python evals/run_evals.py
curl -XPOST localhost:8000/evals/run -H 'content-type: application/json' -d '{"n":5,"k":5}'
```

**Tests.** `poetry run pytest` in `apps/agent` and `apps/rag`; `pnpm --filter api test` for the refund rules; `pnpm lint` for TypeScript.

## Known gaps

Cross-service shortcuts. Service-specific ones are listed at the end of each service page.

- **X-TD-1 (high)** — The browser API has no authentication. Anyone who can reach it can approve refunds, read other threads, or read customer and order records. `/mcp` requires `MCP_AUTH_TOKEN`. Calls to the agent require `AGENT_AUTH_TOKEN`. Calls to rag require `RAG_AUTH_TOKEN`. Those services still bind `0.0.0.0`. Local use only.
- **X-TD-3** — No CI; thin test coverage, especially for the graph and the TypeScript apps.
- **X-TD-4** — No shared request/response types between TypeScript and Python services.
- **X-TD-6** — `paradedb/paradedb:latest` is unpinned.
- **X-TD-7** — Each service loads env files differently.
- **X-TD-8** — No request id propagated across services.
- **X-TD-9** — Only Postgres and Redis run in Docker; the apps run on the host.
- **X-TD-10** — No consistent timeout and retry policy between services.

When you change the code, update the matching service or flow page. Record cross-service choices as a new numbered ADR in `docs/decisions/` and service-local ones in `service-decisions.md`. Item IDs are stable; do not renumber.
