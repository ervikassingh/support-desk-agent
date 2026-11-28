# Order tools

The API serves these tools at `http://localhost:3001/mcp` ([ADR 0009](../decisions/009-mcp-in-the-api.md)). Any MCP client that sends `Authorization: Bearer $MCP_AUTH_TOKEN` can call them. Data is in the `support_data` Postgres database.

Code: `apps/api/src/customers/`, `apps/api/src/orders/`, `apps/api/src/refunds/` (eligibility, posting refunds, the HMAC), `apps/api/src/mcp/` (the `@Tool` methods), and `apps/api/src/auth/mcp-bearer.guard.ts` (the bearer guard, which reads `MCP_AUTH_TOKEN` from config).

## Tools

| Tool | Kind | Input | Returns |
| --- | --- | --- | --- |
| `get_order` | read | `{order_id}` | Items, totals, status, shipping, refund flags |
| `get_shipping_status` | read | `{order_id}` | Status, carrier status, tracking, timestamps |
| `check_refund_eligibility` | read | `{order_id}` | `{eligible, reason, max_amount, prior_refund_id?}` |
| `get_customer` | read | `{customer_id}` | Name, email, recent order ids |
| `issue_refund` | write | `{order_id, amount, approval_id, reason?}` | Refund record `REF-xxxx`, `status: posted` |
| `escalate_to_human` | write | `{thread_id, summary}` | Echo only; nothing is stored |

Every tool returns one text block of JSON. Errors are `{"error": "..."}` in that block.

## Sample data

Seeded by `pnpm --filter api seed` (`apps/api/prisma/scripts/seed.js`), which skips when `customers` is non-empty. Dates are relative to the day it runs, and the window is 30 days.

| Order | Customer | State | Refund eligible |
| --- | --- | --- | --- |
| `ORD-1001` | `CUS-1` | Delivered 14 days ago, $49.99 | Yes, up to $49.99 |
| `ORD-1002` | `CUS-2` | Shipped yesterday, in transit, $129.00 | No: in transit |
| `ORD-1003` | `CUS-1` | Delivered 120 days ago, $899.00 | No: outside return window |
| `ORD-1004` | `CUS-GUEST` | Delivered, $24.00, refund `REF-9` | No: already refunded |

A posted refund stays until `pnpm --filter api db:reset`.

## Tool call

```mermaid
sequenceDiagram
  participant C as MCP client (agent)
  participant S as api /mcp
  participant D as support_data database
  C->>S: initialize, bearer token
  S-->>C: capabilities, tools
  C->>S: tools/call {name, arguments}
  S->>S: zod-validate arguments
  S->>D: read or insert refund
  S-->>C: [{type: text, text: JSON}]
```

The agent opens a new session for every call. If the API is down, the agent's client returns `{"error": ...}` to the model instead of raising.

## `issue_refund` guards

```mermaid
flowchart TD
  call([issue_refund order_id, amount, approval_id]) --> aid{approval_id = HMAC of order and cents?}
  aid -->|no| e1[error: refused]
  aid -->|yes| same{existing refund with this approval_id?}
  same -->|yes| replay[return that refund]
  same -->|no| taken{any refund for this order?}
  taken -->|yes| e2[error: already refunded]
  taken -->|no| elig{eligible, and 0 < amount ≤ max?}
  elig -->|no| e3[error: eligibility or amount]
  elig -->|yes| post[Insert refund]
```

The server does not trust the client. How the agent produces the signature is in [Human in the loop](../flows/human-in-the-loop.md).

## Config

Read from `apps/api/.env`, then the root `.env`. Required, with no code default.

| Variable | Local value |
| --- | --- |
| `ORDERS_DATABASE_URL` | `postgresql://support:support@localhost:5432/support_data` |
| `APPROVAL_SECRET` | Must match the agent |
| `MCP_AUTH_TOKEN` | The agent sends this bearer token |

Requests must carry a `Host` header of `localhost` or `127.0.0.1`.

## Known gaps

- **MCP-TD-1** — Resolved by 0009: `APPROVAL_SECRET` has no source fallback. The dev value still lives in `.env.example`.
- **MCP-TD-2** — Resolved by 0009 for durability. The Orders page can insert more; `pnpm --filter api seed` still only fills an empty database.
- **MCP-TD-3** — Resolved by 0009: the window is `delivered_at + return_window_days`.
- **MCP-TD-4** — Errors are not flagged `isError` at the protocol level.
- **MCP-TD-5** — A repeated call with the same `approval_id` returns the existing refund. A second, different refund for that order is refused. Partial refunds are still impossible.
- **MCP-TD-6** — `escalate_to_human` stores nothing and is never called.
- **MCP-TD-7** — `src/refunds/rules.test.ts` covers the HMAC, eligibility, amount bounds, and the refund decision. The Prisma transaction is not covered.

Decisions: [ADR 0009](../decisions/009-mcp-in-the-api.md).
