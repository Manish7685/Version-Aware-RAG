# Effect of the version filter (generated)

Split: pooled: frozen test split (22 answerable) + frozen extension split (32 answerable). paired cluster bootstrap (a T2 set is one cluster), filtered minus unfiltered; two-sided p-values Holm-corrected over 15 comparisons (5 methods x 3 metrics, alpha 0.05). VCR@10 is descriptive: 0 when filtered by design.

| Method | Metric | Unfiltered | Filtered | Change [95% CI] | p (raw) | Holm | items better / tied / worse |
|---|---|---|---|---|---|---|---|
| bm25 | mrr@10 | 0.398 [0.296, 0.510] | 0.722 [0.610, 0.833] | +0.324 [+0.245, +0.406] | < 0.0001 | yes | 33 / 21 / 0 |
| bm25 | recall@10 | 0.668 [0.541, 0.796] | 0.806 [0.686, 0.922] | +0.137 [+0.060, +0.233] | < 0.0001 | yes | 9 / 45 / 0 |
| bm25 | ndcg@10 | 0.265 [0.210, 0.323] | 0.532 [0.448, 0.618] | +0.267 [+0.210, +0.329] | < 0.0001 | yes | 42 / 12 / 0 |
| dense | mrr@10 | 0.279 [0.200, 0.361] | 0.613 [0.496, 0.729] | +0.334 [+0.245, +0.423] | < 0.0001 | yes | 33 / 21 / 0 |
| dense | recall@10 | 0.582 [0.455, 0.710] | 0.713 [0.593, 0.827] | +0.131 [+0.057, +0.215] | < 0.0001 | yes | 10 / 44 / 0 |
| dense | ndcg@10 | 0.230 [0.180, 0.285] | 0.480 [0.409, 0.553] | +0.250 [+0.204, +0.298] | < 0.0001 | yes | 45 / 9 / 0 |
| hybrid | mrr@10 | 0.337 [0.253, 0.427] | 0.715 [0.608, 0.821] | +0.378 [+0.284, +0.473] | < 0.0001 | yes | 36 / 18 / 0 |
| hybrid | recall@10 | 0.637 [0.512, 0.764] | 0.847 [0.737, 0.942] | +0.210 [+0.113, +0.321] | < 0.0001 | yes | 15 / 39 / 0 |
| hybrid | ndcg@10 | 0.258 [0.209, 0.311] | 0.550 [0.475, 0.625] | +0.292 [+0.237, +0.349] | < 0.0001 | yes | 45 / 9 / 0 |
| late | mrr@10 | 0.391 [0.298, 0.488] | 0.705 [0.611, 0.802] | +0.314 [+0.240, +0.392] | < 0.0001 | yes | 38 / 16 / 0 |
| late | recall@10 | 0.698 [0.574, 0.815] | 0.895 [0.821, 0.962] | +0.198 [+0.112, +0.291] | < 0.0001 | yes | 15 / 39 / 0 |
| late | ndcg@10 | 0.286 [0.233, 0.342] | 0.550 [0.488, 0.618] | +0.264 [+0.218, +0.314] | < 0.0001 | yes | 49 / 5 / 0 |
| rerank | mrr@10 | 0.397 [0.308, 0.487] | 0.749 [0.641, 0.852] | +0.352 [+0.267, +0.438] | < 0.0001 | yes | 36 / 18 / 0 |
| rerank | recall@10 | 0.677 [0.553, 0.796] | 0.870 [0.764, 0.962] | +0.193 [+0.105, +0.298] | < 0.0001 | yes | 14 / 40 / 0 |
| rerank | ndcg@10 | 0.283 [0.235, 0.332] | 0.560 [0.488, 0.630] | +0.277 [+0.219, +0.335] | < 0.0001 | yes | 45 / 9 / 0 |

| Method | VCR@10 unfiltered | VCR@10 filtered |
|---|---|---|
| bm25 | 0.744 [0.696, 0.785] | 0.000 (by construction) |
| dense | 0.770 [0.746, 0.794] | 0.000 (by construction) |
| hybrid | 0.774 [0.743, 0.800] | 0.000 (by construction) |
| late | 0.744 [0.694, 0.786] | 0.000 (by construction) |
| rerank | 0.750 [0.709, 0.785] | 0.000 (by construction) |

Items per method: 54 in 51 clusters.
