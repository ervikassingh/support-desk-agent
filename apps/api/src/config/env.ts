import * as z from 'zod';

const required = z.string().trim().min(1);

const envSchema = z.looseObject({
  ORDERS_DATABASE_URL: required,
  APPROVAL_SECRET: required,
  MCP_AUTH_TOKEN: required,
  AGENT_AUTH_TOKEN: required,
  RAG_AUTH_TOKEN: required,
});

export function validateEnv(config: Record<string, unknown>) {
  const result = envSchema.safeParse(config);
  if (!result.success) {
    const missing = result.error.issues.map((issue) => issue.path.join('.')).join(', ');
    throw new Error(`Missing or empty required env: ${missing}`);
  }
  return result.data;
}
