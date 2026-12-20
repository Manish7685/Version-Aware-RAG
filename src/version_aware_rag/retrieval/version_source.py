"""How much of the version filter's gain survives without a supplied version
(``vrag eval version-source``; stored runs only, no model, no network).

The headline filter results assume the target version is known (the UI has a version selector, the
benchmark items carry ``target_version``). This measures a weaker, realistic setting: the version is
read from the question text when it names one, and retrieval is unfiltered otherwise. Three policies
per method, on the same items:

- ``none``: never filter (the unfiltered run).
- ``stated``: filter by the first supported version number in the question, else do not filter.
- ``supplied``: always filter by the item's target version (the headline setting).

A ``stated`` item whose resolved version differs from its target cannot be scored from the stored
runs (the filtered run used the target), so it is refused rather than approximated.

The resolver is deliberately simple. It was written after the test questions had been seen, so its
coverage is a description of this split, not a held-out estimate.
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from version_aware_rag.retrieval import metrics as m
from version_aware_rag.retrieval.harness import cluster_of
from version_aware_rag.settings import Settings

VERSION_RE = re.compile(r"(?<![\d.])(1\.[2-5]|2\.0)(?:\.\d+)?(?!\d)")
KEYS = ("mrr@10", "recall@10", "ndcg@10", "vcr@10")
RETRIEVAL = Path("results/retrieval")
PUBLISH = Path("docs/results")


def resolve_version(question: str) -> str | None:
    """The first supported DuckDB version number named in the question, if any."""
    match = VERSION_RE.search(question)
    return match.group(1) if match else None


def analyse(
    runs: Sequence[Mapping[str, Any]],
    items: Mapping[str, Mapping[str, Any]],
    n_resamples: int = 10_000,
) -> dict[str, Any]:
    by: dict[str, dict[bool, dict[str, Mapping[str, Any]]]] = {}
    for r in runs:
        by.setdefault(r["method"], {}).setdefault(bool(r["filtered"]), {})[r["item_id"]] = r
    stated: dict[str, str] = {}
    for iid in sorted(next(iter(by.values()))[False]):
        v = resolve_version(str(items[iid]["question"]))
        if v is not None:
            if v != items[iid]["target_version"]:
                raise ValueError(
                    f"{iid}: question names {v}, target is {items[iid]['target_version']}"
                )
            stated[iid] = v
    rows: list[dict[str, Any]] = []
    for method in sorted(by):
        off, on = by[method][False], by[method][True]
        ids = sorted(off)
        clusters = [cluster_of({"item_id": i}) for i in ids]
        policy = {
            "none": {k: [float(off[i]["metrics"][k]) for i in ids] for k in KEYS},
            "stated": {
                k: [float((on if i in stated else off)[i]["metrics"][k]) for i in ids] for k in KEYS
            },
            "supplied": {k: [float(on[i]["metrics"][k]) for i in ids] for k in KEYS},
        }
        cond = m.paired_cluster_bootstrap(
            {f"{p}|{k}": v for p, d in policy.items() for k, v in d.items()}, clusters, n_resamples
        )
        gain = {
            f"{a}_vs_{b}": {
                k: m.paired_difference_ci(policy[b][k], policy[a][k], clusters, n_resamples)
                for k in ("mrr@10", "recall@10", "ndcg@10")
            }
            for a, b in (("stated", "none"), ("supplied", "none"), ("supplied", "stated"))
        }
        rows.append(
            {
                "method": method,
                "n_items": len(ids),
                "n_stated": sum(1 for i in ids if i in stated),
                "policy": {p: {k: cond[f"{p}|{k}"] for k in KEYS} for p in policy},
                "gain": gain,
            }
        )
    return {
        "design": (
            "stored runs; 'stated' filters only items whose question names a supported version "
            "(first mention), 'supplied' filters every item by its target version"
        ),
        "n_resamples": n_resamples,
        "stated_items": stated,
        "methods": rows,
    }


def _f(c: Mapping[str, float]) -> str:
    return f"{c['mean']:.3f} [{c['ci_low']:.3f}, {c['ci_high']:.3f}]"


def render_markdown(r: Mapping[str, Any], label: str) -> str:
    first = r["methods"][0]
    lines = [
        "# Version supplied vs version read from the question (generated)",
        "",
        f"Split: {label}. {r['design']}. {first['n_stated']} of {first['n_items']} scored items "
        "name a version in the question text. The resolver was written after the test questions "
        "were seen, so this coverage describes this split and is not a held-out estimate.",
        "",
        "| Method | Policy | MRR@10 | Recall@10 | nDCG@10 | VCR@10 |",
        "|---|---|---|---|---|---|",
    ]
    for row in r["methods"]:
        for p in ("none", "stated", "supplied"):
            c = row["policy"][p]
            lines.append(
                f"| {row['method']} | {p} | {_f(c['mrr@10'])} | {_f(c['recall@10'])} "
                f"| {_f(c['ndcg@10'])} | {_f(c['vcr@10'])} |"
            )
    lines += [
        "",
        "MRR@10 change, paired 95% CI:",
        "",
        "| Method | stated minus none | supplied minus none |",
        "|---|---|---|",
    ]
    for row in r["methods"]:
        s, f = row["gain"]["stated_vs_none"]["mrr@10"], row["gain"]["supplied_vs_none"]["mrr@10"]
        lines.append(
            f"| {row['method']} | {s['mean']:+.3f} [{s['ci_low']:+.3f}, {s['ci_high']:+.3f}] "
            f"| {f['mean']:+.3f} [{f['ci_low']:+.3f}, {f['ci_high']:+.3f}] |"
        )
    lines.append("")
    return "\n".join(lines)


def add_version_source_command(
    eval_actions: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    p = eval_actions.add_parser(
        "version-source", help="Filter gain when the version is read from the question."
    )
    p.add_argument("--root", type=Path, default=Path())
    p.add_argument("--resamples", type=int, default=10_000)
    p.add_argument(
        "--publish", action="store_true", help="Also write docs/results/version_source.*"
    )
    p.set_defaults(handler=_cmd)


def _cmd(args: argparse.Namespace, settings: Settings) -> int:
    from version_aware_rag.retrieval.commands import eval_items

    root: Path = args.root
    try:
        runs = [
            json.loads(ln)
            for ln in (root / RETRIEVAL / "runs.jsonl").read_text("utf-8").splitlines()
            if ln.strip()
        ]
        summary = json.loads((root / RETRIEVAL / "summary.json").read_text("utf-8"))
    except OSError:
        print("RESULT: INCOMPLETE (run vrag eval retrieval first; runs.jsonl is needed)")
        return 2
    items, _ = eval_items(root)
    try:
        result = analyse(runs, {x["item_id"]: x for x in items}, args.resamples)
    except ValueError as exc:
        print(f"RESULT: FAIL ({exc})")
        return 1
    label = str(summary.get("label", "test split"))
    text = render_markdown(result, label)
    payload = json.dumps(result, indent=1, sort_keys=True) + "\n"
    out = root / RETRIEVAL
    (out / "version_source.json").write_text(payload, "utf-8", newline="\n")
    (out / "version_source.md").write_text(text, "utf-8", newline="\n")
    if args.publish:
        pub = root / PUBLISH
        pub.mkdir(parents=True, exist_ok=True)
        (pub / "version_source.json").write_text(payload, "utf-8", newline="\n")
        (pub / "version_source.md").write_text(text, "utf-8", newline="\n")
    print(text)
    print("RESULT: DONE")
    return 0
