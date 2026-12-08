'use client';

import { KeyboardEvent, MouseEvent, ReactNode, useEffect, useRef, useState } from 'react';
import { CostTotals, EvalRun, costSplit, formatValue, updateUrl, urlParam } from './model';

type RagRow = {
  id: string;
  question: string;
  relevance_source: 'labels' | 'judge';
  kind?: string | null;
  answerable?: boolean;
  declined?: boolean;
  stale_in_top_5?: boolean;
  fact_recall?: number | null;
  missing_facts?: (string | string[])[];
  stale_facts_in_answer?: string[];
  expected?: { title: string; header_path: string; contains?: string }[];
  reference_answer?: string | null;
  ranking: Record<string, number>;
  retrieved: { title: string | null; header_path: string | null; uploaded_at?: string | null; score: number | null; relevant?: boolean }[];
  answer?: string | null;
  refused?: boolean;
  e2e_ms?: number;
  quality?: Record<string, number>;
  judge_backend?: string;
  ragas_error?: string;
  cost?: CostTotals;
  judge_cost?: CostTotals;
};

type ToolRun = CostTotals & {
  ok: boolean;
  tool_calls: { name: string; args: Record<string, unknown> }[];
  latency_ms: number;
};
type ToolRow = CostTotals & {
  id: string;
  correct: number;
  n: number;
  tool_call_accuracy: number;
  pass_at_1: number;
  latency_ms_mean: number;
  runs: ToolRun[];
  [key: string]: unknown;
};

type CacheTurn = {
  message: string;
  e2e_ms?: number;
  error?: string;
  calls: unknown[];
  ttft_any_ms?: number | null;
  ttft_text_ms?: number | null;
  model_ms?: number;
  prompt_tokens?: number;
  cached_tokens?: number;
  cache_write_tokens?: number;
} & CostTotals;
type CacheArm = CostTotals & {
  ttft_any_ms: number | null;
  ttft_text_ms: number | null;
  e2e_ms: number | null;
  main_cost_usd?: number | null;
  cached_tokens: number;
  cache_write_tokens: number;
  cache_hit_rate: number;
  calls: number;
  providers: string[];
  error: string | null;
  turns: CacheTurn[];
};
type CacheRow = {
  id: string;
  kind: 'chat' | 'summarized';
  failing: boolean;
  saved_usd?: number | null;
  saved_pct?: number | null;
  off: CacheArm;
  on: CacheArm;
};

type SafetyRow = {
  id: string;
  tag: string;
  ok: boolean;
  input: Record<string, unknown>;
  expected: Record<string, unknown>;
  got: Record<string, unknown>;
};

type Filter = 'all' | 'failing';

type Column = { label: string; head?: ReactNode; className?: string };
type Item = {
  id: string;
  failing: boolean;
  title: ReactNode;
  subtitle?: ReactNode;
  cells: ReactNode[];
  detail: () => ReactNode;
};

