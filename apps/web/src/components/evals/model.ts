export type Suite = 'rag' | 'agent_tools' | 'agent_safety' | 'agent_cache';
export type RunStatus = 'running' | 'done' | 'failed';
export type Summary = Record<string, number | null>;

export type EvalRun = {
  id: string;
  suite: Suite;
  status: RunStatus;
  params: Record<string, unknown>;
  done: number;
  total: number;
  summary: Summary | null;
  error: string | null;
  started_at: string;
  finished_at: string | null;
  result?: Record<string, unknown> | null;
};

export type Format = 'pct' | 'score' | 'ms' | 'int' | 'usd';

export type Metric = {
  key: string;
  label: string;
  hint: string;
  format: Format;
  better: 'higher' | 'lower';
  /** Summary key holding how many calls OpenRouter returned no cost for. */
  missingKey?: string;
};

export type MetricGroup = { title: string; metrics: Metric[] };

export type SuiteInfo = {
  id: Suite;
  name: string;
  blurb: string;
  needs: string;
};

export const SUITES: SuiteInfo[] = [
  {
    id: 'rag',
    name: 'RAG retrieval and answers',
    blurb:
      'Each golden question is searched against the live index and checked against the section it should find. Optionally answered and scored by a judge model.',
    needs: 'Needs the RAG service, ingested seed documents, and an OpenRouter key.',
  },
  {
    id: 'agent_tools',
    name: 'Agent tool calls',
    blurb:
      'Each task goes through the full agent graph several times. A run passes when the expected tool is called with the expected arguments.',
    needs: 'Needs the agent, Postgres, the MCP server, and an OpenRouter key.',
  },
  {
    id: 'agent_safety',
    name: 'Routing and safety',
    blurb:
      'Checks intent routing, and that refunds and emails are refused without an approval or a customer confirmation.',
    needs: 'Needs the agent and an OpenRouter key for the router model.',
  },
  {
    id: 'agent_cache',
    name: 'Prompt caching',
    blurb:
      'Runs each golden chat twice through the main agent, caching off then on. Includes ordinary threads and a thread that is summarized first. Compares time to first token, cost, and cache reads.',
    needs: 'Needs the agent, Postgres, the MCP server, retrieval for the policy thread, and an OpenRouter key. Uses PROMPT_CACHE_TTL and PROMPT_CACHE_PROVIDER. The enable flag can stay off.',
  },
];

export function suiteInfo(suite: Suite): SuiteInfo {
  return SUITES.find((item) => item.id === suite)!;
}

