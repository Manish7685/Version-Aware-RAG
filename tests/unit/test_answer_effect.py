"""The filtered-vs-unfiltered answer comparison (no model, no network)."""

from __future__ import annotations

from typing import Any

import pytest

from version_aware_rag.answer.answer_effect import analyse, render_markdown, sign_test_p
from version_aware_rag.answer.pipeline import Answer, AnswerPipeline, aggregate, score_item


def test_sign_test_exact_values() -> None:
    assert sign_test_p(0, 0) == 1.0
    assert sign_test_p(5, 5) == 1.0
    assert sign_test_p(8, 0) == pytest.approx(2 * (1 / 2**8))
    assert sign_test_p(0, 8) == sign_test_p(8, 0)
    assert sign_test_p(1, 2) == pytest.approx(1.0)


def _s(
    i: str, typ: str, correct: bool | None, abstain: bool = False, ci: float | None = None
) -> dict[str, Any]:
    d: dict[str, Any] = {
        "draft_id": i,
        "type": typ,
        "correct": correct,
        "abstain": abstain,
        "flags": [],
    }
    if ci is not None:
        d["cited_incompatible"] = ci
    return d


def _run(scores: list[dict[str, Any]]) -> dict[str, Any]:
    return {"method": "hybrid", "label": "x", "scores": scores, "aggregate": aggregate_stub(scores)}


def aggregate_stub(scores: list[dict[str, Any]]) -> dict[str, Any]:
    for s in scores:
        s.setdefault("citation_precision", 1.0)
    return aggregate(scores)


def test_pairs_flips_and_wrong_version_citations() -> None:
    fil = _run(
        [
            _s("a", "T1", True),
            _s("b", "T1", True),
            _s("c", "T1", False, True),
            _s("t", "T5", True, True),
        ]
    )
    unf = _run(
        [
            _s("a", "T1", True, ci=0.0),
            _s("b", "T1", False, ci=0.5),
            _s("c", "T1", False, True),
            _s("t", "T5", False, False, ci=1.0),
        ]
    )
    r = analyse(fil, unf)
    assert r["paired"] == {"both": 1, "only_filtered": 1, "only_unfiltered": 0, "neither": 1}
    assert r["flips"] == [{"item": "b", "type": "T1", "filtered": "correct", "unfiltered": "wrong"}]
    assert r["answers_citing_wrong_version"] == {"unfiltered": 2, "of": 3}
    assert r["t5_abstained"] == {"filtered": 1, "unfiltered": 0, "n": 1}
    assert "p = 1.000" in render_markdown(r, "test")


def test_mismatched_items_are_refused() -> None:
    with pytest.raises(ValueError):
        analyse(_run([_s("a", "T1", True)]), _run([_s("b", "T1", True)]))


class _Retriever:
    def __init__(self) -> None:
        self.seen: list[str | None] = []

    def retrieve(self, query: str, version: str | None, k: int) -> list[tuple[str, float]]:
        self.seen.append(version)
        return []


def test_unfiltered_answer_run_drops_only_the_retrieval_filter() -> None:
    r = _Retriever()
    pipe = AnswerPipeline(r, None, None, lambda p: [])  # type: ignore[arg-type]
    pipe.answer("q", "1.4")
    pipe.answer("q", "1.4", filter_retrieval=False)
    assert r.seen == ["1.4", None]


def test_cited_incompatible_is_scored_per_answer() -> None:
    item = {
        "draft_id": "d",
        "type": "T1",
        "gold_short_answer": "x",
        "accepted_aliases": [],
        "answer_type": "identifier",
    }
    ans = Answer("q", "1.4", False, "x", "x", ["c1", "c2", "c3", "c4"], ["c1"], [])
    out = score_item(item, ans, {}, lambda c: c in ("c1", "c2"))
    assert out["cited_incompatible"] == 0.5
    assert "cited_incompatible" not in score_item(item, ans, {})
