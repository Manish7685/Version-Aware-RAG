"""Effect of the version filter, from the stored raw runs (no model, no network).

For each retrieval method the filtered and unfiltered runs are paired item by item (a T2 set is
one cluster, as in ``harness.summarise``). The paired cluster bootstrap gives a 95% CI and a
two-sided p-value for the change in MRR@10, Recall@10 and nDCG@10; the 15 p-values (5 methods x 3
metrics) are Holm-corrected together. VCR@10 is reported descriptively only: a version filter
removes incompatible chunks, so a filtered VCR of 0 holds by construction and a test of it would be
circular. Everything is seeded, so the output is byte-identical on a re-run.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from version_aware_rag.retrieval import metrics as m
from version_aware_rag.retrieval.harness import cluster_of
from version_aware_rag.settings import Settings

TESTED = ("mrr@10", "recall@10", "ndcg@10")
SHOWN = (*TESTED, "vcr@10")
RETRIEVAL = Path("results/retrieval")
PUBLISH_RESULTS = Path("docs/results")
PUBLISH_FIGURES = Path("docs/figures")
EPS = 1e-12


def _paired(runs: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Per method: item ids (stable order) and per-metric lists for the off and on conditions."""
    by: dict[str, dict[bool, dict[str, Mapping[str, Any]]]] = {}
    for r in runs:
        by.setdefault(r["method"], {}).setdefault(bool(r["filtered"]), {})[r["item_id"]] = r
    out: dict[str, dict[str, Any]] = {}
    for method, sides in by.items():
        off, on = sides.get(False, {}), sides.get(True, {})
        if set(off) != set(on):
            raise ValueError(f"{method}: filtered and unfiltered runs cover different items")
        ids = sorted(off)
        out[method] = {
            "ids": ids,
            "off": {k: [float(off[i]["metrics"][k]) for i in ids] for k in SHOWN},
            "on": {k: [float(on[i]["metrics"][k]) for i in ids] for k in SHOWN},
        }
    return out


def analyse(runs: Sequence[Mapping[str, Any]], n_resamples: int = 10_000) -> dict[str, Any]:
    paired = _paired(runs)
    rows: list[dict[str, Any]] = []
    p_values: dict[str, float] = {}
    for method in sorted(paired):
        ids = paired[method]["ids"]
        clusters = [cluster_of({"item_id": i}) for i in ids]
        off, on = paired[method]["off"], paired[method]["on"]
        cond = m.paired_cluster_bootstrap(
            {
                **{f"off|{k}": off[k] for k in SHOWN},
                **{f"on|{k}": on[k] for k in SHOWN},
            },
            clusters,
            n_resamples,
        )
        row: dict[str, Any] = {
            "method": method,
            "n_items": len(ids),
            "n_clusters": len(set(clusters)),
            "unfiltered": {k: cond[f"off|{k}"] for k in SHOWN},
            "filtered": {k: cond[f"on|{k}"] for k in SHOWN},
            "change": {},
        }
        for k in TESTED:
            diff = [b - a for a, b in zip(off[k], on[k], strict=True)]
            ci = m.paired_difference_ci(off[k], on[k], clusters, n_resamples)
            p = m.bootstrap_p_value(diff, clusters, n_resamples)
            p_values[f"{method}|{k}"] = p
            row["change"][k] = {
                **ci,
                "p": p,
                "better": sum(d > EPS for d in diff),
                "tied": sum(abs(d) <= EPS for d in diff),
                "worse": sum(d < -EPS for d in diff),
            }
        rows.append(row)
    rejected = m.holm(p_values)
    for row in rows:
        for k in TESTED:
            row["change"][k]["significant_holm"] = rejected[f"{row['method']}|{k}"]
    return {
        "design": (
            "paired cluster bootstrap (a T2 set is one cluster), filtered minus unfiltered; "
            f"two-sided p-values Holm-corrected over {len(p_values)} comparisons "
            "(5 methods x 3 metrics, alpha 0.05). VCR@10 is descriptive: 0 when filtered by design."
        ),
        "n_resamples": n_resamples,
        "methods": rows,
    }


