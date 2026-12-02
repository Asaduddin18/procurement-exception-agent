# Phase 4 feedback and candidate evaluation

## Findings

Phase 3's fixture investigator took 13 sequential lookups across six cases and matched the result of reading the same evidence in one pass. Phase 4 changes only the selector layer. The candidate checks verified scoped facts as a bundle and retains the existing citation gate.

| Six frozen SKU cases | Bounded baseline | Verified bundle candidate |
| --- | ---: | ---: |
| Correct results | 6/6 | 6/6 |
| Incorrect links | 0 | 0 |
| Logical lookups | 13 | 6 |
| Provider calls | 0 | 0 |

The seven fewer lookups represent a 54% reduction in logical steps. Both selectors already read the scoped snapshot in one database query. Timings in the JSON report describe local in-process fixture execution. A local sample took 15.46 ms in total for the bounded graph and 0.01 ms for the bundle. Neither used a provider or incurred model charges.

The correction integration case injects an abstention despite a valid cross-reference, then accepts the reviewer’s exact correction. The CI artifact contains the sanitized development case, including the missed result and the reviewer label, and the report that replays it. The verified bundle proposes the corrected SKU on the replay. This is a reproduced synthetic failure, not a measured production or DeepSeek failure rate.

## Release decision

Keep the candidate in shadow. The small corpus validates the cheaper route on synthetic cases and protects against regression. Provider quality, live latency and behavior across more vendor evidence remain unmeasured. Disable shadow with `PROCUREMENT_SKU_SHADOW=0` if comparison events are misleading or add operational overhead.