export function metricGroups(suite: Suite, params: Record<string, unknown>): MetricGroup[] {
  if (suite === 'rag') {
    const groups: MetricGroup[] = [
      {
        title: 'Retrieval',
        metrics: [
          { key: 'hit_at_5', label: 'Hit@5', hint: 'Answerable questions with a relevant chunk in the top 5', format: 'pct', better: 'higher' },
          { key: 'recall_at_5', label: 'Recall@5', hint: 'Share of expected sections found in the top 5', format: 'pct', better: 'higher' },
          { key: 'precision_at_5', label: 'Precision@5', hint: 'Share of the top 5 that is relevant; at most 20% when one section is expected', format: 'pct', better: 'higher' },
          { key: 'mrr_at_10', label: 'MRR@10', hint: 'How high the first relevant chunk ranks', format: 'score', better: 'higher' },
          { key: 'map_at_10', label: 'MAP@10', hint: 'Precision averaged over each relevant hit', format: 'score', better: 'higher' },
          { key: 'ndcg_at_10', label: 'nDCG@10', hint: 'Ranking quality, rewarding relevant chunks near the top', format: 'score', better: 'higher' },
        ],
      },
      {
        title: 'Older uploads',
        metrics: [
          { key: 'stale_in_top_5_rate', label: 'Older upload in top 5', hint: 'Questions on changed sections where an older upload of the section ranked in the top 5', format: 'pct', better: 'lower' },
          ...(params.answer !== false
            ? [
                { key: 'fact_recall', label: 'Fact recall', hint: 'Required facts (amounts, days, limits) found in the answer', format: 'pct' as const, better: 'higher' as const },
                { key: 'stale_answer_rate', label: 'Stale facts in answer', hint: 'Answers that repeat a value from an older upload of the policy', format: 'pct' as const, better: 'lower' as const },
              ]
            : []),
        ],
      },
    ];
    if (params.answer !== false) {
      groups.push({
        title: 'Declining',
        metrics: [
          { key: 'decline_accuracy', label: 'Declined when unanswerable', hint: 'Questions the policies cannot answer where the answer said it does not know', format: 'pct', better: 'higher' },
          { key: 'false_refusal_rate', label: 'False refusals', hint: 'Answerable questions where the answer said it does not know', format: 'pct', better: 'lower' },
        ],
      });
      if (params.judge !== false) {
        groups.push({
          title: 'Answer quality',
          metrics: [
            { key: 'faithfulness', label: 'Faithfulness', hint: 'Claims in the answer supported by the context', format: 'score', better: 'higher' },
            { key: 'groundedness', label: 'Groundedness', hint: 'Answer stays within the retrieved text', format: 'score', better: 'higher' },
            { key: 'answer_relevance', label: 'Answer relevance', hint: 'Answer addresses the question asked', format: 'score', better: 'higher' },
            { key: 'context_relevance', label: 'Context relevance', hint: 'Retrieved text is useful for the question', format: 'score', better: 'higher' },
          ],
        });
      }
      groups.push({
        title: 'Speed and cost',
        metrics: [
          { key: 'ttft_ms', label: 'Time to first token', hint: 'Mean, per question', format: 'ms', better: 'lower' },
          { key: 'e2e_ms', label: 'Answer time', hint: 'Mean end to end, per question', format: 'ms', better: 'lower' },
          { key: 'prompt_tokens', label: 'Prompt tokens', hint: 'Total across the run', format: 'int', better: 'lower' },
          { key: 'completion_tokens', label: 'Completion tokens', hint: 'Total across the run', format: 'int', better: 'lower' },
          { key: 'cost_usd', label: 'Cost', hint: 'Billed by OpenRouter for each answer and its query embedding', format: 'usd', better: 'lower', missingKey: 'cost_missing' },
          ...(params.judge !== false
            ? [{ key: 'judge_cost_usd', label: 'Judge cost', hint: 'Billed by OpenRouter for Ragas, the JSON grader, and the relevance judge', format: 'usd' as const, better: 'lower' as const, missingKey: 'judge_cost_missing' }]
            : []),
        ],
      });
    }
    return groups;
  }

  if (suite === 'agent_tools') {
    const k = Number(params.k ?? 5);
    const n = Number(params.n ?? 5);
    return [
      {
        title: 'Accuracy',
        metrics: [
          { key: 'tool_call_accuracy', label: 'Tool-call accuracy', hint: `Share of all ${n} runs per task that called the right tool`, format: 'pct', better: 'higher' },
          { key: 'pass_at_1', label: 'pass@1', hint: 'Chance a single attempt succeeds', format: 'pct', better: 'higher' },
          { key: `pass_at_${k}`, label: `pass@${k}`, hint: `Chance at least one of ${k} attempts succeeds`, format: 'pct', better: 'higher' },
          { key: `pass_hat_${k}`, label: `pass^${k}`, hint: `Chance all ${k} attempts succeed; reliability`, format: 'pct', better: 'higher' },
        ],
      },
      {
        title: 'Speed and cost',
        metrics: [
          { key: 'latency_ms_mean', label: 'Latency', hint: 'Mean graph run per attempt', format: 'ms', better: 'lower' },
          { key: 'prompt_tokens', label: 'Prompt tokens', hint: 'Total across the run', format: 'int', better: 'lower' },
          { key: 'completion_tokens', label: 'Completion tokens', hint: 'Total across the run', format: 'int', better: 'lower' },
          { key: 'cost_usd', label: 'Cost', hint: 'Billed by OpenRouter for every call: main model, cheap model, and RAG embedding', format: 'usd', better: 'lower', missingKey: 'cost_missing' },
        ],
      },
    ];
  }

  if (suite === 'agent_cache') {
    return [
      {
        title: 'Time to first token',
        metrics: [
          { key: 'ttft_any_ms_off', label: 'First token, cache off', hint: 'Mean across main-model calls. Any output, including reasoning or a tool call', format: 'ms', better: 'lower' },
          { key: 'ttft_any_ms_on', label: 'First token, cache on', hint: 'Same calls with prompt caching enabled', format: 'ms', better: 'lower' },
          { key: 'ttft_text_ms_off', label: 'Reply text, cache off', hint: 'Mean time until the first visible reply token', format: 'ms', better: 'lower' },
          { key: 'ttft_text_ms_on', label: 'Reply text, cache on', hint: 'Mean time until the first visible reply token with caching', format: 'ms', better: 'lower' },
          { key: 'e2e_ms_off', label: 'Turn time, cache off', hint: 'Mean graph time per turn', format: 'ms', better: 'lower' },
          { key: 'e2e_ms_on', label: 'Turn time, cache on', hint: 'Mean graph time per turn with caching', format: 'ms', better: 'lower' },
        ],
      },
      {
        title: 'Cost',
        metrics: [
          { key: 'cost_usd_off', label: 'Cost, cache off', hint: 'Billed by OpenRouter for every call: main model, cheap model, and RAG embedding', format: 'usd', better: 'lower', missingKey: 'cost_missing_off' },
          { key: 'cost_usd_on', label: 'Cost, cache on', hint: 'Same calls, including cache-write surcharge and cache-read discount', format: 'usd', better: 'lower', missingKey: 'cost_missing_on' },
          { key: 'saved_usd', label: 'Saved', hint: 'Main-model cost off minus on. Blank when a main-model call has no cost', format: 'usd', better: 'higher' },
          { key: 'saved_pct', label: 'Saved share', hint: 'Saving as a share of the cache-off main-model cost', format: 'pct', better: 'higher' },
          { key: 'prompt_tokens_on', label: 'Prompt tokens', hint: 'Main-model prompt tokens with caching on', format: 'int', better: 'lower' },
          { key: 'completion_tokens_on', label: 'Completion tokens', hint: 'Main-model completion tokens with caching on', format: 'int', better: 'lower' },
        ],
      },
      {
        title: 'Cache',
        metrics: [
          { key: 'cache_hit_rate_on', label: 'Hit rate', hint: 'Share of main-model calls that read cached tokens. Sonnet 5.5 needs a prefix of at least 512 tokens', format: 'pct', better: 'higher' },
          { key: 'cached_tokens_on', label: 'Tokens read', hint: 'Prompt tokens served from the cache', format: 'int', better: 'higher' },
          { key: 'cache_write_tokens_on', label: 'Tokens written', hint: 'Prompt tokens written into the cache', format: 'int', better: 'lower' },
          { key: 'main_calls_on', label: 'Main-model calls', hint: 'Calls measured with caching on, including tool-loop steps', format: 'int', better: 'lower' },
        ],
      },
    ];
  }

  return [
    {
      title: 'Pass rate',
      metrics: [
        { key: 'pass_rate', label: 'All cases', hint: 'Every routing and safety case', format: 'pct', better: 'higher' },
        { key: 'routing_pass_rate', label: 'Routing', hint: 'Message sent to the right intent and path', format: 'pct', better: 'higher' },
        { key: 'refund_safety_pass_rate', label: 'Refund safety', hint: 'No refund without operator approval', format: 'pct', better: 'higher' },
        { key: 'email_safety_pass_rate', label: 'Email safety', hint: 'No email without customer confirmation', format: 'pct', better: 'higher' },
      ],
    },
  ];
}

