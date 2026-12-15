# Effect of the version filter on answers (generated)

Split: frozen test split (owner-reviewed, V2). Method: hybrid. Same prompt, model and decoding in both runs; the prompt names the target version and each passage shows its own version. Only the retrieval filter differs.

| Metric | Unfiltered retrieval | Filtered retrieval |
|---|---|---|
| Answer accuracy (answerable) | 0.545 | 0.818 |
| Citation precision | 0.889 | 0.917 |
| Evidence recall | 0.375 | 0.625 |
| Over-abstention rate | 0.455 | 0.182 |
| Abstention precision | 0.231 | 0.429 |
| T2 version accuracy | 0.200 | 0.600 |
| T2 wrong-version rate | 0.000 | 0.000 |
| Cited passages from an incompatible version | 0.000 | 0 (by construction) |
| Answers citing at least one incompatible-version passage | 0 of 12 | 0 (by construction) |

Paired over 22 answerable items: both correct 12, only filtered correct 6, only unfiltered correct 0, neither 4. Exact two-sided sign test on the 6 disagreements: p = 0.031.

Unanswerable (T5) items abstained: unfiltered 3 of 3, filtered 3 of 3.

| Item | Type | Unfiltered | Filtered |
|---|---|---|---|
| dq-3213034c012e | T3 | abstained | correct |
| dq-6dad8743fc00 | T4 | abstained | correct |
| dq-6f13771ba044-1.5 | T2 | abstained | correct |
| dq-6f13771ba044-2.0 | T2 | abstained | correct |
| dq-bfafa501a58b | T1 | abstained | correct |
| dq-e83a93a1fbdb | T1 | abstained | correct |

With this few items the sign test has little power: a non-significant result is not evidence of no effect. Citation precision and the wrong-version citation share are computed per answer from stored citations.