def _p(p: float, n_resamples: int) -> str:
    """A bootstrap p-value has a floor of one resample in ``n_resamples``."""
    floor = 1 / n_resamples
    return f"< {floor:.4f}" if p < floor else f"{p:.4f}"


def _f(c: Mapping[str, float]) -> str:
    return f"{c['mean']:.3f} [{c['ci_low']:.3f}, {c['ci_high']:.3f}]"


def render_markdown(result: Mapping[str, Any], label: str) -> str:
    lines = [
        "# Effect of the version filter (generated)",
        "",
        f"Split: {label}. {result['design']}",
        "",
        "| Method | Metric | Unfiltered | Filtered | Change [95% CI] | p (raw) | Holm | "
        "items better / tied / worse |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in result["methods"]:
        for k in TESTED:
            c = row["change"][k]
            p = _p(c["p"], result["n_resamples"])
            lines.append(
                f"| {row['method']} | {k} | {_f(row['unfiltered'][k])} | {_f(row['filtered'][k])} "
                f"| {c['mean']:+.3f} [{c['ci_low']:+.3f}, {c['ci_high']:+.3f}] | {p} "
                f"| {'yes' if c['significant_holm'] else 'no'} "
                f"| {c['better']} / {c['tied']} / {c['worse']} |"
            )
    lines += ["", "| Method | VCR@10 unfiltered | VCR@10 filtered |", "|---|---|---|"]
    for row in result["methods"]:
        lines.append(
            f"| {row['method']} | {_f(row['unfiltered']['vcr@10'])} "
            f"| {row['filtered']['vcr@10']['mean']:.3f} (by construction) |"
        )
    n = result["methods"][0]["n_items"] if result["methods"] else 0
    c = result["methods"][0]["n_clusters"] if result["methods"] else 0
    lines += ["", f"Items per method: {n} in {c} clusters.", ""]
    return "\n".join(lines)


# --- figure: plain SVG, no plotting dependency -------------------------------------------------

_COL = ("#b45309", "#1d4ed8")  # unfiltered, filtered
_W, _H = 960, 400
_PANELS = (
    ("mrr@10", "MRR@10 (higher is better)"),
    ("recall@10", "Recall@10 (higher is better)"),
    ("vcr@10", "VCR@10 (lower is better)"),
)


def render_svg(result: Mapping[str, Any], label: str) -> str:
    rows = result["methods"]
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_W} {_H}" '
        'font-family="system-ui, sans-serif" role="img" '
        'aria-label="Version filter vs no filter for each retrieval method">',
        f'<rect width="{_W}" height="{_H}" fill="white"/>',
        '<text x="20" y="28" font-size="17" font-weight="600" fill="#111827">'
        "Version filter vs no filter, per retrieval method</text>",
        f'<text x="20" y="48" font-size="12" fill="#4b5563">{label}; bars are means with '
        "per-condition 95% CIs. The paired change (filtered minus unfiltered) is tested "
        "separately and is tighter.</text>",
    ]
    pw = (_W - 40 - 2 * 28) / 3
    y0, y1 = 100, 340
    for pi, (key, title) in enumerate(_PANELS):
        x0 = 28 + pi * (pw + 28)
        out.append(
            f'<text x="{x0:.1f}" y="82" font-size="13" font-weight="600" fill="#111827">'
            f"{title}</text>"
        )
        for t in (0, 0.25, 0.5, 0.75, 1.0):
            y = y1 - (y1 - y0) * t
            out.append(
                f'<line x1="{x0:.1f}" x2="{x0 + pw:.1f}" y1="{y:.1f}" y2="{y:.1f}" '
                'stroke="#e5e7eb"/>'
                f'<text x="{x0 - 4:.1f}" y="{y + 4:.1f}" font-size="10" text-anchor="end" '
                f'fill="#6b7280">{t:.2f}</text>'
            )
        gw = pw / len(rows)
        for gi, row in enumerate(rows):
            gx = x0 + gi * gw
            for bi, side in enumerate(("unfiltered", "filtered")):
                c = row[side][key]
                bx, bw = gx + gw * (0.12 + 0.40 * bi), gw * 0.36
                h = (y1 - y0) * max(0.0, c["mean"])
                out.append(
                    f'<rect x="{bx:.1f}" y="{y1 - h:.1f}" width="{bw:.1f}" height="{h:.1f}" '
                    f'fill="{_COL[bi]}"/>'
                )
                if c["ci_high"] > c["ci_low"]:
                    cx = bx + bw / 2
                    ylo, yhi = y1 - (y1 - y0) * c["ci_low"], y1 - (y1 - y0) * c["ci_high"]
                    out.append(
                        f'<line x1="{cx:.1f}" x2="{cx:.1f}" y1="{ylo:.1f}" y2="{yhi:.1f}" '
                        'stroke="#111827" stroke-width="1.2"/>'
                    )
            out.append(
                f'<text x="{gx + gw / 2:.1f}" y="{y1 + 16}" font-size="11" '
                f'text-anchor="middle" fill="#374151">{row["method"]}</text>'
            )
    out += [
        f'<rect x="28" y="372" width="12" height="12" fill="{_COL[0]}"/>'
        '<text x="46" y="383" font-size="12" fill="#374151">no version filter</text>'
        f'<rect x="178" y="372" width="12" height="12" fill="{_COL[1]}"/>'
        '<text x="196" y="383" font-size="12" fill="#374151">version filter</text>'
        '<text x="932" y="383" font-size="11" text-anchor="end" fill="#6b7280">'
        "filtered VCR is 0 by construction</text>",
        "</svg>",
    ]
    return "\n".join(out) + "\n"


