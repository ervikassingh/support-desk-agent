import { BadRequestException, Injectable } from '@nestjs/common';
import { AgentClientService } from '../clients/agent-client.service.js';
import { RagClientService } from '../clients/rag-client.service.js';

export const SUITES = ['rag', 'agent_tools', 'agent_safety', 'agent_cache'] as const;
export type Suite = (typeof SUITES)[number];

export type StartRunBody = {
  answer?: boolean;
  judge?: boolean;
  limit?: number | null;
  n?: number;
  k?: number;
};

@Injectable()
export class EvalsService {
  constructor(
    private readonly agent: AgentClientService,
    private readonly rag: RagClientService,
  ) {}

  parseSuite(value: string): Suite {
    if (!(SUITES as readonly string[]).includes(value)) {
      throw new BadRequestException(`Unknown suite ${value}. Use one of ${SUITES.join(', ')}`);
    }
    return value as Suite;
  }

  list(suite: Suite, limit?: string) {
    const query = new URLSearchParams();
    if (suite !== 'rag') query.set('suite', suite);
    if (limit) query.set('limit', limit);
    const qs = query.toString();
    return this.call(suite, `/evals/jobs${qs ? `?${qs}` : ''}`);
  }

  get(suite: Suite, id: string) {
    return this.call(suite, `/evals/jobs/${encodeURIComponent(id)}`);
  }

  start(suite: Suite, body: StartRunBody) {
    const payload =
      suite === 'rag'
        ? { answer: body.answer ?? true, judge: body.judge ?? true, limit: body.limit ?? null }
        : suite === 'agent_cache'
          ? { suite }
          : { suite, n: body.n ?? 5, k: body.k ?? 5 };
    return this.call(suite, '/evals/jobs', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(payload),
    });
  }

  private call(suite: Suite, path: string, init?: RequestInit): Promise<unknown> {
    return suite === 'rag' ? this.rag.request(path, init) : this.agent.request(path, init);
  }
}
