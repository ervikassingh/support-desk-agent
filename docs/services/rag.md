# rag

Python FastAPI service on `:8001` that owns the policy corpus: document uploads, parsing, chunking, embeddings, hybrid search, grounded answers, and retrieval evals. The BullMQ ingest worker runs in the same process by default.

Code: `apps/rag/src/rag/`. Ingest in `ingest.py` and `worker.py`, parsing in `parse.py`, chunking in `chunking.py`, search in `retrieve.py`.

## Endpoints

| Method | Path | Caller | Does |
| --- | --- | --- | --- |
| GET | `/health` | ops | DB, embedding model and dim, active chunk table, worker flag |
| POST | `/documents/reserve` | api | `{filename, sourceUri}`. Creates a `queued` row stamped with `uploaded_at` and returns its `storage_path` |
| GET | `/documents`, `/documents/{id}` | api | Document rows with `chunk_count` |
| POST | `/documents/{id}/status` | api | Marks a row failed when enqueue fails |
| POST | `/retrieve` | agent | `{query, top_k=5}`. Hybrid search; returns `documents`, `citations`, `usage` |
| POST | `/answer`, `/answer/stream` | — | Retrieve, then `MAIN_MODEL` answers with `[n]` citations (stream is SSE) |
| POST | `/evals/run` | dev | Golden-set retrieval metrics, optional answer scoring |

## CLI

Run from `apps/rag`:

```bash
poetry run rag-worker          # worker alone (set WORKER_ENABLED=false on the API)
poetry run rag-seed            # write data/seed/*, data/seed/history/*, and evals/golden_dataset.json
poetry run rag-seed --ingest   # also ingest every file, back-dated to its effective date; skips files already ingested
poetry run rag-seed --ingest --reset  # first drop every document, chunk table, and file in data/uploads
poetry run rag-reindex         # re-embed after changing EMBEDDING_MODEL / EMBEDDING_DIM
poetry run rag-golden          # draft golden cases into evals/golden.generated.json
poetry run pytest
```

## Pipeline

```mermaid
flowchart LR
  subgraph ingest [Ingest worker]
    job[(Redis 'ingest' job)] --> parse[Parse to Markdown<br/>with page markers]
    parse --> chunk[Heading-first chunks<br/>800 tokens, 100 overlap]
    chunk --> embed[Embed with title and<br/>header-path prefix]
    embed --> store[(chunks_model_dim<br/>HNSW + BM25)]
  end
  subgraph query [Retrieve]
    q[agent POST /retrieve] --> bm25[BM25 top 50]
    q --> vec[Vector top 50]
    store --> bm25
    store --> vec
    bm25 --> rrf[Dedupe identical text<br/>RRF fusion, k = 60]
    vec --> rrf
    rrf --> topk[Top k + citations]
  end
```