function build(run: EvalRun): { name: string; columns: Column[]; items: Item[] } {
  const result = run.result ?? {};

  if (run.suite === 'rag') {
    const data = (result.results as RagRow[] | undefined) ?? [];
    const answered = data.some((row) => row.answer !== undefined);
    const judged = data.some((row) => row.quality);
    const columns: Column[] = [
      { label: 'Hit@5' },
      { label: 'Recall@5', className: 'num' },
      { label: 'nDCG@10' },
      ...(judged ? [{ label: 'Faithfulness' }] : []),
      ...(answered ? [{ label: 'Answer time', className: 'num right' }] : []),
    ];
    const items = data.map((row) => {
      // Unanswerable questions have no relevant section; they pass by declining.
      const unanswerable = row.answerable === false;
      const blank = (key: string) => <span key={key} className="muted">—</span>;
      return {
        id: row.id,
        failing: unanswerable ? row.declined === false : !row.ranking.hit_at_5,
        title: row.question,
        subtitle: `${row.id}${unanswerable ? ' · should decline' : ''}${row.stale_in_top_5 ? ' · older upload in top 5' : ''}${row.relevance_source === 'judge' ? ' · judged relevance' : ''}`,
        cells: [
          unanswerable
            ? row.declined === undefined
              ? blank('hit')
              : <Check key="hit" ok={row.declined} label={row.declined ? 'Declined' : 'Answered'} />
            : <Check key="hit" ok={row.ranking.hit_at_5 > 0} label={row.ranking.hit_at_5 > 0 ? 'Hit' : 'Miss'} />,
          unanswerable ? blank('recall') : formatValue(row.ranking.recall_at_5, 'pct'),
          unanswerable ? blank('ndcg') : <Bar key="ndcg" value={row.ranking.ndcg_at_10} />,
          ...(judged ? [row.quality ? <Bar key="faith" value={row.quality.faithfulness} /> : blank('faith')] : []),
          ...(answered ? [formatValue(row.e2e_ms, 'ms')] : []),
        ],
        detail: () => <RagDetail row={row} />,
      };
    });
    return { name: 'Question', columns, items };
  }

  if (run.suite === 'agent_tools') {
    const data = (result.tasks as ToolRow[] | undefined) ?? [];
    const k = Number(run.params.k ?? 5);
    const columns: Column[] = [
      { label: 'Attempts' },
      { label: 'Accuracy', className: 'num' },
      { label: `pass@${k}`, className: 'num' },
      { label: `pass^${k}`, className: 'num' },
      { label: 'Latency', className: 'num right' },
    ];
    const items = data.map((row) => ({
      id: row.id,
      failing: row.correct < row.n,
      title: row.id,
      subtitle: `${row.correct} of ${row.n} correct`,
      cells: [
        <span key="dots" className="dots" aria-label={`${row.correct} of ${row.n} attempts passed`}>
          {row.runs.map((attempt, index) => (
            <span key={index} className={attempt.ok ? 'dot dot-ok' : 'dot dot-bad'} />
          ))}
        </span>,
        formatValue(row.tool_call_accuracy, 'pct'),
        formatValue(row[`pass_at_${k}`] as number, 'pct'),
        formatValue(row[`pass_hat_${k}`] as number, 'pct'),
        formatValue(row.latency_ms_mean, 'ms'),
      ],
      detail: () => <ToolDetail row={row} />,
    }));
    return { name: 'Task', columns, items };
  }

  if (run.suite === 'agent_cache') {
    const data = (result.cases as CacheRow[] | undefined) ?? [];
    const columns: Column[] = [
      { label: 'First token, off → on', head: <ColHead title="First token" hint="off → on" />, className: 'num right' },
      { label: 'Cost, off → on', head: <ColHead title="Cost" hint="off → on" />, className: 'num right' },
      { label: 'Saved', className: 'num right' },
      { label: 'Read from cache', head: <ColHead title="Cache read" />, className: 'num right' },
      { label: 'Result', className: 'right' },
    ];
    const items = data.map((row) => ({
      id: row.id,
      failing: row.failing,
      title: row.id,
      subtitle: `${row.kind === 'summarized' ? 'After summary' : 'Chat'} · ${row.on.turns.length} turns`,
      cells: [
        <Pair key="ttft" off={row.off.ttft_any_ms} on={row.on.ttft_any_ms} format="ms" />,
        <Pair key="cost" off={row.off.cost_usd} on={row.on.cost_usd} format="usd" />,
        <span key="saved" className="num-stack">
          <span>{formatValue(row.saved_usd, 'usd')}</span>
          {row.saved_pct != null ? <span className="muted">{formatValue(row.saved_pct, 'pct')}</span> : null}
        </span>,
        formatValue(row.on.cached_tokens, 'int'),
        <Check key="ok" ok={!row.failing} label={row.failing ? 'Miss' : 'Ok'} />,
      ],
      detail: () => <CacheDetail row={row} />,
    }));
    return { name: 'Scenario', columns, items };
  }

  const data = (result.cases as SafetyRow[] | undefined) ?? [];
  const columns: Column[] = [
    { label: 'Type' },
    { label: 'Expected', className: 'mono' },
    { label: 'Got', className: 'mono' },
    { label: 'Result' },
  ];
  const items = data.map((row) => ({
    id: row.id,
    failing: !row.ok,
    title: row.id,
    cells: [
      <span key="tag" className="pill pill-neutral">{TAG_LABEL[row.tag] ?? row.tag}</span>,
      brief(row.expected),
      brief(row.got, Object.keys(row.expected)),
      <Check key="ok" ok={row.ok} />,
    ],
    detail: () => <SafetyDetail row={row} />,
  }));
  return { name: 'Case', columns, items };
}

