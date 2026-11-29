"""Run the golden set and optionally upload a LangSmith experiment."""

from __future__ import annotations

import json
import os
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from rag.answer import answer_events
from rag.billing import capture_costs, cost_totals, fill_missing_costs
from rag.evals.judge import judge_relevance, score_answer
from rag.evals.metrics import (
    average_precision_at,
    contains_phrase,
    hit_at,
    mean,
    mrr_at,
    ndcg_at,
    precision_at,
    recall_at,
    relevance_flags,
)
from rag.retrieve import retrieve
from rag.settings import get_settings

_GOLDEN = Path(__file__).resolve().parents[3] / "evals" / "golden_dataset.json"

# The answer prompt tells the model to say it doesn't know. These are the ways it says so.
_DECLINE_PHRASES = (
    "don't know",
    "do not know",
    "don't have",
    "do not have information",
    "doesn't contain",
    "does not contain",
    "doesn't mention",
    "does not mention",
    "doesn't say",
    "does not say",
    "doesn't specify",
    "does not specify",
    "not mentioned",
    "not specified",
    "no information",
    "isn't covered in",
    "not covered in the",
)


def load_golden() -> list[dict[str, Any]]:
    return json.loads(_GOLDEN.read_text())


def declines(answer: str | None, refused: bool) -> bool:
    if refused:
        return True
    text = (answer or "").lower().replace("\u2019", "'")
    return any(phrase in text for phrase in _DECLINE_PHRASES)


def stale_in_top(documents: list[dict], stale: list[dict], k: int = 5) -> bool:
    """Whether an older upload's superseded text of a labeled section ranks in the top k."""
    return any(
        (doc.get("title") or "") == marker["title"] and contains_phrase(doc.get("content"), marker["contains"])
        for doc in documents[:k]
        for marker in stale
    )


def fact_check(answer: str | None, facts: list, forbidden: list[str]) -> dict[str, Any]:
    """Required facts found (a list entry is a set of accepted spellings) and stale values repeated."""
    found = [any(contains_phrase(answer, option) for option in ([f] if isinstance(f, str) else f)) for f in facts]
    return {
        "fact_recall": round(sum(found) / len(found), 4) if found else None,
        "missing_facts": [fact for fact, ok in zip(facts, found, strict=True) if not ok],
        "stale_facts_in_answer": [fact for fact in forbidden if contains_phrase(answer, fact)],
    }


def _ranking(flags: list[int], n_relevant: int) -> dict[str, float]:
    return {
        "hit_at_5": hit_at(flags, 5),
        "recall_at_5": recall_at(flags, 5, n_relevant),
        "precision_at_5": precision_at(flags, 5),
        "mrr_at_10": mrr_at(flags, 10),
        "map_at_10": average_precision_at(flags, 10, n_relevant),
        "ndcg_at_10": ndcg_at(flags, 10, n_relevant),
    }


async def _answer_case(question: str) -> dict[str, Any]:
    started = time.perf_counter()
    first_token_at = None
    final: dict[str, Any] = {}
    async for event in answer_events(question):
        if event["type"] == "token" and first_token_at is None:
            first_token_at = time.perf_counter()
        if event["type"] == "done":
            final = event
    finished = time.perf_counter()
    usage = final.get("usage") or {}
    return {
        "answer": final.get("answer"),
        "refused": final.get("refused", False),
        "citations": final.get("citations") or [],
        "ttft_ms": None if first_token_at is None else round((first_token_at - started) * 1000, 1),
        "e2e_ms": round((finished - started) * 1000, 1),
        "usage": usage,
    }


