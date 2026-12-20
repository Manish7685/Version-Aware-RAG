"""Benchmark extension: planning, independence rules and the freeze gate (synthetic corpus)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import pytest

from version_aware_rag.benchmark import drafting as d
from version_aware_rag.benchmark import extension as ex
from version_aware_rag.benchmark import extension_commands as cmd
from version_aware_rag.benchmark.inventory import NO_CHANGE
from version_aware_rag.settings import Settings

VERSIONS = d.CORPUS_VERSIONS
LONG = "x" * 400


def _chunk(version: str, page: str, n: int, content: str) -> dict[str, Any]:
    return {
        "chunk_id": f"c-{version}-{page.replace('/', '_')}-{n}",
        "version": version,
        "source_kind": "docs_page",
        "source_path": f"docs/{version}/{page}.md",
        "content": content,
    }


def _pool(stable_pages: int = 6, dirs: int = 4) -> d.PassagePool:
    chunks: dict[str, list[dict[str, Any]]] = {v: [] for v in VERSIONS}
    for v in VERSIONS:
        for i in range(stable_pages):  # identical content in every version
            chunks[v].append(_chunk(v, f"stable/p{i}", 0, f"stable page {i} {LONG}"))
        for k in range(dirs):  # version-specific content, two pages per directory
            for pg in range(2):
                chunks[v].append(_chunk(v, f"dir{k}/q{pg}", 0, f"{v} dir {k} page {pg} {LONG}"))
    return d.PassagePool(chunks, {}, max_chars=2500, per_version=2)


def _cfg(**over: Any) -> ex.ExtensionSettings:
    base: dict[str, Any] = {
        "T1": 4,
        "T3": 0,
        "T4": 5,
        "T5": 0,
        "salt": "test",
        "min_chunk_chars": 300,
        "t4_max_chunk_chars": 1500,
    }
    return ex.ExtensionSettings(**{**base, **over})


def test_page_key_ignores_the_version_segment() -> None:
    assert ex.page_key("docs/1.4/sql/x.md") == ex.page_key("docs/2.0/sql/x.md") == "docs/sql/x.md"
    assert ex.page_key("docs/1.4/a.md") != ex.page_key("docs/1.4/b.md")


def test_t1_uses_stable_unused_pages_and_is_deterministic() -> None:
    banned = {"docs/stable/p0.md", "docs/stable/p1.md"}
    a, pages = ex.plan_t1(_pool(), _cfg(T1=3), banned)
    b, _ = ex.plan_t1(_pool(), _cfg(T1=3), banned)
    assert [i.spec.item_id for i in a] == ["X-T1-01", "X-T1-02", "X-T1-03"]
    assert [i.spec.passage_ids for i in a] == [i.spec.passage_ids for i in b]
    assert not pages & banned
    assert all(i.spec.change_id == NO_CHANGE and i.spec.common_prompt == "v1" for i in a)
    # version-specific pages are never chosen as stable controls
    assert all("stable" in i.passages[0].source_path for i in a)


def test_t1_is_capped_by_the_available_pages() -> None:
    items, _ = ex.plan_t1(_pool(stable_pages=2), _cfg(T1=10), set())
    assert len(items) == 2


def test_t4_pairs_two_different_pages_of_one_directory() -> None:
    items, taken = ex.plan_t4(_pool(), _cfg(T4=5), set())
    assert items
    for it in items:
        pages = {ex.page_key(p.source_path) for p in it.passages}
        assert len(pages) == 2
        assert len({p.version for p in it.passages}) == 1
        assert len({pg.rsplit("/", 1)[0] for pg in pages}) == 1
    assert len(taken) == 2 * len(items)  # no page is reused across items


def test_t4_skips_banned_pages() -> None:
    banned = {f"docs/dir{k}/q0.md" for k in range(4)} | {f"docs/stable/p{i}.md" for i in range(6)}
    items, _ = ex.plan_t4(_pool(), _cfg(T4=5), banned)
    assert items == []  # every directory is left with one usable page


def test_independence_rules() -> None:
    existing = [("1.4", ex.tokens("How do I create a map from two lists in DuckDB"))]
    spans = {"gold evidence text"}
    near = {"target_version": "1.4", "question": "How do I create a map from two lists?"}
    other_version = {**near, "target_version": "2.0"}
    unrelated = {"target_version": "1.4", "question": "Which setting limits memory?"}
    shared = {**unrelated, "evidence_spans": [{"text": "gold evidence text"}]}
    assert ex.independence_problems(near, existing, spans) == ["duplicate_of_existing"]
    assert ex.independence_problems(other_version, existing, spans) == []
    assert ex.independence_problems(unrelated, existing, spans) == []
    assert ex.independence_problems(shared, existing, spans) == ["shares_evidence_with_existing"]


def test_placeholder_record_has_what_the_payload_reads() -> None:
    rec = ex._placeholder("1.5")
    assert (rec.change_id, rec.version, rec.sources, rec.probe_ids) == (NO_CHANGE, "1.5", (), ())
    assert rec.feature and rec.before and rec.after and rec.previous_version


def test_committed_extension_config_loads() -> None:
    root = Path(__file__).resolve().parents[2]
    cfg = ex.load_extension_settings(root / ex.EXT_CONFIG)
    assert cfg.T1 > 0 and cfg.salt


# --- commands: existing-item loading and the freeze gate --------------------------------------


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def _args(root: Path) -> argparse.Namespace:
    return argparse.Namespace(root=root)


def test_existing_resolves_pages_of_owner_edited_spans(tmp_path: Path) -> None:
    for v in VERSIONS:
        _write(tmp_path / "data/build/chunks" / f"{v}.jsonl", [_chunk(v, "sql/a", 0, LONG)])
    cid = f"c-{VERSIONS[0]}-sql_a-0"
    _write(
        tmp_path / "benchmark/splits/test.jsonl",
        [
            {
                "target_version": "1.2",
                "question": "q one",
                "evidence_spans": [
                    {"passage_id": f"chunk:{cid}", "text": "edited span"},  # no source_path
                    {"passage_id": "x", "text": "t", "source_path": "docs/1.2/sql/b.md"},
                ],
            }
        ],
    )
    questions, spans, pages = cmd._existing(tmp_path)
    assert pages == {"docs/sql/a.md", "docs/sql/b.md"}
    assert spans == {"edited span", "t"}
    assert questions[0][0] == "1.2"


def _candidate(i: int, question: str = "A fresh question?") -> dict[str, Any]:
    return {
        "draft_id": f"dq-{i}",
        "item_id": f"X-T1-{i:02d}",
        "type": "T1",
        "target_version": "1.4",
        "question": question,
        "evidence_spans": [{"passage_id": "p", "text": f"span {i}"}],
    }


def _record(i: int, decision: str | None) -> dict[str, Any]:
    return {
        "draft_id": f"dq-{i}",
        "item_id": f"X-T1-{i:02d}",
        "decision": decision,
        "reason_codes": ["R1"] if decision == "reject" else [],
        "comment": "",
        "edits": [],
        "reviewer": "owner" if decision else None,
        "review_batch": 1,
    }


def _stage(root: Path, decisions: list[str | None]) -> None:
    cands = [_candidate(i) for i in range(len(decisions))]
    _write(root / ex.EXT_DRAFTS, cands)
    _write(
        root / ex.EXT_CANDIDATES,
        [{"draft_id": c["draft_id"], "item_id": c["item_id"]} for c in cands],
    )
    _write(root / ex.EXT_REVIEW_RECORDS, [_record(i, dec) for i, dec in enumerate(decisions)])


def test_freeze_refuses_while_any_candidate_is_undecided(tmp_path: Path) -> None:
    _stage(tmp_path, ["accept", None])
    assert cmd._cmd_freeze(_args(tmp_path), Settings()) == 2
    assert not (tmp_path / ex.EXT_SPLIT).exists()


def test_freeze_refuses_without_any_review_records(tmp_path: Path) -> None:
    _stage(tmp_path, ["accept"])
    (tmp_path / ex.EXT_REVIEW_RECORDS).unlink()
    assert cmd._cmd_freeze(_args(tmp_path), Settings()) == 2


def test_freeze_writes_only_accepted_items_as_v2(tmp_path: Path) -> None:
    _stage(tmp_path, ["accept", "reject", "accept"])
    assert cmd._cmd_freeze(_args(tmp_path), Settings()) == 0
    kept = [json.loads(ln) for ln in (tmp_path / ex.EXT_SPLIT).read_text("utf-8").splitlines()]
    assert [x["draft_id"] for x in kept] == ["dq-0", "dq-2"]
    assert all(x["verification_level"] == "V2" and x["human_verified"] for x in kept)
    manifest = json.loads((tmp_path / ex.EXT_MANIFEST).read_text("utf-8"))
    assert manifest["items"] == 2


def test_freeze_refuses_an_item_that_duplicates_an_existing_one(tmp_path: Path) -> None:
    _stage(tmp_path, ["accept"])
    _write(
        tmp_path / "benchmark/splits/test.jsonl",
        [{"target_version": "1.4", "question": "A fresh question?", "evidence_spans": []}],
    )
    assert cmd._cmd_freeze(_args(tmp_path), Settings()) == 1
    assert not (tmp_path / ex.EXT_SPLIT).exists()


def test_no_command_records_a_decision() -> None:
    """Only import-review writes review records, and only from the owner's sheet."""
    source = Path(cmd.__file__).read_text("utf-8")
    assert source.count("EXT_REVIEW_RECORDS") >= 1
    assert '"decision": "accept' not in source
    assert "reviewer = " not in source


