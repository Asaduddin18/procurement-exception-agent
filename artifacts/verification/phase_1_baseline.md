# Phase 1 baseline verification

| Check | Observed outcome |
| --- | --- |
| Frozen decision replay | 30/30 passed |
| Synthetic PDF parsing and expected source page references | 5/5 passed |
| Missed findings, false blocks and unsupported approvals | 0 in the 30 frozen cases |
| Repeatability | Two full offline JSON reports matched byte for byte |
| Evaluator regression tests | 3/3 passed |
| PostgreSQL workflow and mocked QuickBooks | Covered by PR CI. The local sandbox denied PostgreSQL shared memory allocation. |
| Connected DeepSeek | Pending a configured extraction credential. Live field accuracy, latency and token measurements are unavailable. |

The frozen replay characterizes the checked-in dataset. The CI evaluation artifact records policy retrieval, checkpoint recovery, invoice deduplication and Bill recovery. Connected measurements are needed to establish a provider quality and cost baseline.
