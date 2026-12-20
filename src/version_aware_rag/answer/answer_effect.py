"""Effect of the version filter on the final answers (``vrag eval answer-filter``).

Compares two stored answer runs of one method, from ``vrag eval answers``: version-filtered
retrieval and unfiltered retrieval. In both, the prompt names the target version and every passage
carries its own version label, so the difference is only whether version-confused passages were
retrieved. Nothing here calls a model: it reads the two stored summaries
``results/answers/summary_<method>.json`` and ``summary_<method>_unfiltered.json``.

With 25 items the comparison is descriptive plus an exact two-sided sign test on the items where
the two runs disagree (no resampling, no distributional assumption). It is not a power claim.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping, Sequence
from math import comb
from pathlib import Path
from typing import Any

from version_aware_rag.settings import Settings

RESULTS = Path("results/answers")
PUBLISH = Path("docs/results")


def sign_test_p(only_a: int, only_b: int) -> float:
    """Exact two-sided sign test p-value on the discordant items."""
    n = only_a + only_b
    if n == 0:
        return 1.0
    k = min(only_a, only_b)
    tail = sum(comb(n, i) for i in range(k + 1)) / 2**n
    return float(min(1.0, 2 * tail))


def _by_id(scores: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    return {s["draft_id"]: s for s in scores}


def analyse(filtered: Mapping[str, Any], unfiltered: Mapping[str, Any]) -> dict[str, Any]:
    f, u = _by_id(filtered["scores"]), _by_id(unfiltered["scores"])
    if set(f) != set(u):
        raise ValueError("the two runs cover different items")
    ids = sorted(f)
    answerable = [i for i in ids if f[i]["type"] != "T5" and f[i]["correct"] is not None]
    pairs = {"both": 0, "only_filtered": 0, "only_unfiltered": 0, "neither": 0}
    flips: list[dict[str, Any]] = []
    for i in answerable:
        a, b = bool(f[i]["correct"]), bool(u[i]["correct"])
        key = "both" if a and b else "only_filtered" if a else "only_unfiltered" if b else "neither"
        pairs[key] += 1
        if a != b:
            flips.append(
                {
                    "item": i,
                    "type": f[i]["type"],
                    "filtered": "correct" if a else ("abstained" if f[i]["abstain"] else "wrong"),
                    "unfiltered": "correct" if b else ("abstained" if u[i]["abstain"] else "wrong"),
                }
            )
    t5 = [i for i in ids if f[i]["type"] == "T5"]
    cited = [s["cited_incompatible"] for s in unfiltered["scores"] if "cited_incompatible" in s]
    with_wrong = sum(1 for c in cited if c > 0)
    ua, fa = unfiltered["aggregate"], filtered["aggregate"]
    return {
        "method": filtered["method"],
        "n_answerable_resolved": len(answerable),
        "paired": pairs,
        "sign_test_p": sign_test_p(pairs["only_filtered"], pairs["only_unfiltered"]),
        "flips": flips,
        "t5_abstained": {
            "filtered": sum(1 for i in t5 if f[i]["abstain"]),
            "unfiltered": sum(1 for i in t5 if u[i]["abstain"]),
            "n": len(t5),
        },
        "answers_citing_wrong_version": {"unfiltered": with_wrong, "of": len(cited)},
        "filtered": {
            k: fa[k]
            for k in (
                "answer_accuracy_resolved",
                "citation_precision",
                "evidence_recall",
                "over_abstention_rate",
                "abstention_precision",
                "t2_version_accuracy",
                "t2_wrong_version_rate",
            )
        },
        "unfiltered": {
            **{
                k: ua[k]
                for k in (
                    "answer_accuracy_resolved",
                    "citation_precision",
                    "evidence_recall",
                    "over_abstention_rate",
                    "abstention_precision",
                    "t2_version_accuracy",
                    "t2_wrong_version_rate",
                    "cited_incompatible_rate",
                )
            }
        },
        "t2_outcomes": {"filtered": fa["t2_outcomes"], "unfiltered": ua["t2_outcomes"]},
    }


_ROWS = (
    ("Answer accuracy (answerable)", "answer_accuracy_resolved"),
    ("Citation precision", "citation_precision"),
    ("Evidence recall", "evidence_recall"),
    ("Over-abstention rate", "over_abstention_rate"),
    ("Abstention precision", "abstention_precision"),
    ("T2 version accuracy", "t2_version_accuracy"),
    ("T2 wrong-version rate", "t2_wrong_version_rate"),
)


def render_markdown(r: Mapping[str, Any], label: str) -> str:
    p = r["paired"]
    lines = [
        "# Effect of the version filter on answers (generated)",
        "",
        f"Split: {label}. Method: {r['method']}. Same prompt, model and decoding in both runs; "
        "the prompt names the target version and each passage shows its own version. Only the "
        "retrieval filter differs.",
        "",
        "| Metric | Unfiltered retrieval | Filtered retrieval |",
        "|---|---|---|",
    ]
    for name, key in _ROWS:
        lines.append(f"| {name} | {r['unfiltered'][key]:.3f} | {r['filtered'][key]:.3f} |")
    c = r["answers_citing_wrong_version"]
    lines += [
        f"| Cited passages from an incompatible version | "
        f"{r['unfiltered']['cited_incompatible_rate']:.3f} | 0 (by construction) |",
        "| Answers citing at least one incompatible-version passage "
        f"| {c['unfiltered']} of {c['of']} | 0 (by construction) |",
        "",
        f"Paired over {r['n_answerable_resolved']} answerable items: both correct {p['both']}, "
        f"only filtered correct {p['only_filtered']}, only unfiltered correct "
        f"{p['only_unfiltered']}, neither {p['neither']}. Exact two-sided sign test on the "
        f"{p['only_filtered'] + p['only_unfiltered']} disagreements: p = {r['sign_test_p']:.3f}.",
        "",
        f"Unanswerable (T5) items abstained: unfiltered {r['t5_abstained']['unfiltered']} of "
        f"{r['t5_abstained']['n']}, filtered {r['t5_abstained']['filtered']} of "
        f"{r['t5_abstained']['n']}.",
        "",
    ]
    if r["flips"]:
        lines += ["| Item | Type | Unfiltered | Filtered |", "|---|---|---|---|"]
        lines += [
            f"| {x['item']} | {x['type']} | {x['unfiltered']} | {x['filtered']} |"
            for x in r["flips"]
        ]
        lines.append("")
    lines.append(
        "With this few items the sign test has little power: a non-significant result is not "
        "evidence of no effect. Citation precision and the wrong-version citation share are "
        "computed per answer from stored citations."
    )
    return "\n".join(lines) + "\n"


def add_answer_effect_command(
    eval_actions: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    p = eval_actions.add_parser(
        "answer-filter", help="Filtered vs unfiltered answer runs, from stored results."
    )
    p.add_argument("--root", type=Path, default=Path())
    p.add_argument("--method", default="hybrid")
    p.add_argument(
        "--publish", action="store_true", help="Also write docs/results/answer_filter_effect.*"
    )
    p.set_defaults(handler=_cmd)


def _cmd(args: argparse.Namespace, settings: Settings) -> int:
    root: Path = args.root
    try:
        fil = json.loads((root / RESULTS / f"summary_{args.method}.json").read_text("utf-8"))
        unf = json.loads(
            (root / RESULTS / f"summary_{args.method}_unfiltered.json").read_text("utf-8")
        )
    except OSError:
        print("RESULT: INCOMPLETE (run vrag eval answers with and without --unfiltered first)")
        return 2
    for name, run in (("filtered", fil), ("unfiltered", unf)):
        if run["aggregate"]["flags"].get("no_generator"):
            print(f"RESULT: INCOMPLETE (the {name} run has items without a generator response)")
            return 2
    try:
        result = analyse(fil, unf)
    except ValueError as exc:
        print(f"RESULT: FAIL ({exc})")
        return 1
    text = render_markdown(result, str(fil["label"]))
    out = root / RESULTS
    (out / "answer_filter_effect.json").write_text(
        json.dumps(result, indent=1, sort_keys=True) + "\n", "utf-8"
    )
    (out / "answer_filter_effect.md").write_text(text, "utf-8", newline="\n")
    if args.publish:
        pub = root / PUBLISH
        pub.mkdir(parents=True, exist_ok=True)
        (pub / "answer_filter_effect.json").write_text(
            json.dumps(result, indent=1, sort_keys=True) + "\n", "utf-8", newline="\n"
        )
        (pub / "answer_filter_effect.md").write_text(text, "utf-8", newline="\n")
    print(text)
    print("RESULT: DONE")
    return 0