@pytest.mark.parametrize("a,b,expected", [(set(), {"x"}, 0.0), ({"a", "b"}, {"a", "b"}, 1.0)])
def test_jaccard_edges(a: set[str], b: set[str], expected: float) -> None:
    assert ex.jaccard(a, b) == expected


def test_eval_items_ext_needs_the_freeze_manifest(tmp_path: Path) -> None:
    from version_aware_rag.retrieval.commands import RESULTS, RESULTS_EXT, eval_items

    assert RESULTS_EXT != RESULTS  # extension results never overwrite the test-split results
    with pytest.raises(FileNotFoundError, match="not frozen"):
        eval_items(tmp_path, "ext")
    _write(tmp_path / ex.EXT_SPLIT, [{"draft_id": "dq-1"}])
    (tmp_path / ex.EXT_MANIFEST).write_text("{}", encoding="utf-8")
    items, label = eval_items(tmp_path, "ext")
    assert [x["draft_id"] for x in items] == ["dq-1"]
    assert "ext" in label


def _entry(target: object, status: str = "ok") -> dict[str, Any]:
    body = json.dumps({"question": "q", "target_version": target})
    return {"status": status, "response_text": f"```json\n{body}\n```", "request_sha256": "h"}


def test_numeric_target_version_is_normalised_on_a_copy() -> None:
    original = [_entry(1.4), _entry("1.3"), _entry(2.0)]
    snapshot = json.dumps(original)
    out, changed = ex.normalise_target_versions(original)
    assert changed == 2  # 1.4 and 2.0; the string "1.3" is already right
    assert json.dumps(original) == snapshot  # the cache entries are not modified
    versions = [json.loads(e["response_text"].strip("`json\n"))["target_version"] for e in out]
    assert versions == ["1.4", "1.3", "2.0"]


def test_only_corpus_versions_are_normalised() -> None:
    out, changed = ex.normalise_target_versions(
        [_entry(1.6), _entry(3), _entry(None), _entry(1.4, "error")]
    )
    assert changed == 0
    assert out[0] == _entry(1.6)  # a number that is not a corpus version still fails validation


def test_screen_needs_a_build_first(tmp_path: Path) -> None:
    assert cmd._cmd_screen(_args(tmp_path), Settings()) == 2
