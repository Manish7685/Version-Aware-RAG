"""``vrag benchmark ext plan | run | build | import-review | freeze``.

The benchmark extension: further V0 candidates, kept apart from the frozen pilot splits (see
``extension.py``). Same safety path as ``benchmark draft``: permitted passages only, fail-closed
privacy audit before every request, the shared Gemini quota ledger.

- ``plan``: offline; plans and audits every payload, sends and writes nothing.
- ``run``: sends the uncached audited payloads to Gemini within the budget, then builds.
- ``build``: offline; drafts from the cache, independence checks against the existing items, V1
  checks, and the review sheet for the owner.
- ``import-review``: validates the owner's filled sheet; nothing is written on any problem.
- ``freeze``: refuses until every candidate has an owner decision, then writes the ``ext`` split.

Nothing here records a review decision; only the owner's sheet does.
Exit codes: **0** done; **1** a check failed; **2** an input is missing or the run must resume.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from version_aware_rag.benchmark import drafting as d
from version_aware_rag.benchmark import extension as ex
from version_aware_rag.benchmark import pilot as p
from version_aware_rag.benchmark import split as sp
from version_aware_rag.benchmark.draft_commands import _Context, load_context
from version_aware_rag.benchmark.gemini import FatalError, GeminiClient, GenerationConfig
from version_aware_rag.benchmark.quota import (
    ProcessLock,
    QuotaError,
    QuotaLedger,
    QuotaLimits,
    estimate_input_tokens,
)
from version_aware_rag.corpus.config import load_chunking_config, load_config
from version_aware_rag.corpus.manifest import load_manifest
from version_aware_rag.evidence.verify import build_source_index
from version_aware_rag.probes.pins import DEFAULT_PATH as PROBES_PATH
from version_aware_rag.probes.pins import load_pins
from version_aware_rag.settings import Settings

SPLITS = Path("benchmark/splits")
SCREEN_REPORT = Path("benchmark/review/proposed/ext_screen_report.md")


def add_extension_commands(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    ext = actions.add_parser("ext", help="Benchmark extension, separate from the pilot splits.")
    sub = ext.add_subparsers(dest="ext_command", required=True, metavar="ACTION")
    for name, handler, text in (
        ("plan", _cmd_plan, "Plan and audit every payload (offline; sends nothing)."),
        ("run", _cmd_run, "Send uncached audited payloads to Gemini, then build."),
        ("build", _cmd_build, "Drafts, independence and V1 checks, review sheet (offline)."),
        (
            "screen",
            _cmd_screen,
            "Advisory T4/T5 screen of the review candidates (decides nothing).",
        ),
        ("import-review", _cmd_import, "Validate the owner's filled review sheet and store it."),
        ("freeze", _cmd_freeze, "Write the ext split (refuses until every candidate is decided)."),
    ):
        c = sub.add_parser(name, help=text)
        c.add_argument("--root", type=Path, default=Path(), help="Repository root.")
        if name == "import-review":
            c.add_argument("--sheet", type=Path, default=ex.EXT_REVIEW_SHEET)
        c.set_defaults(handler=handler)


# --- shared inputs ----------------------------------------------------------------------------


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(ln) for ln in path.read_text("utf-8").splitlines() if ln.strip()]


def _existing(root: Path) -> tuple[list[tuple[str, set[str]]], set[str], set[str]]:
    """(target version, question tokens), gold span texts and page keys of every existing item:
    the frozen dev and test items and the pilot's accepted V0 drafts."""
    items: list[dict[str, Any]] = []
    for name in ("dev", "test"):
        path = root / SPLITS / f"{name}.jsonl"
        if path.is_file():
            items += _jsonl(path)
    pilot = root / d.DRAFTS_PATH
    if pilot.is_file():
        items += [x for x in _jsonl(pilot) if x.get("status") == "draft"]
    questions = [(x["target_version"], ex.tokens(x.get("question"))) for x in items]
    spans = {sp_["text"] for x in items for sp_ in x.get("evidence_spans", [])}
    chunk_pages: dict[str, str] | None = None
    pages: set[str] = set()
    for x in items:
        for sp_ in x.get("evidence_spans", []):
            source = sp_.get("source_path")
            if not source:  # an owner-edited span keeps only its passage id: resolve the page
                if chunk_pages is None:
                    chunk_pages = _chunk_pages(root)
                source = chunk_pages.get(str(sp_["passage_id"]).removeprefix("chunk:"))
            if source:
                pages.add(ex.page_key(source))
    return questions, spans, pages


