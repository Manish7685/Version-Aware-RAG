"""Benchmark extension: more candidate items, separate from the frozen pilot splits.

The pilot (52 reviewed items, dev 15 / test 25) stays frozen. The extension drafts further V0
candidates with the same drafting machinery (permitted passages only, fail-closed privacy audit,
shared quota ledger, v1 prompts) and writes everything to separate files, so no pilot file, hash
or split is touched. Nothing here marks an item as reviewed: items stay V0 drafts until the owner
records a decision in the extension review sheet, and ``freeze`` refuses until every candidate has
one.

Planned item types (no new change inventory entries):

- **T1 stable:** a documentation chunk that is identical in all five versions, from a page the
  pilot never showed the model.
- **T3 change-introduced:** one further question per pilot-candidate change, with at least one
  passage the pilot did not use.
- **T4 multi-hop:** two chunks from different pages of one directory in one version, pages unused
  by the pilot.
- **T5 unanswerable:** the (change, earlier version) targets the pilot did not draft.

Independence checks, applied when the drafts are built: an extension question that nearly
duplicates an existing one for the same target version, or that cites gold evidence text an
existing item already cites, is rejected with a reason code.
"""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from version_aware_rag.benchmark import drafting as d
from version_aware_rag.benchmark.inventory import NO_CHANGE, ChangeRecord

EXT_CONFIG = Path("configs/extension.toml")
EXT_CACHE = Path("benchmark/drafts/ext_cache.jsonl")  # git-ignored, like the pilot cache
EXT_DRAFTS = Path("benchmark/drafts/ext_drafts_v0.jsonl")
EXT_V1_RESULTS = Path("benchmark/drafts/ext_v1_results.jsonl")
EXT_CANDIDATES = Path("benchmark/drafts/ext_candidates.jsonl")
EXT_REVIEW_SHEET = Path("benchmark/review/ext_review_sheet.csv")
EXT_REVIEW_RECORDS = Path("benchmark/review/ext_review_records.jsonl")
EXT_SPLIT = Path("benchmark/splits/ext.jsonl")
EXT_MANIFEST = Path("benchmark/splits/ext_manifest.json")
ID_PREFIX = "X-"
DUPLICATE_THRESHOLD = 0.6  # token Jaccard against an existing question, same target version

_VERSION_SEGMENT = re.compile(r"/\d+\.\d+/")
_WORDS = re.compile(r"[a-z0-9_]+")


class ExtensionSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    T1: int = Field(ge=0)
    T3: int = Field(ge=0)
    T4: int = Field(ge=0)
    T5: int = Field(ge=0)
    salt: str = Field(min_length=1)
    min_chunk_chars: int = Field(gt=0)
    t4_max_chunk_chars: int = Field(gt=0)
    t3_pages: int = Field(default=4, gt=1)


def load_extension_settings(path: Path) -> ExtensionSettings:
    return ExtensionSettings.model_validate(
        tomllib.loads(path.read_text(encoding="utf-8"))["extension"]
    )


def page_key(source_path: str) -> str:
    """A page identified across versions: ``docs/1.4/sql/x.md`` and ``docs/2.0/sql/x.md`` match."""
    return _VERSION_SEGMENT.sub("/", source_path, count=1)


def _rank(salt: str, *parts: str) -> str:
    return hashlib.sha256(":".join((salt, *parts)).encode("utf-8")).hexdigest()


def tokens(text: str | None) -> set[str]:
    return set(_WORDS.findall((text or "").lower()))


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _placeholder(target: str) -> ChangeRecord:
    version: Any = target  # a corpus version; model_construct does not validate it
    """Stand-in record for a page-driven item. The T1 and T4 templates never read it; it only
    satisfies the payload builder, so it is built without validation and never persisted."""
    return ChangeRecord.model_construct(
        change_id=NO_CHANGE,
        version=version,
        previous_version="ref",
        feature="(none: page-driven item)",
        before="(none)",
        after="(none)",
        sources=(),
        probe_ids=(),
        runtime_evidence="none",
        canonical_observations="pending",
        status="pilot_candidate",
        status_reason="page-driven control item",
        owner_review="pending",
    )


def used_passages(plan: Sequence[d.PlannedItem]) -> tuple[set[str], set[str]]:
    """(passage ids, page keys) the pilot showed the model."""
    ids = {p.passage_id for item in plan for p in item.passages}
    pages = {page_key(p.source_path) for item in plan for p in item.passages}
    return ids, pages


