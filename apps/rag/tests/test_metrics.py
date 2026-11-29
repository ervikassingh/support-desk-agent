from datetime import datetime, timezone

from rag.evals.metrics import (
    average_precision_at,
    hit_at,
    mrr_at,
    ndcg_at,
    precision_at,
    recall_at,
    relevance_flags,
)
from rag.retrieve import canonicalize, reciprocal_rank_fusion


def test_ranking_metrics():
    flags = [1, 0, 1, 0, 0]
    assert hit_at(flags, 5) == 1
    assert precision_at(flags, 5) == 0.4
    assert recall_at(flags, 5, 2) == 1
    assert mrr_at(flags, 10) == 1
    assert average_precision_at(flags, 10, 2) == (1 + 2 / 3) / 2
    assert 0.9 < ndcg_at(flags, 10, 2) < 0.93
    assert hit_at([0, 0], 5) == 0
    assert mrr_at([0, 0, 1], 2) == 0


def test_relevance_flags_match_title_and_header_once():
    documents = [
        {"title": "Refunds", "header_path": "Refunds > Window"},
        {"title": "Refunds", "header_path": "Refunds > Window"},
        {"title": "Shipping", "header_path": "Shipping > Express"},
    ]
    labels = [
        {"title": "Refunds", "header_path": "Refunds > Window"},
        {"title": "Shipping", "header_path": "Shipping > Standard"},
    ]
    assert relevance_flags(documents, labels, 10) == [1, 0, 0]


def test_relevance_flags_with_contains_pick_the_current_version():
    old = {"title": "Refunds", "header_path": "Refunds > Restocking fee", "content": "minus a 15% restocking fee"}
    new = {"title": "Refunds", "header_path": "Refunds > Restocking fee", "content": "minus a 10%\nrestocking fee"}
    labels = [{"title": "Refunds", "header_path": "Refunds > Restocking fee", "contains": "minus a 10% restocking fee"}]
    assert relevance_flags([old, new], labels, 10) == [0, 1]


def test_fusion_collapses_identical_text_to_the_latest_upload():
    rows = [
        {"id": "z-old", "content_hash": "h", "uploaded_at": datetime(2025, 1, 1, tzinfo=timezone.utc)},
        {"id": "new", "content_hash": "h", "uploaded_at": datetime(2026, 3, 1, tzinfo=timezone.utc)},
        {"id": "other", "content_hash": "o", "uploaded_at": datetime(2025, 1, 1, tzinfo=timezone.utc)},
    ]
    fused = reciprocal_rank_fusion(
        canonicalize(rows, [["z-old", "other"], ["new"]]),
        k=60,
    )
    assert fused[0][0] == "new"
    assert all(item != "z-old" for item, _score in fused)