def _chunk_pages(root: Path) -> dict[str, str]:
    """chunk id -> source path, for the permitted chunks of every version."""
    return {
        c["chunk_id"]: c["source_path"]
        for chunks in d.load_permitted_chunks(root / "data/build/chunks").values()
        for c in chunks
    }


def _load(root: Path) -> tuple[_Context, ex.ExtensionSettings]:
    cfg = ex.load_extension_settings(root / ex.EXT_CONFIG)
    _, _, pages = _existing(root)

    def builder(records: Any, config: d.DraftingConfig, pool: d.PassagePool) -> Any:
        return ex.build_extension_plan(
            records, config, pool, cfg, d.build_plan(records, config, pool), pages
        )

    return load_context(root, Path("configs/drafting.toml"), builder), cfg


def _guard(args: argparse.Namespace) -> tuple[_Context, ex.ExtensionSettings] | int:
    try:
        return _load(args.root)
    except d.DraftingError as exc:
        print(f"RESULT: FAILED ({exc})")
        return 1 if "sha256" in str(exc) else 2
    except (OSError, ValueError, KeyError) as exc:
        print(f"RESULT: INCOMPLETE (inputs cannot be loaded: {type(exc).__name__})")
        return 2


# --- plan / run -------------------------------------------------------------------------------


def _print_plan(ctx: _Context, payloads: list[d.Payload]) -> int:
    per_type: Counter[str] = Counter(x.item.spec.type for x in payloads)
    print("planned requests: " + ", ".join(f"{t} {per_type[t]}" for t in d.TYPES if per_type[t]))
    print(f"passages dropped by the privacy audit: {sum(x.dropped_passages for x in payloads)}")
    blocked = [x for x in payloads if x.blocked]
    for x in blocked:
        print(f"BLOCKED {x.item.spec.item_id}: {'; '.join(x.blocked)}")
    return len(blocked)


def _pending(ctx: _Context, payloads: list[d.Payload], root: Path) -> list[d.Payload]:
    done = {
        e["request_sha256"] for e in d.load_cache(root / ex.EXT_CACHE) if e.get("status") == "ok"
    }
    return [
        x
        for x in payloads
        if not x.blocked and d.request_sha256(ctx.generation(), x.prompt) not in done
    ]


def _cmd_plan(args: argparse.Namespace, settings: Settings) -> int:
    got = _guard(args)
    if isinstance(got, int):
        return got
    ctx, _ = got
    payloads = [d.build_payload(i, ctx.prompts, ctx.corpus, None) for i in ctx.plan]
    blocked = _print_plan(ctx, payloads)
    pending = _pending(ctx, payloads, args.root)
    toks = [estimate_input_tokens(x.prompt) for x in pending]
    lim = ctx.config.limits
    print(f"cached: {len(payloads) - len(pending)}; to send: {len(pending)}")
    if pending:
        print(f"estimated input tokens: {sum(toks)} (max {max(toks)} per request)")
        print(f"limits: {lim.requests_per_minute} RPM, {lim.requests_per_day} requests per 24 h")
    if blocked:
        print(f"RESULT: FAILED ({blocked} payloads blocked by the privacy audit)")
        return 1
    print(f"RESULT: PASSED ({len(payloads)} payloads audited; nothing sent)")
    return 0


def _cmd_run(args: argparse.Namespace, settings: Settings) -> int:
    got = _guard(args)
    if isinstance(got, int):
        return got
    ctx, _ = got
    key = settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else ""
    if not key:
        print("RESULT: INCOMPLETE (no key: set VRAG_GEMINI_API_KEY)")
        return 2
    payloads = [d.build_payload(i, ctx.prompts, ctx.corpus, key) for i in ctx.plan]
    if _print_plan(ctx, payloads):
        print("RESULT: FAILED (payloads blocked by the privacy audit; nothing sent)")
        return 1
    m = ctx.config.model
    try:
        client = GeminiClient(key, GenerationConfig(m.id, m.temperature, m.max_output_tokens))
    except FatalError as exc:
        print(f"RESULT: INCOMPLETE ({exc})")
        return 2
    lim = ctx.config.limits
    quota = QuotaLimits(lim.requests_per_minute, lim.input_tokens_per_minute, lim.requests_per_day)
    try:
        with ProcessLock(args.root / d.QUOTA_LOCK_PATH) as lock:
            ledger = QuotaLedger(args.root / d.QUOTA_LEDGER_PATH, quota, heartbeat=lock.refresh)
            result = d.run_drafting(
                payloads,
                client,
                ctx.generation(),
                ctx.prompts,
                args.root / ex.EXT_CACHE,
                lim,
                ctx.corpus,
                key,
                ledger=ledger,
            )
    except QuotaError as exc:
        print(f"RESULT: FAILED ({exc})")
        return 1
    print(
        f"requests sent {result.sent}, cached {result.cached}, "
        f"errors {result.errors}, blocked {result.blocked}"
    )
    _build(args.root, ctx)
    if result.stopped and result.stopped.startswith("stopped:"):
        print(f"RESULT: FAILED ({result.stopped})")
        return 1
    if result.stopped:
        print(f"RESULT: INCOMPLETE ({result.stopped})")
        return 2
    print("RESULT: DONE (every planned request is cached)")
    return 0


