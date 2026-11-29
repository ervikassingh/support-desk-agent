# api

NestJS service on `:3001`. It is the only service the browser calls, and it also serves the order tools at `/mcp` ([ADR 0009](../decisions/009-mcp-in-the-api.md)). It validates input, forwards chat and approvals to the agent, and runs the upload half of document ingest.

Code: `apps/api/src/`. `threads/`, `chat/`, `approvals/`, `documents/`, and `evals/` are the BFF. `clients/` holds `AgentClientService` and `RagClientService`; the modules that call the agent or rag import `ClientsModule`. `customers/`, `orders/`, and `refunds/` are the domain, one module per table, sharing the global client in `prisma/`. `config/env.ts` validates required env at boot. `mcp/` is the tool surface.

## Endpoints

| Method | Path | Forwards to | Notes |
| --- | --- | --- | --- |
| GET | `/health` | — | Does not check downstreams. Reports `mcp: /mcp` |
| ALL | `/mcp` | support_data database | MCP Streamable HTTP. Requires `Authorization: Bearer $MCP_AUTH_TOKEN`. See [order tools](mcp-server.md) |
| POST | `/chat` | agent `POST /chat` | 400 if `message` is blank |
| POST | `/approvals/:threadId` | agent `POST /threads/:id/resume` | `amount` required for `edit` |
| GET | `/approvals?state=pending\|decided` | agent `GET /approvals` | Approval queue and decision history |
| GET | `/threads`, `/threads/:threadId` | agent `GET /threads`, `/threads/{id}` | Saved chats; detail includes messages and approvals |
| POST | `/documents` | rag reserve, disk, Redis | Multipart `file` (≤ 20 MB) or JSON `{url}`, exactly one |
| GET | `/documents`, `/documents/:id` | rag | Mapped to camelCase |
| GET | `/evals/:suite/runs`, `/evals/:suite/runs/:id` | rag or agent `GET /evals/jobs` | `suite` is `rag`, `agent_tools`, `agent_safety`, or `agent_cache`. `rag` goes to rag, the others to the agent |
| POST | `/evals/:suite/runs` | rag or agent `POST /evals/jobs` | Starts a run. Returns 202 |
| GET | `/customers`, `/customers/:customerId` | support_data database | List is id, name, and email. Detail matches `get_customer`. 404 if missing. No auth |
| GET | `/orders` | support_data database | Every order, with customer name and refund flag. No auth |
| POST | `/orders` | support_data database | Test order. `refunded: true` also posts a refund for the total. 400 on bad input, 409 if the id exists, 404 if the customer does not |
| DELETE | `/orders/:orderId` | support_data database | Deletes the order and its refund. 404 if missing. No auth |
| GET | `/orders/:orderId`, `/orders/:orderId/shipping` | support_data database | Same bodies as `get_order`, `get_shipping_status`. 404 if missing. No auth |
| GET | `/orders/:orderId/refund-eligibility` | support_data database | Same body as `check_refund_eligibility`. 404 if missing. No auth |

## Forwarding and errors

```mermaid
flowchart LR
  req([POST /chat or /approvals/:id]) --> v{valid body?}
  v -->|no| e400[400]
  v -->|yes| fwd[forward to agent]
  fwd --> ok{agent 2xx?}
  ok -->|yes| pass[Return agent JSON unchanged]
  ok -->|4xx| e4xx[same status and detail]
  ok -->|5xx or unreachable| e503[503]
```

That chart is for `POST /chat` and `POST /approvals/:threadId`. The read routes (`/threads`, `GET /approvals`, `/documents`, `/evals`) pass any downstream error status through, and return 503 only when the service is unreachable.

Agent responses pass through unchanged, so new agent fields reach the browser without api changes. All calls to the agent and rag go through `AgentClientService` and `RagClientService`, which add the bearer token from config. For uploads, api asks rag to reserve a row and path, writes the bytes there itself, then enqueues the ingest job ([Document ingest](../flows/document-ingest.md)).

## Seed

`pnpm --filter api seed` runs `prisma/scripts/seed.js`, which inserts the four demo orders into `support_data`. It does nothing if customers already exist. On a fresh database, run `pnpm --filter api exec prisma migrate deploy` first. The API does not seed at boot. `pnpm --filter api db:reset` drops the support_data database, replays migrations, and reseeds.

Policy documents are seeded by rag, not the api: `poetry run rag-seed --ingest` in `apps/rag`.

## Config

Reads `apps/api/.env`, then the root `.env`. Boot fails if a required variable is missing or blank.

| Variable | Default |
| --- | --- |
| `PORT` | `3001` |
| `WEB_ORIGIN` | `http://localhost:3000` (CORS) |
| `AGENT_URL`, `RAG_URL` | `http://localhost:8000`, `http://localhost:8001` |
| `REDIS_URL` | `redis://localhost:6379` (host and port only) |
| `ORDERS_DATABASE_URL` | required. `postgresql://support:support@localhost:5432/support_data` |
| `APPROVAL_SECRET`, `MCP_AUTH_TOKEN` | required. Must match the agent. No code default |
| `AGENT_AUTH_TOKEN` | required. Sent to the agent. No code default |
| `RAG_AUTH_TOKEN` | required. Sent to rag. No code default |

## Known gaps

- **API-TD-1** — Uploads need a filesystem shared with rag.
- **API-TD-3** — No DTO validation pipe; `amount` is not range-checked.
- **API-TD-4** — A failed file write leaves the document stuck in `queued`.
- **API-TD-5** — No timeouts on calls to agent and rag.
- **API-TD-6** — Resolved: `AgentClientService` and `RagClientService` are each provided once, by `ClientsModule`.
- **API-TD-7** — Mostly resolved: required values and the agent and rag clients read `ConfigService`. `PORT` and `WEB_ORIGIN` (`main.ts`), `AGENT_URL` in `/health`, and `REDIS_URL` in documents still read `process.env`.
- **API-TD-8** — Redis URL credentials and TLS are ignored.
- **API-TD-9** — Health check does not check dependencies.

Decisions: [ADR 0009](../decisions/009-mcp-in-the-api.md).