def _spec(
    kind: Literal["T1", "T3", "T4", "T5"],
    n: int,
    record: ChangeRecord,
    target: str,
    versions: Sequence[str],
    passages: Sequence[d.Passage],
    boundary: str,
) -> d.PlannedItem:
    spec = d.ItemSpec(
        item_id=f"{ID_PREFIX}{kind}-{n:02d}",
        type=kind,
        target_version=target,
        version_set=tuple(versions),
        change_id=record.change_id,
        boundary=boundary,
        passage_ids=tuple(p.passage_id for p in passages),
        restricted_refs=d._restricted_refs(record) if record.sources else (),
        probe_ids=record.probe_ids,
        common_prompt="v1",
        type_prompt="v1",  # T5 needs the v1 template (no gold span); T1/T3/T4 have no v1 file
    )
    return d.PlannedItem(spec, list(passages), record)


def _by_page(
    pool: d.PassagePool, version: str, lo: int, hi: int, banned: set[str]
) -> dict[str, list[dict[str, Any]]]:
    pages: dict[str, list[dict[str, Any]]] = {}
    for c in pool.chunks[version]:
        if lo <= len(c["content"]) <= hi and page_key(c["source_path"]) not in banned:
            pages.setdefault(page_key(c["source_path"]), []).append(c)
    return pages


def plan_t1(
    pool: d.PassagePool, cfg: ExtensionSettings, banned: set[str]
) -> tuple[list[d.PlannedItem], set[str]]:
    """Stable controls: one chunk per unused page whose content is identical in every version."""
    per_version = [
        {
            c["content"]: c
            for c in pool.chunks[v]
            if cfg.min_chunk_chars <= len(c["content"]) <= pool.max_chars
        }
        for v in d.CORPUS_VERSIONS
    ]
    common = set.intersection(*(set(m) for m in per_version))
    pages: dict[str, str] = {}
    for content in sorted(common, key=lambda c: per_version[0][c]["chunk_id"]):
        key = page_key(per_version[0][content]["source_path"])
        if key not in banned:
            pages.setdefault(key, content)
    chosen = sorted(pages, key=lambda k: _rank(cfg.salt, "T1", k))[: cfg.T1]
    items = []
    for n, key in enumerate(chosen, 1):
        target = d.CORPUS_VERSIONS[n % len(d.CORPUS_VERSIONS)]
        passage = pool.chunk_with_content(target, pages[key])
        items.append(
            _spec("T1", n, _placeholder(target), target, d.CORPUS_VERSIONS, [passage], NO_CHANGE)
        )
    return items, set(chosen)


def plan_t4(
    pool: d.PassagePool, cfg: ExtensionSettings, banned: set[str]
) -> tuple[list[d.PlannedItem], set[str]]:
    """Multi-hop: two different unused pages of one directory in one version, one chunk each."""
    items: list[d.PlannedItem] = []
    taken: set[str] = set()
    cursor = dict.fromkeys(d.CORPUS_VERSIONS, 0)
    for i in range(cfg.T4):
        version = d.CORPUS_VERSIONS[i % len(d.CORPUS_VERSIONS)]
        pages = _by_page(pool, version, cfg.min_chunk_chars, cfg.t4_max_chunk_chars, banned | taken)
        by_dir: dict[str, list[str]] = {}
        for key in pages:
            by_dir.setdefault(key.rsplit("/", 1)[0], []).append(key)
        dirs = sorted(
            (k for k, v in by_dir.items() if len(v) >= 2),
            key=lambda k: _rank(cfg.salt, "T4", version, k),
        )
        if cursor[version] >= len(dirs):
            continue
        directory = dirs[cursor[version]]
        cursor[version] += 1
        two = sorted(by_dir[directory], key=lambda k: _rank(cfg.salt, "T4p", version, k))[:2]
        passages = [d._chunk_passage(pages[k][0]) for k in two]
        taken.update(two)
        items.append(
            _spec(
                "T4",
                len(items) + 1,
                _placeholder(version),
                version,
                (version,),
                passages,
                NO_CHANGE,
            )
        )
    return items, taken


def _t5_targets(
    pilots: Sequence[ChangeRecord], hints: dict[str, d.ChangeHints]
) -> list[tuple[ChangeRecord, str]]:
    """Every (introduced-later change, earlier version) target, nearest version first (the order
    the pilot plan walks: depth 1 for every change, then depth 2, and so on)."""
    t5 = [
        r
        for r in pilots
        if hints[r.change_id].t5 == "before" and "T5" not in hints[r.change_id].exclude_types
    ]
    out: list[tuple[ChangeRecord, str]] = []
    for depth in range(1, len(d.CORPUS_VERSIONS)):
        for r in t5:
            i = d.CORPUS_VERSIONS.index(r.version) - depth
            if i >= 0:
                out.append((r, d.CORPUS_VERSIONS[i]))
    return out


