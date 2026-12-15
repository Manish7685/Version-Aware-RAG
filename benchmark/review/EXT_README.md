# Benchmark extension review

The extension adds candidate items **next to** the frozen pilot splits. Nothing here changes
`benchmark/splits/dev.jsonl`, `test.jsonl` or `test_manifest.json`. Every candidate is a V0 draft:
**not gold, not human-verified** until a reviewer records a decision. No tool decides, and no
command in `vrag benchmark ext` records a decision except `import-review`, which only reads
the reviewer's filled sheet.

## Status

Reviewed on 2026-12-15: 33 of 42 candidates accepted (25 as drafted, 6 with minor and 2 with major
edits), 9 rejected, and frozen as `benchmark/splits/ext.jsonl`. The decisions were proposed by an AI
assistant and confirmed by the author; the reviewer label is `owner (AI-assisted)` and
`time_spent_seconds` is blank. Results: `docs/results/filter_effect_ext.md` and
`docs/results/filter_effect_pooled.md`.

## What the candidates are

| Type | How it is chosen | Independence from the pilot |
|---|---|---|
| T1 stable | a chunk identical in all five versions, from a page the pilot never showed the model | different pages |
| T3 change-introduced | one further question for a pilot-candidate change, with at least one passage the pilot did not use | same change, new passage; may share a change with a test item |
| T4 multi-hop | two chunks from different pages of one directory, in one version | different pages |
| T5 unanswerable | the (change, earlier version) targets the pilot did not draft | same feature as a pilot item, a different version |

Items are drafted by Gemini (`gemini-3.5-flash-lite`) from permitted documentation only, then
checked automatically. The automatic checks reject, with a reason code: a wrong type or version,
more than one answer, a span that is not verbatim in the cited passage, a question that nearly
duplicates an existing one for the same version (`duplicate_of_existing`), and a gold span an
existing item already cites (`shares_evidence_with_existing`). A numeric `target_version`
(`1.4` instead of `"1.4"`) is normalised to the string; the build prints how many.

## Review

1. `python -m uv run vrag benchmark ext build` writes `ext_review_sheet.csv` (candidates only).
   Optional: `... ext screen` writes an advisory T4/T5 report to `proposed/ext_screen_report.md`.
2. The reviewer fills the sheet exactly as for the pilot (see `README.md`: `decision`, `reason_codes`,
   `reviewer`, edit columns). Leave a row empty if you have not reviewed it.
3. Save as **CSV UTF-8** under the same name, then:

```
python -m uv run vrag benchmark ext import-review   # validates everything; writes nothing on any problem
python -m uv run vrag benchmark ext freeze          # refuses until every candidate has a decision
```

`freeze` writes `benchmark/splits/ext.jsonl` (accepted items, edits applied, V2) and
`ext_manifest.json`, and refuses if an accepted item duplicates or shares evidence with an existing
one. Then `vrag eval retrieval --split ext` evaluates it into `results/retrieval_ext/`, never over
the test-split results.

The reviewer field should state any assistance used, as for the pilot.