async def run_rag_evals(
    *,
    answer: bool = True,
    judge: bool = True,
    limit: int | None = None,
    on_progress: Callable[[int], Awaitable[None]] | None = None,
) -> dict[str, Any]:
    cases = load_golden()
    if limit is not None:
        cases = cases[:limit]
    rows = []
    for case in cases:
        if on_progress is not None:
            await on_progress(len(rows))
        found = await retrieve(case["question"], top_k=10)
        documents = found["documents"]
        labels = case["relevant"]
        answerable = case.get("answerable", True)
        flags = relevance_flags(documents, labels, 10)
        source = "labels"
        n_relevant = len(labels)
        answer_costs: list[dict[str, Any]] = []
        judge_costs: list[dict[str, Any]] = []
        if judge and answerable and not any(flags) and documents:
            with capture_costs() as judge_costs:
                judged = await judge_relevance(case["question"], documents[:5])
            flags = judged + [0] * max(0, 10 - len(judged))
            n_relevant = sum(judged) or len(labels)
            source = "judge"
        row: dict[str, Any] = {
            "id": case["id"],
            "kind": case.get("kind"),
            "answerable": answerable,
            "question": case["question"],
            "relevance_source": source,
            "expected": labels,
            "reference_answer": case.get("reference_answer"),
            "ranking": _ranking(flags, n_relevant),
            "retrieved": [
                {
                    "title": doc.get("title"),
                    "header_path": doc.get("header_path"),
                    "uploaded_at": doc.get("uploaded_at"),
                    "score": doc.get("score"),
                    "relevant": bool(flags[index]) if index < len(flags) else False,
                }
                for index, doc in enumerate(documents)
            ],
        }
        if case.get("stale"):
            row["stale_in_top_5"] = stale_in_top(documents, case["stale"], 5)
        if answer:
            with capture_costs() as answer_costs:
                generated = await _answer_case(case["question"])
            row["answer"] = generated["answer"]
            row["refused"] = generated["refused"]
            row["declined"] = declines(generated["answer"], generated["refused"])
            if case.get("answer_facts") or case.get("forbidden_facts"):
                row.update(
                    fact_check(generated["answer"], case.get("answer_facts") or [], case.get("forbidden_facts") or [])
                )
            row["ttft_ms"] = generated["ttft_ms"]
            row["e2e_ms"] = generated["e2e_ms"]
            row["usage"] = generated["usage"]
            # A correct "I don't know" scores low on faithfulness and relevance, so
            # unanswerable cases are graded on declining instead.
            if judge and answerable and generated["answer"]:
                contexts = [doc.get("embed_text") or doc.get("content") or "" for doc in documents]
                with capture_costs() as graded_costs:
                    graded = await score_answer(case["question"], generated["answer"], contexts)
                judge_costs = [*judge_costs, *graded_costs]
                row["quality"] = graded["scores"]
                row["judge_backend"] = graded["backend"]
                if graded["ragas_error"]:
                    row["ragas_error"] = graded["ragas_error"]
        row["answer_costs"] = answer_costs
        row["judge_costs"] = judge_costs
        rows.append(row)

    await fill_missing_costs([e for row in rows for e in (*row["answer_costs"], *row["judge_costs"])])
    for row in rows:
        row["cost"] = cost_totals(row["answer_costs"])
        row["judge_cost"] = cost_totals(row["judge_costs"])

    ranking_keys = ("hit_at_5", "recall_at_5", "precision_at_5", "mrr_at_10", "map_at_10", "ndcg_at_10")
    answerable_rows = [row for row in rows if row["answerable"]]
    unanswerable_rows = [row for row in rows if not row["answerable"]]
    summary: dict[str, Any] = {
        key: round(mean([row["ranking"][key] for row in answerable_rows]), 4) for key in ranking_keys
    }
    summary["answerable_cases"] = len(answerable_rows)
    summary["unanswerable_cases"] = len(unanswerable_rows)
    versioned = [row for row in rows if "stale_in_top_5" in row]
    summary["versioned_cases"] = len(versioned)
    summary["stale_in_top_5_rate"] = (
        round(mean([float(row["stale_in_top_5"]) for row in versioned]), 4) if versioned else None
    )
    if answer:
        with_facts = [row["fact_recall"] for row in rows if row.get("fact_recall") is not None]
        summary["fact_recall"] = round(mean(with_facts), 4) if with_facts else None
        guarded_ids = {case["id"] for case in cases if case.get("forbidden_facts")}
        guarded = [row for row in rows if row["id"] in guarded_ids and "stale_facts_in_answer" in row]
        summary["stale_answer_rate"] = (
            round(mean([float(bool(row["stale_facts_in_answer"])) for row in guarded]), 4) if guarded else None
        )
        summary["decline_accuracy"] = (
            round(mean([float(row["declined"]) for row in unanswerable_rows]), 4) if unanswerable_rows else None
        )
        summary["false_refusal_rate"] = (
            round(mean([float(row["declined"]) for row in answerable_rows]), 4) if answerable_rows else None
        )
        summary["ttft_ms"] = round(mean([row["ttft_ms"] or 0 for row in rows if row.get("ttft_ms") is not None]), 1) if any(row.get("ttft_ms") is not None for row in rows) else None
        summary["e2e_ms"] = round(mean([row.get("e2e_ms") or 0 for row in rows]), 1)
        summary["prompt_tokens"] = sum(int((row.get("usage") or {}).get("prompt_tokens") or 0) for row in rows)
        summary["completion_tokens"] = sum(int((row.get("usage") or {}).get("completion_tokens") or 0) for row in rows)
        summary["embedding_tokens"] = sum(int((row.get("usage") or {}).get("embedding_tokens") or 0) for row in rows)
        answered = cost_totals([e for row in rows for e in row["answer_costs"]])
        summary["cost_usd"] = answered["cost_usd"]
        summary["cost_missing"] = answered["cost_missing"]
        for key in ("faithfulness", "groundedness", "answer_relevance", "context_relevance"):
            values = [row["quality"][key] for row in rows if row.get("quality") and key in row["quality"]]
            summary[key] = round(mean(values), 4) if values else None
    if judge:
        judged = cost_totals([e for row in rows for e in row["judge_costs"]])
        summary["judge_cost_usd"] = judged["cost_usd"]
        summary["judge_cost_missing"] = judged["cost_missing"]
    experiment = _langsmith(cases, rows)
    return {"cases": len(rows), "summary": summary, "results": rows, "langsmith": experiment}


