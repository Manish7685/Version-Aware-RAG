# Scope and limitations (final, small-pilot scope)

P2 is finished as a **small pilot benchmark** by design decision (2026-11-24; decision sheets D3
revision and tracker D82). This page lists, in one place, what the project deliberately does not
do, where it falls short of the roadmap design, and how each shortfall affects the results.
Nothing here is hidden from the reported numbers: every result file states the split it was
computed on.

## 1. Author scope decisions (deliberate, not defects)

| Area | Roadmap / design target | What P2 delivers | Decision |
|---|---|---|---|
| Benchmark size (M4) | about 500 items (design), later about 200 (planning) | 52 reviewed items, 40 retained after review: test 25, dev 15 (split by change, 0 leakage) | Small pilot plus a separate extension split of 33 items (`vrag benchmark ext`, `benchmark/review/EXT_README.md`) reviewed with AI assistance (reviewer `owner (AI-assisted)`); 54 items are scored for retrieval when pooled |
| CI-gate split (M9) | 120 V2 items in a separate split | a 48-item gate split (all 15 dev and 33 extension items, hand-reviewed, disjoint from the test split); 45 retrieval-eligible, 3 of them T2; the CI job `eval-gate` enforces it against an approved baseline | Smallest defensible gate (2026-12-19): D5 scaled tolerances, T2 reported but not gated below 20 items; the test split is not reused as a gate |
| Fine-tuned embedder (M6) | bge-small fine-tuned on dev-split pairs (Colab) | not trained; the code path (`finetune-data`, Colab notebook, `index check-model`, `finetuned` method) exists and is tested but has no model | Documented as not trained |
| Citation support / faithfulness (M7, Tier M) | NLI judge calibrated on author labels with agreement reported | scores from the local NLI model at an **uncalibrated** threshold θ = 0.5; reported as diagnostics only | No labelling; uncalibrated |
| Deployment (M12) | public deployment answering a real question | local Docker (`docker compose up --build`, 127.0.0.1:8000) is the official deployment | Local Docker accepted |

## 2. Benchmark limitations

- **Size and confidence intervals.** 25 test items give wide 95% intervals; only large differences
  between methods are detectable, and per-slice numbers (version-specific, change-introduced,
  multi-hop, stable, hard-negative) rest on a handful of items each. Treat slice results as
  descriptive.
- **Type coverage below the protocol targets.** After review, T4 (multi-hop) kept 4 of 7 planned
  items and T5 (abstention) 5 of 12; their accept-or-minor-edit rates (57% and 42%) are below the
  pilot's 80% threshold. Replacements were not drafted. Abstention precision/recall and multi-hop
  results are therefore especially uncertain.
- **AI-assisted review.** The author reviewed and confirmed all 52 decisions with AI assistance;
  the decisions agree with the AI-generated recommendations on every row. Two AI systems shaped
  the labels, so the benchmark is not an independent human annotation. Review times are estimates,
  not measurements.
- **Drafted by Gemini.** Items were drafted by `gemini-3.5-flash-lite` from permitted documentation
  only, then checked automatically (V1) and reviewed; wording and coverage reflect that model.
- **Strict answer matching.** The matcher accepts only the gold answer and reviewed aliases, so
  correct answers in another surface form count as wrong: answer accuracy is a lower bound.

## 3. Method and evaluation limitations

- Late interaction reranks the hybrid top 100 instead of searching a full token-level index (about
  1.8 GB of vectors does not fit the CPU budget).
- The NLI judge (`cross-encoder/nli-deberta-v3-xsmall`) is small and uncalibrated; support and
  faithfulness numbers are not comparable to calibrated judges.
- The CI gate's thresholds follow the approved D5 rule on the 48-item split: nDCG@10 and VCR@10 keep
  the design values (0.02/0.05), Recall@10 uses 3/n and 7/n (0.067/0.156), T2 is not gated. Calibration
  gave 9/9 scenarios as expected (`docs/results/gate_calibration.md`); 45 items detect only clear
  regressions.
- The answer-level filter comparison (`vrag eval answer-filter`) is one model, one prompt that names
  the version and labels each passage, one retriever (hybrid), 25 items and 22 answerable: the
  exact sign test has 6 disagreements. It shows abstention, not wrong-version answers, as the
  failure mode; it does not show what a prompt without version labels would do.
- The version-source analysis (`vrag eval version-source`) reads the version with a rule written
  after the test questions were seen, and only first mentions in the question text count; its
  coverage (6 of 22) is a description of this split, not a held-out estimate.
- The first final answer evaluation used cached Gemini responses only: 3 of the 25 test items had
  no cached response (the two released T2-H01 items and the edited T3-06). They were answered on
  2026-12-15 (3 Gemini requests) and the answer metrics now cover all 25 items. The error review
  predates this, so its answer accounting still lists those three as excluded. The citation-support
  and faithfulness scores come from an uncalibrated NLI judge that scores several correct, well-cited
  answers 0; they are diagnostic only. No BM25 answer run exists.
- The gate is demonstrated only on the pre-review pilot (38 retrieval-eligible V0 drafts): demo
  patches and the design §6.4 calibration scenarios. It was never run as a gate on the frozen test
  split, and its thresholds were not calibrated for an enforced split.
- Retrieval metrics cover 22 of the 25 test items: the three unanswerable T5 items (T5-02, T5-08,
  T5-12) have no evidence by design and are evaluated only for abstention. Every answerable test
  item is scored.
- Restricted sources (release notes and release posts) are never sent to a model, so the design's
  changelog hop is not available for answering; change questions rely on the documentation and
  the permitted migration guides.

## 4. Runtime evidence

The canonical probe run was recorded on 2026-11-24 at commit `ac9f206` (Windows, Python 3.12.16):
168 observations (28 probes x 6 pinned DuckDB versions, 1.1.3 to 2.0.1) in
`data/evidence/runtime_observations.jsonl`, with all control probes identical across the six
versions; `vrag evidence validate` passes.

Canonical observations were recorded and validated for all probes referenced by the benchmark items. Automatic per-item comparison against runtime observations is not implemented. Items are verified against documentation and manual review; probe consistency remains pending.

**One observed value is stored as a hash.** The raw DuckDB 2.0.1 error message of observation
`ro-P05-2.0.1-windows` matched the project's restricted-text privacy scan (a 10-word sequence shared
with restricted release text), so its `observed_value` is stored as
`redacted-privacy-scan:sha256:<hash of the raw message>` and the raw text was excluded from the
repository. The observation's status (`error`) and all other metadata are unchanged. A later
reproduction on another platform must apply the same redaction for the values to match.

## 5. Corpus limitations

See [`DEVELOPMENT.md`](../DEVELOPMENT.md#corpus-limitations), "Corpus limitations" (licence of release-note text not established; fresh builds depend on GitHub serving
the pinned docs commit; four known `validate` warnings).

## 6. What would lift these limitations

A larger extension with new change-inventory entries for more version-specific (T2/T3) items (the
extension has only 3 T3, 5 T4 and 1 T5 items); an independent second annotator for the extension
and for the 200 NLI pairs; a separate ci-gate split; the Colab fine-tune (only meaningful with more
dev items than the 15 there are today); a hosted deployment with authentication.
