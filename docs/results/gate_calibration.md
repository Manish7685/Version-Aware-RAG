# Gate calibration (ci-gate split (V2))

Items: 45 retrieval-eligible, of which T2: 3. Thresholds are the design §6.3 values scaled by the D5 rule (`gate.tolerances`); changing them needs owner approval (IR-9).

## Granularity

| Metric | τ | C | one item moves the mean by | items to reach τ | items to reach C | one item can block |
|---|---|---|---|---|---|---|
| ndcg@10 | 0.020 | 0.050 | 0.0222 | 0.9 | 2.2 | no |
| recall@10 | 0.067 | 0.156 | 0.0222 | 3.0 | 7.0 | no |
| recall@10_t2 | 0.050 | 0.100 | 0.3333 | 0.1 | 0.3 | not gated |
| vcr@10 | 0.020 | 0.050 | 0.0222 | 0.9 | 2.2 | no |

(For continuous metrics such as nDCG@10 and VCR@10, one item can move the mean by at most this amount.)

## Scenarios (design §6.4)

| Scenario | Expected | Outcome | As expected | nDCG@10 R̄ | Recall@10 R̄ | T2 Recall@10 R̄ | VCR@10 R̄ |
|---|---|---|---|---|---|---|---|
| neutral: unchanged production retriever | PASS | **PASS** | yes | +0.0000 (PASS) | +0.0000 (PASS) | +0.0000 (not gated) | +0.0000 (PASS) |
| benign: RRF k = 50 | PASS_OR_WARN | **PASS** | yes | +0.0048 (PASS) | +0.0222 (PASS) | +0.0000 (not gated) | +0.0000 (PASS) |
| benign: RRF k = 70 | PASS_OR_WARN | **PASS** | yes | +0.0002 (PASS) | +0.0000 (PASS) | +0.0000 (not gated) | +0.0000 (PASS) |
| benign: fusion depth 80 | PASS_OR_WARN | **PASS** | yes | -0.0017 (PASS) | +0.0000 (PASS) | +0.0000 (not gated) | +0.0000 (PASS) |
| injected: version filter removed | BLOCK | **BLOCK** | yes | +0.3053 (BLOCK) | +0.1944 (BLOCK) | +0.0833 (not gated) | +0.7800 (BLOCK) |
| benign: RRF k = 1, depth 10 | PASS_OR_WARN | **PASS** | yes | -0.0256 (PASS) | +0.0222 (PASS) | +0.0000 (not gated) | +0.0000 (PASS) |
| injected: RRF degraded (fusion depth 3) | BLOCK | **BLOCK** | yes | +0.0331 (WARN) | +0.0667 (BLOCK) | +0.0000 (not gated) | +0.0000 (PASS) |
| injected: 10% of chunks deleted | BLOCK | **BLOCK** | yes | +0.0429 (WARN) | +0.1519 (BLOCK) | +0.1667 (not gated) | +0.0000 (PASS) |
| injected: weaker retriever (dense only) | BLOCK | **BLOCK** | yes | +0.0806 (BLOCK) | +0.1481 (BLOCK) | +0.0000 (not gated) | +0.0000 (PASS) |

R̄ is the mean per-item drop (positive = worse; for VCR, an increase).