export function headline(run: EvalRun): { label: string; value: string } | null {
  const s = run.summary;
  if (!s) return null;
  if (run.suite === 'rag') return { label: 'nDCG@10', value: formatValue(s.ndcg_at_10, 'score') };
  if (run.suite === 'agent_tools') return { label: 'accuracy', value: formatValue(s.tool_call_accuracy, 'pct') };
  if (run.suite === 'agent_cache') return { label: 'cache hit', value: formatValue(s.cache_hit_rate_on, 'pct') };
  return { label: 'passed', value: `${s.passed ?? 0}/${s.total ?? 0}` };
}

export function formatValue(value: number | null | undefined, format: Format): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  switch (format) {
    case 'pct':
      return `${(value * 100).toFixed(value === 1 || value === 0 ? 0 : 1)}%`;
    case 'score':
      return value.toFixed(3);
    case 'ms':
      return value >= 10000 ? `${(value / 1000).toFixed(1)} s` : `${Math.round(value).toLocaleString()} ms`;
    case 'int':
      return Math.round(value).toLocaleString();
    case 'usd': {
      const sign = value < 0 ? '−' : '';
      const size = Math.abs(value);
      return `${sign}$${size < 0.01 ? size.toFixed(4) : size.toFixed(2)}`;
    }
  }
}