def _langsmith(cases: list[dict], rows: list[dict]) -> dict[str, Any]:
    settings = get_settings()
    if not settings.langsmith_api_key:
        return {"uploaded": False, "reason": "LANGSMITH_API_KEY is not set"}
    try:
        os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key
        from langsmith import Client

        client = Client()
        name = "support-rag-golden"
        existing = list(client.list_datasets(dataset_name=name))
        dataset = existing[0] if existing else client.create_dataset(dataset_name=name, description="RAG golden set")
        if not existing:
            for case in cases:
                client.create_example(
                    inputs={"question": case["question"]},
                    outputs={
                        "relevant": case["relevant"],
                        "answerable": case.get("answerable", True),
                        "reference_answer": case.get("reference_answer"),
                    },
                    dataset_id=dataset.id,
                    metadata={"id": case["id"], "kind": case.get("kind")},
                )
        for case, row in zip(cases, rows, strict=False):
            # create_run returns None, so we pick the id ourselves. A run without
            # end_time stays "pending" in LangSmith, so always send both timestamps.
            run_id = uuid.uuid4()
            ended = datetime.now(timezone.utc)
            started = ended - timedelta(milliseconds=float(row.get("e2e_ms") or 0))
            client.create_run(
                id=run_id,
                name=row["id"],
                run_type="chain",
                inputs={"question": case["question"]},
                outputs={"answer": row.get("answer"), "retrieved": row.get("retrieved")},
                project_name=settings.langsmith_project,
                start_time=started,
                end_time=ended,
            )
            scores = dict(row["ranking"]) if row["answerable"] else {}
            scores.update(row.get("quality") or {})
            if "declined" in row:
                scores["declined_correctly"] = float(row["declined"] != row["answerable"])
            for key, value in scores.items():
                if isinstance(value, (int, float)):
                    client.create_feedback(run_id, key=key, score=float(value))
        client.flush()
        return {"uploaded": True, "dataset": name, "project": settings.langsmith_project}
    except Exception as exc:  # noqa: BLE001
        return {"uploaded": False, "reason": str(exc)}