def build_extension_plan(
    records: Sequence[ChangeRecord],
    base: d.DraftingConfig,
    pool: d.PassagePool,
    cfg: ExtensionSettings,
    pilot_plan: Sequence[d.PlannedItem],
    existing_span_pages: Iterable[str] = (),
) -> list[d.PlannedItem]:
    """The deterministic extension plan. ``pilot_plan`` is the pilot's own plan (its passages are
    the material already used); ``existing_span_pages`` adds pages cited by frozen items."""
    used_ids, used_pages = used_passages(pilot_plan)
    banned = used_pages | set(existing_span_pages)
    pilots = sorted(
        (r for r in records if r.status == "pilot_candidate"),
        key=lambda r: (d.CORPUS_VERSIONS.index(r.version), r.change_id),
    )
    hints = base.changes
    items: list[d.PlannedItem] = []

    t1, t1_pages = plan_t1(pool, cfg, banned)
    t4, _ = plan_t4(pool, cfg, banned | t1_pages)
    items += t1 + t4

    # T3: one further question per change; at least one passage the pilot never used.
    n3 = 0
    for r in pilots:
        if n3 >= cfg.T3:
            break
        if "T3" in hints[r.change_id].exclude_types:
            continue
        passages = d._dedupe(
            d.page_diverse_passages(r, hints[r.change_id].keywords, pool, cfg.t3_pages)
        )
        extra = [
            p
            for p in pool.keyword(r.version, hints[r.change_id].keywords)
            if p.passage_id not in used_ids
        ]
        passages = d._dedupe(passages + extra)
        if not any(p.passage_id not in used_ids for p in passages):
            continue
        n3 += 1
        items.append(
            _spec(
                "T3", n3, r, r.version, (r.version,), passages, f"{r.previous_version}->{r.version}"
            )
        )

    # T5: targets the pilot did not draft (it took the first ``plan.T5`` of depths 1 and 2).
    targets = _t5_targets(pilots, hints)
    pilot_n = base.plan.T5
    pilot_depth12 = [
        t
        for t in targets
        if d.CORPUS_VERSIONS.index(t[0].version) - d.CORPUS_VERSIONS.index(t[1]) <= 2
    ]
    drafted = set((r.change_id, v) for r, v in pilot_depth12[:pilot_n])
    n5 = 0
    for r, absent_at in targets:
        if n5 >= cfg.T5:
            break
        if (r.change_id, absent_at) in drafted:
            continue
        passages = d._dedupe(pool.cited(r) + pool.keyword(r.version, hints[r.change_id].keywords))
        n5 += 1
        items.append(
            _spec(
                "T5", n5, r, absent_at, (absent_at,), passages, f"{r.previous_version}->{r.version}"
            )
        )
    return items


def normalise_target_versions(
    entries: Sequence[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    """Copies of the cached entries in which a JSON-number ``target_version`` (``1.4``) is written
    as the string (``"1.4"``) the prompt asked for. The value is unchanged and only the JSON type
    differs; it applies only when the number's text is exactly a corpus version, so anything else
    still fails the shared validator. The cache itself is never modified. Returns the entries and
    how many were normalised."""
    out: list[dict[str, Any]] = []
    changed = 0
    for entry in entries:
        text = entry.get("response_text")
        if entry.get("status") == "ok" and isinstance(text, str):
            try:
                data = json.loads(text[text.index("{") : text.rindex("}") + 1])
            except ValueError:
                data = None
            value = data.get("target_version") if isinstance(data, dict) else None
            if isinstance(value, float) and str(value) in d.CORPUS_VERSIONS:
                data["target_version"] = str(value)
                entry = {**entry, "response_text": json.dumps(data, ensure_ascii=False)}
                changed += 1
        out.append(entry)
    return out, changed


def independence_problems(
    draft: dict[str, Any],
    existing_questions: Sequence[tuple[str, set[str]]],
    existing_spans: set[str],
) -> list[str]:
    """Reason codes that make an extension draft depend on existing items (empty: independent).
    ``existing_questions`` is (target version, question tokens) of every existing item."""
    reasons = []
    toks = tokens(draft.get("question"))
    if any(
        v == draft["target_version"] and jaccard(toks, other) >= DUPLICATE_THRESHOLD
        for v, other in existing_questions
    ):
        reasons.append("duplicate_of_existing")
    if any(sp["text"] in existing_spans for sp in draft.get("evidence_spans", [])):
        reasons.append("shares_evidence_with_existing")
    return reasons
