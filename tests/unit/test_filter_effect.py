"""The version-filter effect analysis: pairing, statistics, determinism and the figure."""

from __future__ import annotations

import pytest

from version_aware_rag.retrieval import filter_effect as fe


def _run(method: str, item: str, filtered: bool, mrr: float, vcr: float) -> dict[str, object]:
    metrics = {"mrr@10": mrr, "recall@10": mrr, "ndcg@10": mrr, "vcr@10": vcr}
    return {"method": method, "item_id": item, "filtered": filtered, "metrics": metrics}


def _runs(gain: float, items: int = 12) -> list[dict[str, object]]:
    out = []
    for method in ("bm25", "dense"):
        for n in range(items):
            base = 0.2 + 0.02 * (n % 3)
            out.append(_run(method, f"T1-{n:02d}", False, base, 0.7))
            out.append(_run(method, f"T1-{n:02d}", True, min(1.0, base + gain), 0.0))
    return out


def test_consistent_gain_is_significant_and_counted() -> None:
    res = fe.analyse(_runs(0.3), n_resamples=500)
    assert [r["method"] for r in res["methods"]] == ["bm25", "dense"]
    c = res["methods"][0]["change"]["mrr@10"]
    assert c["mean"] == pytest.approx(0.3)
    assert (c["better"], c["tied"], c["worse"]) == (12, 0, 0)
    assert c["significant_holm"] is True
    assert c["ci_low"] > 0


def test_no_change_is_not_significant() -> None:
    res = fe.analyse(_runs(0.0), n_resamples=500)
    c = res["methods"][0]["change"]["mrr@10"]
    assert (c["better"], c["tied"], c["worse"]) == (0, 12, 0)
    assert c["significant_holm"] is False


def test_t2_set_is_one_cluster() -> None:
    runs = []
    for v in ("1.4", "1.5", "2.0"):
        runs += [
            _run("bm25", f"T2-07@{v}", False, 0.1, 0.7),
            _run("bm25", f"T2-07@{v}", True, 0.5, 0),
        ]
    res = fe.analyse(runs, n_resamples=100)
    assert res["methods"][0]["n_items"] == 3
    assert res["methods"][0]["n_clusters"] == 1


def test_mismatched_items_are_refused() -> None:
    runs = _runs(0.3)
    runs.pop()  # drop one filtered run
    with pytest.raises(ValueError, match="different items"):
        fe.analyse(runs, n_resamples=10)


def test_deterministic_and_figure_is_valid_svg() -> None:
    a = fe.analyse(_runs(0.3), n_resamples=200)
    b = fe.analyse(_runs(0.3), n_resamples=200)
    assert a == b
    svg = fe.render_svg(a, "unit test")
    assert svg.startswith("<svg") and svg.rstrip().endswith("</svg>")
    assert "bm25" in svg and "dense" in svg
    md = fe.render_markdown(a, "unit test")
    assert "by construction" in md


def test_p_value_floor_is_not_shown_as_zero() -> None:
    assert fe._p(0.0, 10_000) == "< 0.0001"
    assert fe._p(0.0230, 10_000) == "0.0230"
