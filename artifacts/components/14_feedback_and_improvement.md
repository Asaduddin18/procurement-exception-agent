# SKU reviewer feedback and candidate evaluation

## Purpose & scope

Turn reviewer decisions on SKU investigation into evidence for a controlled improvement. Reviewers can accept a suggestion, reject it or submit an exact correction with source IDs. Feedback records an evaluation label. Alias confirmation and document approval are separate actions.

```mermaid
flowchart TD
    P["Proposal and immutable evidence snapshot"] --> R["Reviewer records feedback"]
    R --> C["Operator reviews and exports a synthetic case"]
    C --> E["Compare baseline and candidate"]
    P --> S["Optional staging shadow comparison"]
    E --> D["Promotion decision"]
    S --> D
```

## Data contracts

The feedback endpoint records the run, proposal ID, proposal revision, SHA-256 of the exact evidence snapshot, decision, corrected SKU when applicable, supporting source IDs, reason, reviewer identity and database timestamp. Each proposal revision has its own snapshot. Existing proposals created before migration 012 gain a snapshot when investigated again.

The export command requires an explicit feedback ID and evidence consistency check. It currently exports only feedback for the bundled synthetic SKU PDF, identified by digest. The development case includes synthetic SKU and source tokens, the reviewed label, the observed baseline result, and hashed lineage. The operator inspects and explicitly chooses the feedback before export. Document text, reviewer identity, notes, original IDs and source prose are excluded. The case ID is derived from the proposal and evidence revision so separate feedback on the same revision maps to the same development case. The frozen SKU regressions and the original Phase 1 held-out split are retained.

## Invariants and edge cases

The API requires a reviewer credential and the current revision of an open run. An identical retry returns the existing feedback ID. A different submission by the same reviewer for the same revision returns a conflict. A correction needs a verified source for the exact candidate and scope. A rejected result can be recorded even when a verified match exists, but export excludes labels that disagree with the evidence. Feedback writes only its review and audit records.

The candidate, `verified-bundle-v1`, evaluates the scoped evidence as a bundle. It passes the same deterministic evidence gate as the baseline and abstains on conflicts, absent verified evidence and oversized evidence sets. When `PROCUREMENT_SKU_SHADOW=1`, staging logs the two outputs, comparisons and timings against the same revision. The actual proposal is the existing baseline result.

## Verify

From the repository root with the project Python environment active:

```bash
python -m evals.sku_candidate --report /tmp/procurement-sku-candidate.json
python -m pytest -q backend/tests/test_sku_feedback.py
python -m evals --split held-out
```

The integration test requires `TEST_DATABASE_URL` for a disposable PostgreSQL instance. It injects a synthetic missed match, records a reviewer correction, sanitizes and exports the case, and replays it through the candidate. CI also exercises feedback in the Control Tower and the comparison inside private staging.

To try the UI, enable `PROCUREMENT_SKU_SHADOW=1` before starting Compose, upload `seed/sample_pdfs/PO-2026-421_Unknown_SKU.pdf`, and investigate line 1 with a reviewer token. Open **Review SKU suggestion**, choose **Accept suggestion**, enter a reason, and record the feedback. The UI returns a feedback ID. Look for `SKU_CANDIDATE_SHADOW` and `SKU_FEEDBACK_RECORDED` in the audit.

To export the reviewed synthetic case, use a read-only database connection as the operator. In the Compose example the API container already has its connection configured, and the command uses a read-only transaction. Here `stage` is the Compose helper from the staging runbook.

```bash
stage exec -T api python -m backend.sku_feedback_export "$FEEDBACK_ID" > /tmp/reviewed-sku-case.json
python -m evals.sku_candidate --feedback-case /tmp/reviewed-sku-case.json
```

Disable the candidate by setting `PROCUREMENT_SKU_SHADOW=0` and recreating the API service. The evaluation record explains the promotion decision.
