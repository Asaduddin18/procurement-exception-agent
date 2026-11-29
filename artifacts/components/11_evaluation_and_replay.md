# Evaluation and deterministic replay

## Purpose & Scope

Establish a versioned quality baseline for PO and invoice decisions. The benchmark exercises the existing risk gate and invoice matcher with synthetic, frozen facts. A separate connected mode measures DeepSeek extraction from synthetic PDFs. PostgreSQL integration tests observe durable workflow and posting behavior with mocked QBO.

| Layer | Input | Execution | Output |
| --- | --- | --- | --- |
| Document | Five digital PDFs and independently transcribed labels | Production PDF parser, typed document schema and page checks. Connected mode also calls the production extractor. | Page checks, field differences, latency and provider usage when available |
| Decision | Validated document and frozen PO or invoice evidence | Production PO risk rules or invoice match and approval decision | Finding counts, citations, approval eligibility, tier and expected posting handoff |
| Workflow | Isolated PostgreSQL and fixed integration scenarios | Existing workflow, retrieval and posting tests | Pass, failure and skip counts including checkpoint recovery, re-export deduplication and lost QBO responses |

## Data Contracts / Schemas

`evals/v1/cases.py` defines 30 cases. Each supplies a stable ID, scenario family, split, document, evidence, expected findings, reviewer tier, approval eligibility and allowed posting handoff. PO evidence freezes the validated inputs that the MCP collector would supply to the risk gate. AP evidence freezes PO lines, catalog prices, received quantities and prior allocations. A case with a PDF references its layout and page labels. The manifest binds case and PDF digests to dataset v1.

All data is synthetic. `evals/v1/documents.py` records PDF provenance and regenerates the checked-in files. Development and held-out cases are separated by scenario or layout family. Expected outcomes are explicit and checked in for reviewer inspection. A benchmark run records the Git revision, relevant module fingerprints, policy date and configured extraction mode. Module fingerprints capture the version of the adapter and its prompts even if the working tree has uncommitted edits.

## Invariants & Edge Cases

Replay has no database or provider dependency. A digest mismatch aborts the run. Typed snapshots reject missing required AP quantities and ineligible policy citations fail before evaluation. The PostgreSQL layer exercises actual SQL policy eligibility. Replay compares frozen inputs downstream of retrieval.

Connected predictions are compared to independently transcribed labels. The decision layer always runs from frozen labels so a model error stays attributable to extraction. The report distinguishes failed and skipped provider calls and gives the field denominator for completed calls. Cost remains unavailable when the provider does not return a measured charge.

Offline posting eligibility records the expected handoff. The workflow suite checks actual job and Bill behavior against a local mock. A clean invoice can produce one Bill. Re-exported invoices, blocked documents and ambiguous retry outcomes may not produce duplicates. Future/live sandbox evidence requires its own verification.

## Verification Commands

```bash
python -m evals --report /tmp/procurement-replay.json
python -m evals --split held-out
python -m pytest -q evals
```

See [the verification runbook](../runbooks/evaluation_and_replay.md) for connected extraction and PostgreSQL workflow checks.