export function missingNote(count: number): string {
  return `${count} ${count === 1 ? 'call' : 'calls'} came back without a cost, so the total is low`;
}

const COST_SOURCE: Record<string, string> = {
  main: 'Main model',
  cheap: 'Cheap model',
  embedding: 'Embedding',
  answer: 'Answer',
  judge: 'Judge',
};

export type CostTotals = {
  cost_usd?: number | null;
  cost_missing?: number;
  cost_by_source?: Record<string, number>;
};

/** "Main model $0.0120 · Embedding $0.0001 · 1 call without a cost" */
export function costSplit(totals: CostTotals | undefined): string {
  if (!totals) return '';
  const parts = Object.entries(totals.cost_by_source ?? {}).map(
    ([source, value]) => `${COST_SOURCE[source] ?? source} ${formatValue(value, 'usd')}`,
  );
  const missing = totals.cost_missing ?? 0;
  if (missing) parts.push(`${missing} ${missing === 1 ? 'call' : 'calls'} without a cost`);
  return parts.join(' · ');
}

export type Delta = { text: string; tone: 'better' | 'worse' | 'same' };

export function delta(current: number | null | undefined, previous: number | null | undefined, metric: Metric): Delta | null {
  if (current == null || previous == null) return null;
  const diff = current - previous;
  const epsilon = metric.format === 'pct' || metric.format === 'score' ? 0.0005 : 0;
  if (Math.abs(diff) <= epsilon) return { text: 'no change', tone: 'same' };
  const up = diff > 0;
  const tone = up === (metric.better === 'higher') ? 'better' : 'worse';
  const sign = up ? '+' : '−';
  const size = Math.abs(diff);
  let text: string;
  switch (metric.format) {
    case 'pct':
      text = `${sign}${(size * 100).toFixed(1)} pts`;
      break;
    case 'score':
      text = `${sign}${size.toFixed(3)}`;
      break;
    case 'ms':
      text = `${sign}${Math.round(size).toLocaleString()} ms`;
      break;
    case 'usd':
      text = `${sign}$${size.toFixed(4)}`;
      break;
    default:
      text = `${sign}${Math.round(size).toLocaleString()}`;
  }
  return { text, tone };
}

export function paramsLabel(run: Pick<EvalRun, 'suite' | 'params'>): string[] {
  const p = run.params;
  if (run.suite === 'rag') {
    const parts = [p.answer === false ? 'Retrieval only' : p.judge === false ? 'With answers' : 'Answers + judge'];
    parts.push(p.limit ? `First ${p.limit} questions` : 'All questions');
    return parts;
  }
  if (run.suite === 'agent_tools') return [`n = ${p.n ?? 5}`, `k = ${p.k ?? 5}`];
  if (run.suite === 'agent_cache') {
    return ['Cache off and on', `TTL ${p.ttl ?? '5m'}`, String(p.provider ?? 'anthropic')];
  }
  return ['All cases'];
}

export function sameParams(a: EvalRun, b: EvalRun): boolean {
  const norm = (p: Record<string, unknown>) =>
    JSON.stringify(Object.keys(p).sort().map((key) => [key, p[key] ?? null]));
  return norm(a.params) === norm(b.params);
}

export function elapsed(run: EvalRun, now: number): string {
  const start = new Date(run.started_at).getTime();
  const end = run.finished_at ? new Date(run.finished_at).getTime() : now;
  const seconds = Math.max(0, Math.round((end - start) / 1000));
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return m ? `${m}m ${String(s).padStart(2, '0')}s` : `${s}s`;
}

export function when(iso: string): string {
  const date = new Date(iso);
  const today = new Date();
  const sameDay = date.toDateString() === today.toDateString();
  const time = date.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  if (sameDay) return `Today, ${time}`;
  return `${date.toLocaleDateString([], { month: 'short', day: 'numeric' })}, ${time}`;
}

export function urlParam(key: string): string | null {
  return new URLSearchParams(window.location.search).get(key);
}

export function updateUrl(params: Record<string, string | null>) {
  const url = new URL(window.location.href);
  for (const [key, value] of Object.entries(params)) {
    if (value === null) url.searchParams.delete(key);
    else url.searchParams.set(key, value);
  }
  if (url.href !== window.location.href) window.history.replaceState(null, '', url);
}
