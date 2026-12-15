"""Reading the version from the question text, and the three version-source policies."""

from __future__ import annotations

from typing import Any

import pytest

from version_aware_rag.retrieval.version_source import analyse, resolve_version


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("What changed in DuckDB 1.4?", "1.4"),
        ("In DuckDB 2.0, how does it differ from v1.5?", "2.0"),
        ("DuckDB 1.4.1 fixed it", "1.4"),
        ("Which function truncates a timestamp?", None),
        ("Version 11.2 of a library", None),
        ("Use 1.20 as the ratio", None),
        ("Needs 3.12 or newer", None),
    ],
)
def test_resolve_version(question: str, expected: str | None) -> None:
    assert resolve_version(question) == expected


def _run(item: str, method: str, filtered: bool, mrr: float, vcr: float) -> dict[str, Any]:
    return {
        "item_id": item,
        "method": method,
        "filtered": filtered,
        "metrics": {"mrr@10": mrr, "recall@10": mrr, "ndcg@10": mrr, "vcr@10": vcr},
    }


def test_stated_filters_only_items_naming_a_version() -> None:
    items = {
        "T1-01": {"question": "Which function in DuckDB 1.4 does x?", "target_version": "1.4"},
        "T1-02": {"question": "Which function does y?", "target_version": "1.3"},
    }
    runs = []
    for iid in items:
        runs += [_run(iid, "bm25", False, 0.2, 0.7), _run(iid, "bm25", True, 1.0, 0.0)]
    r = analyse(runs, items, 200)
    row = r["methods"][0]
    assert row["n_stated"] == 1 and r["stated_items"] == {"T1-01": "1.4"}
    assert row["policy"]["none"]["mrr@10"]["mean"] == pytest.approx(0.2)
    assert row["policy"]["stated"]["mrr@10"]["mean"] == pytest.approx(0.6)
    assert row["policy"]["supplied"]["mrr@10"]["mean"] == pytest.approx(1.0)
    assert row["policy"]["stated"]["vcr@10"]["mean"] == pytest.approx(0.35)


def test_a_question_naming_a_different_version_than_its_target_is_refused() -> None:
    items = {"T1-01": {"question": "In DuckDB 1.2, what is x?", "target_version": "1.5"}}
    runs = [_run("T1-01", "bm25", False, 0.2, 0.7), _run("T1-01", "bm25", True, 1.0, 0.0)]
    with pytest.raises(ValueError, match=r"names 1\.2"):
        analyse(runs, items, 100)
