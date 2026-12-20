# Version-Aware RAG

**Retrieval-augmented question answering over five versions of the DuckDB documentation, with a
benchmark that measures whether retrievers return evidence for the version the user asked about.**

[![CI](https://github.com/Manish7685/Version-Aware-RAG/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Manish7685/Version-Aware-RAG/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Manish7685/Version-Aware-RAG)](https://github.com/Manish7685/Version-Aware-RAG/releases)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

> **Takeaway:** without a version filter, 70-75% of every retriever's top 10 came from the wrong
> DuckDB version. Filtering raised MRR@10 by 0.21-0.25 for all five methods (all significant), and the
> choice of retriever mattered far less: none beat filtered BM25. The catch is that the user has to
> supply the version, because few questions name one.

Most documentation barely changes between releases, so a retriever that ignores versions can return
a passage that was true for 1.4 when the user asked about 2.0, and an answer can cite it confidently.
This project builds a benchmark for that failure and measures five retrievers against it.

| Cited answer | Version confusion without the filter |
|---|---|
| ![Ask tab: a cited answer for DuckDB 1.3](docs/screenshots/02_ask_answer.png) | ![Search tab: unfiltered BM25 results from other versions marked red](docs/screenshots/05_search_unfiltered_confusion.png) |

## Results

Frozen test split (22 answerable items), version-filtered retrieval:

| Method | Recall@10 | MRR@10 | nDCG@10 | p50 latency (CPU) |
|---|---|---|---|---|
| BM25 | 0.682 | 0.575 | 0.465 | 1 ms |
| Dense (bge-small) | 0.591 | 0.467 | 0.410 | 20 ms |
| Hybrid RRF | 0.693 | 0.556 | 0.463 | 26 ms |
| Hybrid + cross-encoder | 0.727 | 0.592 | 0.466 | 4.7 s |
| Hybrid + ColBERT MaxSim | 0.818 | 0.509 | 0.473 | 6.5 s |

![Version filter vs no filter for five retrieval methods](docs/figures/filter_effect.svg)

- **The version filter removes version confusion:** it raises MRR@10 by 0.21-0.25 for every method,
  all 15 changes significant after Holm, no item worse. The result replicates on a separate 33-item
  extension split ([tables](docs/results/)).
- **No method beats filtered BM25** significantly after Holm correction.
- **The version must be supplied:** only 6 of 22 questions name one, and reading it from the text
  recovers just +0.03 to +0.04 MRR@10, so the UI asks for it.
- **Answers** (filtered hybrid + Gemini): accuracy 0.818 on answerable items with no wrong answers
  (the rest abstained), against 0.545 without the filter.
- **A regression gate runs in CI** on a 48-item split kept apart from the test set: it blocks a change
  that removes the version filter ([calibration](docs/results/gate_calibration.md)).

Method, CIs and error analysis: [technical report](docs/reports/RAG_technical_report.md).

## How it works

```mermaid
flowchart LR
    UI["React UI"] --> API["FastAPI"] --> VF["version filter"] --> RET["BM25 | dense | hybrid RRF<br/>+ cross-encoder or ColBERT rerank"]
    RET --> AUD{"privacy audit"} --> GEM["Gemini"] --> CHK{"citations valid?"}
    CHK -->|yes| ANS["cited answer"]
    CHK -->|no| ABS["abstain"]
    AUD -->|blocked| ABS
```

- **Corpus:** pinned DuckDB docs 1.2-2.0 (31,438 chunks), rebuilt byte for byte from committed
  manifests.
- **Benchmark:** five question types with answers anchored to verbatim evidence spans and
  automatically mined wrong-version hard negatives; hand-reviewed and frozen into leakage-free splits.
- **Answering:** Gemini answers only from retrieved passages, must cite them, and abstains otherwise.

## Quickstart

Needs [uv](https://docs.astral.sh/uv/) (it installs Python 3.12) and Node 24 for the UI; no GPU.

```bash
git clone https://github.com/Manish7685/Version-Aware-RAG.git && cd Version-Aware-RAG
uv sync --locked
uv run vrag corpus fetch && uv run vrag corpus releases fetch   # pinned sources
uv run vrag corpus build && uv run vrag index build --methods bm25,dense
(cd frontend && npm ci && npm run build)
uv run vrag serve                                               # http://127.0.0.1:8000
```

Search and version comparison need no key; `/answer` needs `VRAG_GEMINI_API_KEY`. Step-by-step
reproduction: [`REPRODUCE.md`](REPRODUCE.md).

## Documentation

| | |
|---|---|
| [Technical report](docs/reports/RAG_technical_report.md) | Method, full results, error analysis, CI gate |
| [`REPRODUCE.md`](REPRODUCE.md) · [`DEVELOPMENT.md`](DEVELOPMENT.md) | Fresh clone to reported numbers · commands, CLI, API |
| [Limitations](docs/LIMITATIONS.md) | Scope decisions and limitations |
| [Benchmark datasheet](docs/benchmark/datasheet.md) | Composition, review and splits |
| [Architecture](docs/architecture.md) · [Design](docs/design/RAG-M1_design.md) | Diagrams · hypotheses and protocol |

## Limitations

- Small benchmark: 25 test items plus a 33-item extension, so CIs are wide.
- Items were drafted with Gemini and reviewed by the author with AI assistance, not by independent
  annotators.
- The fine-tuned embedder pipeline exists but no model was trained.
- Local Docker is the only deployment.

## About this repository

This public repository is a single-snapshot release; development happened in a private repository,
so commit hashes and decision ids cited in the docs refer to that history. Parts of the code and docs
were written with AI coding assistants under the author's direction; the author made every design,
review and acceptance decision, and the numbers come from the documented evaluation commands.

## License

Code and documentation: [MIT](LICENSE). Third-party material keeps its own licence; see
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