# --- build ------------------------------------------------------------------------------------


def _lookup(root: Path) -> p.CorpusLookup:
    cfg, _ = load_config(root / "configs/corpus.toml")
    ch, _ = load_chunking_config(root / "configs/chunking.toml")
    man, _ = load_manifest(root / cfg.paths.manifest)
    if man is None:
        raise d.DraftingError("corpus manifest cannot be loaded")
    pins = load_pins(root / PROBES_PATH)
    return p.CorpusLookup(
        p.load_chunks(root / "data/build/chunks", d.CORPUS_VERSIONS),
        build_source_index(root, cfg, ch, man),
        {pkg.applies_to_doc_version: pkg.version for pkg in pins.packages},
    )


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        "".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rows).encode()
    )


def _records(root: Path) -> list[dict[str, Any]]:
    path = root / ex.EXT_REVIEW_RECORDS
    return _jsonl(path) if path.is_file() else []


def _build(root: Path, ctx: _Context) -> list[dict[str, Any]]:
    cache, normalised = ex.normalise_target_versions(d.load_cache(root / ex.EXT_CACHE))
    if normalised:
        print(f"normalised {normalised} numeric target_version values to strings (value unchanged)")
    drafts = d.build_drafts(
        ctx.plan,
        cache,
        ctx.answer_types,
        ctx.generation(),
        ctx.prompts,
        ctx.corpus,
    )
    questions, spans, _ = _existing(root)
    rows = [x.model_dump(mode="json") for x in sorted(drafts, key=lambda x: x.item_id)]
    for row in rows:
        if row["status"] == "draft":
            extra = ex.independence_problems(row, questions, spans)
            if extra:
                row["status"] = "rejected"
                row["rejection_reasons"] = sorted({*row["rejection_reasons"], *extra})
    _write_jsonl(root / ex.EXT_DRAFTS, rows)
    ctx_records = {r.change_id: r for r in ctx.records}
    v1 = p.v1_check(rows, _lookup(root), ctx_records, _observed(root))
    _write_jsonl(root / ex.EXT_V1_RESULTS, [r.as_dict() for _, r in sorted(v1.items())])
    candidates = [x for x in rows if x["draft_id"] in v1 and v1[x["draft_id"]].status != "fail"]
    _write_jsonl(
        root / ex.EXT_CANDIDATES,
        [{"draft_id": x["draft_id"], "item_id": x["item_id"]} for x in candidates],
    )
    n = p.export_review_sheet(candidates, v1, _records(root), root / ex.EXT_REVIEW_SHEET)
    status = Counter(x["status"] for x in rows)
    reasons = Counter(r for x in rows for r in x["rejection_reasons"])
    by_type = Counter(x["type"] for x in candidates)
    print(f"drafts: {len(rows)} (draft {status['draft']}, rejected {status['rejected']})")
    print(
        "rejection reasons: "
        + (", ".join(f"{k} {v}" for k, v in sorted(reasons.items())) or "none")
    )
    print(
        "V1 results: "
        + ", ".join(f"{k} {v}" for k, v in sorted(Counter(r.status for r in v1.values()).items()))
    )
    print(
        "review candidates per type: "
        + ", ".join(f"{t} {by_type[t]}" for t in d.TYPES if by_type[t])
    )
    print(f"wrote {ex.EXT_REVIEW_SHEET.as_posix()} with {n} items")
    return candidates


def _observed(root: Path) -> set[str]:
    path = root / "data/evidence/runtime_observations.jsonl"
    return {x.get("probe_id", "") for x in _jsonl(path)} if path.is_file() else set()