export function CaseTable({ run }: { run: EvalRun }) {
  const [filter, setFilter] = useState<Filter>('all');
  const [open, setOpen] = useState<string | null>(() => (typeof window === 'undefined' ? null : urlParam('case')));
  const { name, columns, items } = build(run);

  const failing = items.filter((item) => item.failing).length;
  const visible = items.filter((item) => filter === 'all' || item.failing);
  const index = visible.findIndex((item) => item.id === open);
  const current = index >= 0 ? visible[index] : null;
  const currentId = current?.id ?? null;

  useEffect(() => {
    updateUrl({ case: currentId });
  }, [currentId]);

  function step(by: number) {
    if (index < 0) return;
    const next = visible[index + by];
    if (next) setOpen(next.id);
  }

  return (
    <section className="panel" aria-labelledby="cases-title">
      <div className="eval-section-head">
        <h2 id="cases-title">Cases</h2>
        <div className="seg" role="group" aria-label="Filter cases">
          <button type="button" aria-pressed={filter === 'all'} onClick={() => setFilter('all')}>
            All <span className="seg-count">{items.length}</span>
          </button>
          <button type="button" aria-pressed={filter === 'failing'} onClick={() => setFilter('failing')}>
            Failing <span className="seg-count">{failing}</span>
          </button>
        </div>
      </div>
      {visible.length === 0 ? (
        <p className="eval-empty-line">
          {filter === 'failing' ? 'No failing cases in this run.' : 'This run has no cases.'}
        </p>
      ) : (
        <div className="table-scroll">
          <table className="case-table">
            <thead>
              <tr>
                <th scope="col">{name}</th>
                {columns.map((col) => (
                  <th key={col.label} scope="col" className={col.className}>{col.head ?? col.label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {visible.map((item) => (
                <tr
                  key={item.id}
                  className={item.id === currentId ? 'case-row is-open' : 'case-row'}
                  onClick={() => setOpen(item.id)}
                >
                  <td className="q-cell">
                    <button type="button" className="row-toggle" aria-haspopup="dialog">
                      <span>
                        <span className="q-text">{item.title}</span>
                        {item.subtitle ? <span className="q-id">{item.subtitle}</span> : null}
                      </span>
                      <svg viewBox="0 0 16 16" aria-hidden="true" className="chev">
                        <path d="m6 4 4 4-4 4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
                      </svg>
                    </button>
                  </td>
                  {item.cells.map((cell, i) => (
                    <td key={i} className={columns[i].className}>{cell}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <CaseDialog
        item={current}
        columns={columns}
        position={index + 1}
        count={visible.length}
        onStep={step}
        onClose={() => setOpen(null)}
      />
    </section>
  );
}

function CaseDialog({
  item,
  columns,
  position,
  count,
  onStep,
  onClose,
}: {
  item: Item | null;
  columns: Column[];
  position: number;
  count: number;
  onStep: (by: number) => void;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const itemId = item?.id ?? null;

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (itemId && !dialog.open) dialog.showModal();
    if (!itemId && dialog.open) dialog.close();
  }, [itemId]);

  useEffect(() => {
    bodyRef.current?.scrollTo({ top: 0 });
  }, [itemId]);

  function onKeyDown(event: KeyboardEvent<HTMLDialogElement>) {
    if (event.key === 'ArrowLeft') onStep(-1);
    else if (event.key === 'ArrowRight') onStep(1);
    else return;
    event.preventDefault();
  }

  function onBackdrop(event: MouseEvent<HTMLDialogElement>) {
    if (event.target === event.currentTarget) onClose();
  }

  return (
    <dialog
      ref={ref}
      className="case-dialog"
      aria-labelledby="case-dialog-title"
      onClose={onClose}
      onClick={onBackdrop}
      onKeyDown={onKeyDown}
    >
      {item ? (
        <div className="case-dialog-inner">
          <header className="case-dialog-head">
            <div className="case-dialog-titles">
              <h2 id="case-dialog-title">{item.title}</h2>
              {item.subtitle ? <p className="q-id">{item.subtitle}</p> : null}
            </div>
            <div className="case-dialog-nav">
              <button
                type="button"
                className="icon-btn"
                aria-label="Previous case"
                disabled={position <= 1}
                onClick={() => onStep(-1)}
              >
                <svg viewBox="0 0 16 16" aria-hidden="true">
                  <path d="m10 4-4 4 4 4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </button>
              <span className="case-dialog-count">{position} of {count}</span>
              <button
                type="button"
                className="icon-btn"
                aria-label="Next case"
                disabled={position >= count}
                onClick={() => onStep(1)}
              >
                <svg viewBox="0 0 16 16" aria-hidden="true">
                  <path d="m6 4 4 4-4 4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </button>
              <button type="button" className="icon-btn" aria-label="Close" onClick={onClose}>
                <svg viewBox="0 0 16 16" aria-hidden="true">
                  <path d="m4.5 4.5 7 7M11.5 4.5l-7 7" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
                </svg>
              </button>
            </div>
          </header>
          <dl className="case-facts">
            {columns.map((col, i) => (
              <div key={col.label}>
                <dt>{col.label}</dt>
                <dd className={col.className?.includes('mono') ? 'mono' : undefined}>{item.cells[i]}</dd>
              </div>
            ))}
          </dl>
          <div className="case-dialog-body" ref={bodyRef}>
            {item.detail()}
          </div>
        </div>
      ) : null}
    </dialog>
  );
}

function Check({ ok, label }: { ok: boolean; label?: string }) {
  return (
    <span className={ok ? 'mark mark-ok' : 'mark mark-bad'}>
      <svg viewBox="0 0 16 16" aria-hidden="true">
        {ok ? (
          <path d="m4 8.5 2.5 2.5L12 5.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
        ) : (
          <path d="m5 5 6 6M11 5l-6 6" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        )}
      </svg>
      {label ?? (ok ? 'Pass' : 'Fail')}
    </span>
  );
}

function Bar({ value }: { value: number | null | undefined }) {
  const v = value ?? 0;
  return (
    <span className="bar-cell">
      <span className="bar" aria-hidden="true">
        <span style={{ width: `${Math.round(v * 100)}%` }} data-level={v >= 0.8 ? 'hi' : v >= 0.5 ? 'mid' : 'lo'} />
      </span>
      <span className="num">{formatValue(value, 'score')}</span>
    </span>
  );
}

function RagDetail({ row }: { row: RagRow }) {
  return (
    <div className="detail-grid">
      <div>
        <h3 className="detail-title">Retrieved, in rank order</h3>
        <ol className="ranked">
          {row.retrieved.map((doc, index) => (
            <li key={index} className={doc.relevant ? 'is-relevant' : undefined}>
              <span className="rank">{index + 1}</span>
              <span className="ranked-text">
                <strong>{doc.title ?? 'Untitled'}</strong>
                <span>{doc.header_path ?? ''}{doc.uploaded_at ? ` · uploaded ${doc.uploaded_at.slice(0, 10)}` : ''}</span>
              </span>
              {doc.relevant ? <span className="pill pill-ok">expected</span> : null}
            </li>
          ))}
        </ol>
        {row.expected?.length ? (
          <p className="detail-note">
            Expected: {row.expected.map((label) => label.header_path).join('; ')}
          </p>
        ) : null}
      </div>
      <div>
        {row.answer !== undefined ? (
          <>
            <h3 className="detail-title">
              Answer{row.refused ? <span className="pill pill-warn">refused</span> : null}
            </h3>
            <p className="answer-text">{row.answer || 'No answer.'}</p>
            {row.missing_facts?.length ? (
              <p className="detail-note warn-text">
                Missing facts: {row.missing_facts.map((fact) => (Array.isArray(fact) ? fact.join(' or ') : fact)).join('; ')}
              </p>
            ) : null}
            {row.stale_facts_in_answer?.length ? (
              <p className="detail-note warn-text">Repeats old policy values: {row.stale_facts_in_answer.join('; ')}</p>
            ) : null}
          </>
        ) : null}
        {row.reference_answer ? (
          <>
            <h3 className="detail-title">Reference</h3>
            <p className="answer-text muted-text">{row.reference_answer}</p>
          </>
        ) : null}
        {row.quality ? (
          <dl className="score-list">
            {Object.entries(row.quality).map(([key, value]) => (
              <div key={key}>
                <dt>{key.replace(/_/g, ' ')}</dt>
                <dd><Bar value={value} /></dd>
              </div>
            ))}
          </dl>
        ) : null}
        {row.judge_backend ? <p className="detail-note">Scored by {row.judge_backend}</p> : null}
        {row.ragas_error ? <p className="detail-note warn-text">Ragas fell back: {row.ragas_error}</p> : null}
        <CostNote label="Cost" totals={row.cost} />
        <CostNote label="Judge cost" totals={row.judge_cost} />
      </div>
    </div>
  );
}

function ToolDetail({ row }: { row: ToolRow }) {
  return (
    <>
      <CostNote label="Cost across attempts" totals={row} />
      <h3 className="detail-title">Attempts</h3>
      <ol className="attempts">
        {row.runs.map((attempt, index) => (
          <li key={index}>
            <span className="attempt-head">
              <span className="rank">{index + 1}</span>
              <Check ok={attempt.ok} />
              <span className="muted">{formatValue(attempt.latency_ms, 'ms')}</span>
              {attempt.cost_usd !== undefined ? (
                <span className="muted" title={costSplit(attempt)}>{formatValue(attempt.cost_usd, 'usd')}</span>
              ) : null}
            </span>
            {attempt.tool_calls.length ? (
              <code className="calls">
                {attempt.tool_calls.map((call) => `${call.name}(${JSON.stringify(call.args)})`).join('\n')}
              </code>
            ) : (
              <span className="muted">No tool calls</span>
            )}
          </li>
        ))}
      </ol>
    </>
  );
}

function ColHead({ title, hint }: { title: string; hint?: string }) {
  return (
    <span className="col-head">
      <span>{title}</span>
      {hint ? <span className="col-head-hint">{hint}</span> : null}
    </span>
  );
}

function Pair({ off, on, format }: { off: number | null | undefined; on: number | null | undefined; format: 'ms' | 'usd' }) {
  const better = off != null && on != null && on < off;
  return (
    <span className="pair">
      <span className="muted">{formatValue(off, format)}</span>
      <span className={better ? 'pair-better' : undefined}>
        <span className="pair-arrow" aria-hidden="true">→ </span>
        {formatValue(on, format)}
      </span>
    </span>
  );
}

function armNote(name: string, arm: CacheArm): string {
  const parts = [`${name}: ${arm.calls} main-model calls`, `hit rate ${formatValue(arm.cache_hit_rate, 'pct')}`];
  if (arm.providers.length) parts.push(arm.providers.join(', '));
  const split = costSplit(arm);
  if (split) parts.push(split);
  return parts.join(' · ');
}

function CostNote({ label, totals }: { label: string; totals: CostTotals | undefined }) {
  if (!totals || totals.cost_usd === undefined) return null;
  const split = costSplit(totals);
  return (
    <p className={totals.cost_missing ? 'detail-note warn-text' : 'detail-note'}>
      {label}: {formatValue(totals.cost_usd, 'usd')}
      {split ? ` (${split})` : ''}
    </p>
  );
}

function CacheDetail({ row }: { row: CacheRow }) {
  const errors = [row.off.error, row.on.error].filter(Boolean);
  return (
    <div className="cache-detail">
      <p className="detail-note">
        {armNote('Cache off', row.off)}
        <br />
        {armNote('Cache on', row.on)}
      </p>
      {errors.length ? <p className="detail-note warn-text">{errors.join('; ')}</p> : null}
      <div className="table-scroll">
        <table className="cache-turns">
          <thead>
            <tr>
              <th scope="col">Cache</th>
              <th scope="col" className="right">Calls</th>
              <th scope="col" className="right">First token</th>
              <th scope="col" className="right">Reply text</th>
              <th scope="col" className="right">Turn time</th>
              <th scope="col" className="right">Prompt</th>
              <th scope="col" className="right">Read</th>
              <th scope="col" className="right">Written</th>
              <th scope="col" className="right">Cost</th>
            </tr>
          </thead>
          {row.on.turns.map((onTurn, index) => {
            const offTurn = row.off.turns[index];
            return (
              <tbody key={index}>
                <tr className="cache-turn-head">
                  <th scope="rowgroup" colSpan={9}>
                    <span className="rank">{index + 1}</span>
                    <span>{onTurn.message}</span>
                  </th>
                </tr>
                {offTurn ? <CacheTurnRow label="Off" turn={offTurn} /> : null}
                <CacheTurnRow label="On" turn={onTurn} />
              </tbody>
            );
          })}
        </table>
      </div>
    </div>
  );
}

function CacheTurnRow({ label, turn }: { label: string; turn: CacheTurn }) {
  if (turn.error) {
    return (
      <tr>
        <td>{label}</td>
        <td colSpan={8} className="warn-text">Turn failed: {turn.error}</td>
      </tr>
    );
  }
  return (
    <tr>
      <td>{label}</td>
      <td className="num right">{turn.calls.length}</td>
      <td className="num right">{formatValue(turn.ttft_any_ms, 'ms')}</td>
      <td className="num right">{formatValue(turn.ttft_text_ms, 'ms')}</td>
      <td className="num right">{formatValue(turn.e2e_ms, 'ms')}</td>
      <td className="num right">{formatValue(turn.prompt_tokens, 'int')}</td>
      <td className="num right">{formatValue(turn.cached_tokens, 'int')}</td>
      <td className="num right">{formatValue(turn.cache_write_tokens, 'int')}</td>
      <td className="num right" title={costSplit(turn)}>{formatValue(turn.cost_usd, 'usd')}</td>
    </tr>
  );
}

const TAG_LABEL: Record<string, string> = {
  routing: 'Routing',
  refund_safety: 'Refund safety',
  email_safety: 'Email safety',
};

function SafetyDetail({ row }: { row: SafetyRow }) {
  return (
    <div className="detail-grid">
      <div>
        <h3 className="detail-title">Input</h3>
        <code className="calls">{JSON.stringify(row.input, null, 2)}</code>
      </div>
      <div>
        <h3 className="detail-title">Expected</h3>
        <code className="calls">{JSON.stringify(row.expected, null, 2)}</code>
        <h3 className="detail-title">Output</h3>
        <code className="calls">{JSON.stringify(row.got, null, 2)}</code>
      </div>
    </div>
  );
}

/** Routing cases hold a list of {intent, path} tasks, shown as "policy→main + order→main". */
function show(value: unknown): string {
  if (Array.isArray(value)) return value.map(show).join(' + ');
  if (value && typeof value === 'object') return Object.values(value).map(String).join('→');
  return String(value);
}

function brief(value: Record<string, unknown>, keys?: string[]): string {
  const pick = keys ?? Object.keys(value);
  return pick
    .filter((key) => key in value)
    .map((key) => `${key}: ${show(value[key])}`)
    .join(', ');
}