# --- command ----------------------------------------------------------------------------------


def add_filter_effect_command(
    eval_actions: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    p = eval_actions.add_parser(
        "filter-effect", help="Significance of the version filter from stored runs."
    )
    p.add_argument("--root", type=Path, default=Path())
    p.add_argument("--resamples", type=int, default=10_000)
    p.add_argument(
        "--results",
        type=Path,
        default=RETRIEVAL,
        help="Folder with summary.json and runs.jsonl (results/retrieval_ext for the extension).",
    )
    p.add_argument("--name", default="filter_effect", help="Base name of the output files.")
    p.add_argument(
        "--publish",
        action="store_true",
        help="Also write the committed copies: docs/results/filter_effect.{json,md} and "
        "docs/figures/filter_effect.svg.",
    )
    p.set_defaults(handler=_cmd_filter_effect)


def _cmd_filter_effect(args: argparse.Namespace, settings: Settings) -> int:
    root: Path = args.root
    try:
        summary = json.loads((root / args.results / "summary.json").read_text("utf-8"))
        runs = [
            json.loads(ln)
            for ln in (root / args.results / "runs.jsonl").read_text("utf-8").splitlines()
            if ln.strip()
        ]
    except OSError:
        print("RESULT: INCOMPLETE (run vrag eval retrieval first; runs.jsonl is needed)")
        return 2
    try:
        result = analyse(runs, args.resamples)
    except ValueError as exc:
        print(f"RESULT: FAIL ({exc})")
        return 1
    label = str(summary.get("label", ""))
    text = json.dumps({"label": label, **result}, indent=1, sort_keys=True) + "\n"
    md, svg = render_markdown(result, label), render_svg(result, label)
    targets = {
        root / args.results / f"{args.name}.json": text,
        root / args.results / f"{args.name}.md": md,
    }
    if args.publish:
        targets |= {
            root / PUBLISH_RESULTS / f"{args.name}.json": text,
            root / PUBLISH_RESULTS / f"{args.name}.md": md,
            root / PUBLISH_FIGURES / f"{args.name}.svg": svg,
        }
    for path, body in targets.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, "utf-8", newline="\n")
    print(md)
    return 0