def _cmd_build(args: argparse.Namespace, settings: Settings) -> int:
    got = _guard(args)
    if isinstance(got, int):
        return got
    _build(args.root, got[0])
    print("RESULT: DONE (V0 drafts awaiting owner review; none human-verified or gold)")
    return 0


# --- review import and freeze -----------------------------------------------------------------


def _candidates(root: Path) -> list[dict[str, Any]]:
    ids = {x["draft_id"] for x in _jsonl(root / ex.EXT_CANDIDATES)}
    return [x for x in _jsonl(root / ex.EXT_DRAFTS) if x["draft_id"] in ids]


def _cmd_screen(args: argparse.Namespace, settings: Settings) -> int:
    from version_aware_rag.benchmark import screen as sc
    from version_aware_rag.retrieval.commands import corpus_from

    try:
        cands = _candidates(args.root)
        corpus = corpus_from(args.root)
    except (OSError, ValueError) as exc:
        print(f"RESULT: INCOMPLETE ({type(exc).__name__}; run ext build first)")
        return 2
    results = [sc.screen_item(x, corpus) for x in cands if x["type"] in ("T4", "T5")]
    out = args.root / SCREEN_REPORT
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(sc.render(results, "extension review set"), encoding="utf-8", newline="\n")
    flagged = [r for r in results if r.flags]
    for r in flagged:
        print(f"  FLAG {r.item_id}: {'; '.join(r.flags)}")
    print(f"RESULT: DONE ({len(flagged)} of {len(results)} T4/T5 candidates flagged; advisory)")
    return 0


def _cmd_import(args: argparse.Namespace, settings: Settings) -> int:
    try:
        cands = _candidates(args.root)
        ctx = load_context(args.root, Path("configs/drafting.toml"), lambda *_: [])
        lookup = _lookup(args.root)
    except (OSError, d.DraftingError, ValueError) as exc:
        print(f"RESULT: INCOMPLETE (inputs cannot be loaded: {type(exc).__name__}; run ext build)")
        return 2
    records, problems = p.import_review_sheet(
        args.root / args.sheet, cands, lookup, ctx.answer_types
    )
    if problems:
        for prob in problems[:40]:
            print(f"INVALID {prob}")
        print(f"RESULT: FAILED ({len(problems)} problems; nothing written)")
        return 1
    _write_jsonl(args.root / ex.EXT_REVIEW_RECORDS, records)
    decided = Counter(r["decision"] or "undecided" for r in records)
    print("decisions: " + ", ".join(f"{k} {v}" for k, v in sorted(decided.items())))
    print(f"RESULT: DONE (stored {len(records)} records in {ex.EXT_REVIEW_RECORDS.as_posix()})")
    return 0


def _cmd_freeze(args: argparse.Namespace, settings: Settings) -> int:
    try:
        cands = _candidates(args.root)
    except OSError as exc:
        print(f"RESULT: INCOMPLETE ({type(exc).__name__}; run ext build)")
        return 2
    records = _records(args.root)
    problems = sp.freeze_preconditions(records, {x["draft_id"] for x in cands})
    if problems:
        print(
            f"RESULT: NOT FROZEN (review incomplete: {len(problems)} problems; "
            "run ext import-review)"
        )
        return 2
    by = {r["draft_id"]: r for r in records}
    items = [sp.apply_edits(x, by[x["draft_id"]]) for x in cands]
    kept = [x for x in items if x["review"]["decision"] != "reject"]
    questions, spans, _ = _existing(args.root)
    bad = [(x["item_id"], r) for x in kept for r in ex.independence_problems(x, questions, spans)]
    if bad:
        for item_id, reason in bad:
            print(f"NOT INDEPENDENT {item_id}: {reason}")
        print("RESULT: NOT FROZEN (an accepted item depends on an existing one)")
        return 1
    out = args.root / ex.EXT_SPLIT
    _write_jsonl(out, sorted(kept, key=lambda x: x["draft_id"]))
    manifest = sp.test_manifest(kept)
    sp.write_test_manifest(args.root / ex.EXT_MANIFEST, manifest)
    per_type = Counter(x["type"] for x in kept)
    print("frozen per type: " + ", ".join(f"{t} {per_type[t]}" for t in d.TYPES if per_type[t]))
    print(f"RESULT: FROZEN (ext {manifest['items']} items, sha256 {manifest['test_set_sha256']})")
    return 0
