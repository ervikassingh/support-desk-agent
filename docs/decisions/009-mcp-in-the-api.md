# 0009. Order tools live in the API, backed by their own database

- Status: Accepted
- Services: api, agent
- Supersedes: [0002](002-nest-as-thin-bff.md), [0003](003-mcp-as-shared-http-service.md)

## Context

The order tools were a second TypeScript process (`apps/mcp-server`) with in-memory data. The API was kept free of domain logic so other agents could share the tools without going through the UI backend. One process is easier to run, and the sample orders need to survive a restart.

## Decision

- `apps/api` serves MCP at `POST /mcp` with `@nestjs/mcp`, on the same port as the BFF. The agent is still the only MCP client in this repo.
- Orders, customers, and refunds are Prisma models in a separate Postgres database, `support_data`, on the ParadeDB instance. `agent_data` stays with the agent and rag. Prisma never sees their tables.
- Domain code is one module per table, with no MCP imports: `CustomersModule`, `OrdersModule` (order and shipping views), and `RefundsModule` (eligibility, the HMAC, and posting refunds). `RefundsModule` imports `OrdersModule` to load an order with its refund. `PrismaModule` is global and owns the one client. `McpModule` is the `@Tool` wrappers. The bearer guard is `auth/mcp-bearer.guard.ts` and reads `MCP_AUTH_TOKEN` from config.
- The domain modules also serve read-only REST for the web app: `GET /customers/:id`, `GET /orders/:id`, `GET /orders/:id/shipping`, `GET /orders/:id/refund-eligibility`. A missing record is a 404. Refunds are posted only through `issue_refund`.
- `MCP_AUTH_TOKEN` and `APPROVAL_SECRET` are required. There is no code default. `ConfigModule` validates every required variable at boot. The agent sends the token on every MCP request. `issue_refund` still checks the HMAC, then eligibility, then `0 < amount ≤ max_amount`.
- Eligibility is `delivered_at + return_window_days`. One refund per order, unique on `order_id`. The same `approval_id` returns the existing refund.
- The four demo orders come from `apps/api/prisma/scripts/seed.js`, with dates relative to the day it runs. It runs through `pnpm --filter api seed` and skips when `customers` is non-empty. The API does not seed at boot. `pnpm --filter api db:reset` restores the demo data.

## Alternatives considered

- **Keep the standalone MCP process.** Sharing is real, but this repo has one client and two processes to boot.
- **Prisma against `agent_data`.** One connection string, but a migrate diff can drop the agent and rag tables.
- **The package's OAuth verifier for the bearer token.** It refuses tokens that have no expiry. A shared secret is a Nest guard instead.
- **One `OrdersModule` for all three tables.** Fewer files, but customer reads, order views, and refund policy change for different reasons.
- **REST writes for refunds.** The web app has no need to post refunds, and the browser API has no auth yet.

## Consequences

- Restarting the API interrupts in-flight tool calls. Posted refunds stay posted.
- `ORD-1001` stops being refundable after one successful refund, or 30 days after the database was seeded. Reset to get the walkthrough back.
- The agent still copies tool names and schemas in `adapters.py`.
- The REST reads have no auth, like the rest of the browser API. Anyone who can reach the API can read customer names and emails ([X-TD-1](../../README.md#known-gaps)).
- Fresh Docker volumes create the `support_data` database from `docker/init-support-data.sql`. An existing volume needs `CREATE DATABASE support_data` once, or `ALTER DATABASE orders RENAME TO support_data` if it still has the old name.