- **Formats.** PDF, DOCX, HTML, Markdown, and text are parsed to Markdown with `<!-- page:N -->` markers, so one chunker handles all of them. URLs are fetched with a plain HTTP GET; public Google Docs links are exported as PDF.
- **Chunks.** A chunk never crosses a heading, so each has one header path for precise citations. The embedded text is prefixed with `[Title] › header path (p. N)`.
- **Hybrid search.** BM25 and vector search each return 50 candidates, fused with reciprocal rank fusion. No reranker, no score threshold.
- **Uploads.** Every upload is its own document, stored flat as `data/uploads/<YYYY-MM-DD_HH-MM-SS>_<name>` (URL uploads are named after the URL). Uploading a file name again does not replace anything: both stay searchable. Identical chunk text across uploads is returned once, from the most recent upload.
- **Conflicts.** Each context block carries `uploaded=YYYY-MM-DD HH:MM UTC`. The answer prompt (and the agent's policy prompt) says to answer from the most recent upload when blocks disagree, add one sentence that an older document says otherwise, and not repeat the older details. Retrieval itself does not filter by date.
- **One table per embedding model.** `chunks_<model>_<dim>`. After changing the model, run `rag-reindex` or search returns nothing.

The upload path from the browser is in [Document ingest](../flows/document-ingest.md).

## Config

Reads the root `.env`, then `apps/rag/.env` (later wins).

| Variable | Default |
| --- | --- |
| `DATABASE_URL`, `REDIS_URL` | local Postgres and Redis |
| `RAG_AUTH_TOKEN` | required. Checked on every route except `/health`. Must match the api and the agent |
| `UPLOADS_DIR` | `<repo>/data/uploads` |
| `OPENROUTER_API_KEY` | required |
| `MAIN_MODEL`, `JUDGE_MODEL` | `anthropic/claude-sonnet-5.5`, `openai/gpt-6.2-sol` |
| `EMBEDDING_MODEL`, `EMBEDDING_DIM` | `openai/text-embedding-3-small`, `1536` |
| `CHUNK_TOKENS`, `CHUNK_OVERLAP` | `800`, `100` |
| `CANDIDATE_K`, `RRF_K` | `50`, `60` |
| `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | —, `support-rag` |
| `WORKER_ENABLED` | `true` |

## Seed corpus

`rag/seed_corpus.py` is the source of truth. `seed.py` renders it into `data/seed/` (current files) and `data/seed/history/<effective date>/` (older versions), and writes the golden set. The seed ingest uses each file's effective date as its upload date, so an older policy is always an older upload. Edit the corpus, not the generated files. Output is byte-for-byte reproducible, so regenerating does not change content hashes.

Nine documents in all five formats: Refunds (md), Shipping (txt), Returns (html), Warranty (docx), Privacy (pdf), Payments (md), Account (txt), Order changes (md), Damaged and wrong items (html). Sections hold thresholds and exceptions that interact across documents: the $500 high-value inspection and 2 year warranty, the holiday refund extension, the 10% restocking fee waived for damaged items, the 48 hour damage report against the 30 day refund window, and cancellation "within 1 hour or until it ships, whichever comes first". Some sections are nested (`Refunds > Window > Holiday extension`).

Seven documents have older versions (Refunds has two). Between versions, facts change (restocking fee 15% to 10%, free shipping $35 to $50, invoices 5 to 7 years), sections are added, renamed (`Return label` to `Label`), or removed (`Shipping > Canada`), and some stay identical. Identical sections collapse to one chunk at retrieval. Changed sections stay searchable in every upload (RAG-TD-4), which is what the versioned cases measure.

A section whose text changed has a `marker`: a phrase only that version contains. Golden labels carry the current marker as `contains`, so an old version of the right section does not count as a hit. Cases also list the old markers as `stale`, and old values as `forbidden_facts`.

## Evals

`apps/rag/evals/golden_dataset.json` is generated from the corpus, so each question maps to a known `title` and `header_path`. Edit `seed_corpus.py`, not the JSON. `tests/test_golden.py` fails when the two drift, when a changed section has no marker, or when a reference answer fails its own fact check. Each case has a `kind`:

| Kind | Cases | Checks |
| --- | --- | --- |
| `single_section` | 23 | One question per unchanged section |
| `versioned` | 28 | Questions on sections that changed between versions, and traps where the old policy gives a different answer |
| `paraphrase` | 17 | Colloquial wording, applying a rule to a case, abbreviations, typos |
| `multi_section` | 11 | Answers that need two or three sections, often from two documents |
| `unanswerable` | 9 | `answerable: false`, no labels. Topics the corpus lacks, near misses, off-domain |

Ranking metrics average over answerable cases only. `stale_in_top_5_rate` is the share of cases with `stale` markers where an older upload ranked in the top 5. With `answer`:

- `fact_recall`: required `answer_facts` (amounts, days, limits) found in the answer. A list entry is a set of accepted spellings.
- `stale_answer_rate`: answers that repeat a `forbidden_facts` value from an older upload.
- `decline_accuracy` and `false_refusal_rate`: unanswerable cases should decline; answerable ones should not. A decline is the `refused` flag or a "don't know" style phrase in the answer.

Answer-quality scores skip unanswerable cases.

```bash
poetry run rag-seed --ingest --reset   # only the seed corpus, so numbers are comparable
curl -XPOST localhost:8001/evals/run -H 'content-type: application/json' -d '{"answer":true,"judge":true}'
```

Reports hit@5, recall@5, precision@5, MRR@10, MAP@10, and nDCG@10. With `answer`, also latency, tokens, and cost. With `judge`, faithfulness, groundedness, answer relevance, and context relevance (Ragas, with a JSON-judge fallback).

## Known gaps

- **RAG-TD-1** — No reranker and no weak-retrieval refusal; off-topic questions get loosely related context. Declining unanswerable questions is left to the answer prompt.
- **RAG-TD-4** — Older uploads stay searchable, so an outdated section can outrank the current one. Conflicts are left to the answer prompt, which prefers the most recent upload only when both blocks make the top k. Documents cannot be deleted from the UI or API.
- **RAG-TD-12** — The schema is created with `CREATE TABLE IF NOT EXISTS` and has no migrations. A database from before upload dates needs `rag-seed --ingest --reset`.
- **RAG-TD-5** — Parsing is synchronous and blocks the API when the worker runs in-process.
- **RAG-TD-6** — No embedding or retrieval cache.
- **RAG-TD-7** — Ingest embeds a whole document in one request and inserts row by row.
- **RAG-TD-8** — Reindex loads everything into memory and never drops old tables.
- **RAG-TD-9** — Will not boot if Postgres is not up yet.
- **RAG-TD-10** — Status endpoint accepts any string; retrying documents look `queued`.
- **RAG-TD-11** — Approximate character offsets; `/answer/stream` keeps running after the client disconnects.

Decisions: [rag](../decisions/service-decisions.md#rag), [ADR 0005](../decisions/005-paradedb-single-postgres.md), [ADR 0006](../decisions/006-bullmq-ingest-queue.md).
