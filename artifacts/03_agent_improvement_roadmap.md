# Procurement Agent Improvement Roadmap

Status: Proposed delivery plan. Each phase produces a reviewable PR, component specification, and verification handoff before implementation continues to the next phase.

## Purpose and baseline

Extend the existing PO and invoice controls with reproducible quality evaluation, operational diagnostics, private staging, a bounded investigation capability, and a measured feedback process. The source is the supplied `Procurement_Agent_Learning_Plan.md`, translated into production engineering deliverables and reconciled with the current repository.

The planning baseline is GitHub `main` at `b57f8d24e22f3b64ab2e26d07c3fcce6568d3811`. It includes the merged AP workflow, Control Tower, checkpointed review, receiving reservations, and QuickBooks adapter. This document records planned work. Existing CI results and historical sandbox checks are baseline evidence. Fresh execution and connected-provider verification belong to the phases below.

| Existing capability | Entry points |
| --- | --- |
| Atomic intake, SHA-256 deduplication, durable jobs and leases | `backend/api.py`, `backend/store.py` |
| Bounded PDF parsing and structured extraction | `backend/pdf_worker.py`, `backend/extraction.py`, `backend/contracts.py`, `backend/invoice_models.py` |
| Exact commercial reads and pre-filtered SOP retrieval | `backend/policy_evidence.py`, `mcp_server/repository.py` |
| Deterministic PO decisions and checkpointed reviewer actions | `backend/risk.py`, `backend/review_graph.py`, `backend/review_store.py`, `backend/review_worker.py` |
| Invoice identity, receipt-backed matching and reservations | `backend/invoice_evaluation.py`, `backend/invoice_matching.py`, `backend/ap_store.py`, `backend/ap_workflow.py` |
| QuickBooks posting, independent attachment recovery and audit | `backend/qbo_client.py`, `backend/qbo_posting.py`, `backend/ap_post_worker.py` |
| Queue, comparison inspector and review UI | `frontend/components/`, `frontend/app/api/procurement/[...path]/route.ts` |

## Delivery sequence

| Phase | Outcome | Dependency |
| --- | --- | --- |
| 0 | Reproduced baseline and documented recovery behavior | Existing checkout and disposable PostgreSQL |
| 1 | Versioned evaluation dataset, frozen replay and quality baseline | Phase 0 |
| 2 | Diagnosable private staging with exercised recovery | Phase 1; hosting and secrets configuration |
| 3 | Read-only SKU investigation with constrained tool selection | Phase 1 benchmark and Phase 2 staging |
| 4 | Reviewer corrections linked to a measured candidate improvement | Phase 3 |
| 5 | Release decision, reproducible evaluator and verified handoff | Phases 0–4 |

```mermaid
flowchart TD
    B["Reproduce current behavior"] --> E["Versioned benchmark and replay"]
    E --> S["Private staging and diagnostics"]
    E --> A["Bounded SKU investigation"]
    S --> A
    A --> F["Reviewed feedback and candidate comparison"]
    E --> G["Release gates"]
    S --> G
    F --> G
    G --> R["Promote or retain baseline"]
```

## Engineering boundaries

- Compute money, price variance, quantities, capacity, and threshold decisions in deterministic Python using exact decimal values. Keep authoritative commercial facts in exact SQL.
- Use pgvector only for unstructured SOP text, after SQL eligibility filters for active status, category, region, effective date and embedding space. Keep catalog and alias records in exact SQL.
- Preserve asynchronous acceptance, transactional job creation, lease fencing, checkpoint recovery, invoice uniqueness, and independent Bill and attachment confirmation.
- Retain the OpenAI-compatible generation adapter and `OPENAI_API_KEY` naming for the configured DeepSeek provider. Version the actual provider, model, prompt, and embedding configuration in evaluation manifests.
- Treat source documents and tool responses as untrusted evidence. Enforce permissions, scope, and tool budgets in application code.
- The Phase 3 proposal extends ADR 002 beyond PDF extraction and dispute drafting to a read-only investigation. Record this as a scoped ADR amendment in that phase's PR. Keep the experiment in shadow until its evidence and promotion gates pass. The model cannot publish aliases, select authoritative prices, reserve quantities, approve a case, or invoke QuickBooks writes.
- Keep documentation under `artifacts/` client-facing. Preserve the existing business problem statement. Use component specifications, ADRs, verification records and operational runbooks.

## Phase 0 — Baseline reproduction and recovery verification

### Architecture and scope

Follow one PO and one invoice through API receipt, durable job, extraction, evidence, decision, checkpoint, review projection and audit. Trace the posting handoff separately. Identify which process owns each transition and what its durable completion record is.

### Deliverables

- Add `artifacts/runbooks/baseline_reproduction.md` with PO and invoice sequence diagrams, fixture expectations, code entry points and SQL inspections.
- Record the distinct roles of SHA-256, run ID, thread ID, job ID, lease token, invoice identity, Bill ID and attachment ID.
- Exercise all six existing demo documents. Keep each scenario's data isolated when approval or allocation changes later expectations.
- Verify one duplicate upload, an interrupted review resumed after worker restart, and the existing simulated lost-Bill and lost-attachment response tests.
- Record observed outcomes, relevant versions and any reproduced defects. Resolve material baseline defects through focused fixes before establishing the benchmark.

### Contracts and failure modes

The checkpoint records graph progress. Run and job tables record API status and queued work. Audit entries and confirmed external IDs record business effects. The runbook must describe reconciliation when one of these advances before another. It must distinguish a queued invoice, a posted Bill, and confirmed PDF attachment.

### Verification and exit gate

Use existing entry points:

```bash
docker compose up --build
TEST_DATABASE_URL=postgresql://procurement:procurement@127.0.0.1:5432/procurement \
  python -m pytest -q seed/tests mcp_server/tests backend/tests
```

Exit when every demo document has an observed, explained outcome and the duplicate, checkpoint restart, and external-response recovery scenarios have reproducible evidence. Live model and QuickBooks checks must be identified separately from simulated tests.

## Phase 1 — Quality baseline and deterministic replay

### Architecture and scope

Introduce a versioned `evals/` dataset and runner around existing extraction, evidence and decision interfaces. Frozen replay evaluates captured facts and tool responses without depending on current database contents or external services. Connected extraction is an explicit mode with measured provider usage.

### Deliverables

- Add approximately 30 synthetic or reviewed and sanitized cases, covering unfamiliar digital PDF layouts, invoice and statement classification, thresholds, absent or conflicting evidence, policy scope, partial receipts, re-exported invoice identities, and ambiguous references.
- Split development and held-out cases by layout or scenario family. Maintain provenance and reviewer-approved expected results for every case.
- Implement separate extraction, evidence/decision, and workflow/write-boundary evaluation layers. Reuse existing business rules and retain database integration tests for concurrency and recovery.
- Save benchmark manifests and reports with counts and denominators. Run a small connected extraction set on varied layouts and record tokens, latency, failures and cost when available.
- Add `artifacts/components/11_evaluation_and_replay.md` and `artifacts/runbooks/evaluation_and_replay.md`.

### Contracts and failure modes

Each case includes its ID, scenario family, document digest or stable fixture reference, expected fields and page references, policy as-of date, catalog and PO/receipt snapshots, recorded tool results, expected findings, approval eligibility and tier, and allowed external effects. The execution manifest adds code revision, dataset version, model and prompt revisions, tool contracts and embedding version.

Reject incomplete snapshots, incompatible replay schemas, stale expected revisions and invalid source references. Prevent replay from reaching real write endpoints. Mark provider failures and skipped live cases explicitly. Freeze held-out labels to prevent tuning against the acceptance set.

### Verification and exit gate

Deliver one documented offline evaluation command and a separate opt-in connected command. These commands and their module names are to be introduced by this phase. Verify replay repeatability, frozen evidence, layer-specific failure attribution, and report denominators.

Release gates require zero unsupported approvals and zero duplicate Bills in the relevant evaluated safety cases. Report extraction accuracy, citation correctness, missed findings, false blocks and unsupported alias suggestions separately. Approve baseline quality targets and cost budgets after inspecting the measured baseline and before candidate promotion.

## Phase 2 — Operational visibility and private staging

### Architecture and scope

Join API, job, model, tool, checkpoint and external-write diagnostics using existing durable identifiers. Extend optional Langfuse observations and add operational signals that remain available when tracing is disabled. Deploy a private staging environment with explicit migrations and access controls.

### Deliverables

- Add structured correlation fields and model/prompt versions, stage durations, tool outcomes, token usage and measured cost where available.
- Measure queue age, worker heartbeat, lease expiry, retries, stage failures, blocked approvals and unresolved Bill or attachment outcomes. Define alert thresholds from the baseline and verify notification delivery.
- Deploy frontend, FastAPI, MCP, extraction and review workers, and PostgreSQL with pgvector. Enable the posting worker only in a separately configured QuickBooks sandbox environment.
- Add access protection for multipart uploads, run and evidence reads, audit reads, duplicate testing and posting retries. Test authorization through both FastAPI and the Next.js proxy. Keep PostgreSQL and MCP on private network paths and use separate staging secrets.
- Add isolated synthetic clean and exception-resume checks, explicit migration checks, backup/restore and rollback procedures, and checkpoint compatibility checks.
- Add `artifacts/components/12_observability_and_staging.md` and `artifacts/runbooks/staging_operations.md`.

### Contracts and failure modes

Telemetry carries run, thread, job, lease-attempt and stage identifiers. Default telemetry excludes document text, credentials and OAuth values. Missing token accounting produces an unavailable field instead of an estimated charge presented as measured cost.

The deployment contract names service versions, migration revision, secret references, access scope, health checks and rollback target. Stalled-worker detection must distinguish an idle queue from pending work without progress. A rollback must account for active checkpoints and migrations already applied.

### Verification and exit gate

Add tests for unauthenticated and unauthorized route access, trace-disabled behavior, correlation completeness, stalled work, migration failure, and resume across a deployment. Run fixture staging smoke checks first. Stop and restart a review worker to verify alerts and recovery. Restore a disposable backup and execute the rollback runbook.

Separately verify one actual QuickBooks sandbox Bill, native PO line link, original PDF, local audit and duplicate replay with unchanged Bill count. The existing QBO CLI provides connection and PO sync; matching receipts are required in the same realm. Exit with staging reachable through its access gate, a demonstrated failure diagnosis, and independently recorded sandbox effects.

## Phase 3 — Bounded vendor SKU investigation

### Architecture and scope

Investigate an unknown vendor SKU through a small set of read-only, vendor-scoped cross-reference tools. Compare the existing exact workflow, a one-shot model with the same admissible facts, and an agent whose next permitted lookup depends on earlier evidence.

### Deliverables

- Add versioned vendor alias and supporting-source records with vendor, SKU, unit, effective dates, status and source identifiers. Seed confirmed aliases, misleading matches, superseded records and unresolved cases.
- Expose allowlisted investigation tools for exact alias lookup, scoped catalog candidates, and supporting cross-reference retrieval. Enforce vendor and date scope before returning candidates.
- Implement a bounded investigation graph with a typed proposal, tool argument validation, time and call budgets, repeat-call detection, and deterministic termination or abstention.
- Add a reviewer-visible proposal and evidence references. Keep the authoritative invoice/PO finding blocked until an authorized reviewer creates a valid exact mapping through a separate audited action.
- Record the ADR amendment for the proposed LLM boundary extension and add `artifacts/components/13_sku_investigation.md`.

### Contracts and failure modes

The proposal contains a stable proposal ID and revision, source run, vendor, observed SKU and unit, candidate canonical SKU, source IDs, unresolved questions, investigation termination reason and evidence history. Record confidence only as diagnostic metadata.

Validate that every cited source was returned by an allowed tool, belongs to the vendor, is effective for the case, and supports the candidate's unit. Reject fabricated IDs, cross-vendor candidates, expired aliases and conflicting sources. Budget exhaustion and model errors produce an unresolved proposal and retain the blocked case. A revised proposal invalidates approval of its earlier revision.

### Verification and exit gate

Use the Phase 1 runner for all three approaches on identical admissible evidence. Measure supported proposals, incorrect links, appropriate abstention, tool calls, latency and cost. Add adversarial source instructions, repeated tool calls, invalid arguments, conflicting sources, scope violations and timeout cases.

Exit when a recorded trace demonstrates evidence-dependent tool selection, unsupported proposals cannot enter exact matching, and shadow comparison explains whether the agent improves on the simpler approaches. Retaining the existing approach is a valid result when the added complexity has no measured benefit.

## Phase 4 — Structured feedback and candidate improvement

### Architecture and scope

Capture reviewer corrections against immutable evidence and proposal revisions. Promote selected, reviewed examples into a versioned development dataset. Use one observed failure pattern to create and compare a candidate implementation.

### Deliverables

- Add feedback fields for source run, proposal and evidence revisions, reviewed decision, corrected value or result, supporting source IDs, reason, reviewer identity and timestamp. Sample accepted proposals as well as rejected and corrected ones.
- Add a review and sanitization step before examples enter evaluation datasets. Preserve source provenance and the held-out split.
- Change one layer at a time, such as alias eligibility, prompt instructions, tool selection or document handling. Version the candidate and its configuration.
- Compare baseline and candidate, run the candidate in staging shadow mode, and record a promotion or rejection decision with rollback conditions.
- Add `artifacts/components/14_feedback_and_improvement.md` and a concise measured improvement report under `artifacts/verification/`.

### Contracts and failure modes

Feedback must reference the actual revision reviewed. Reject stale corrections and prevent duplicate submissions from creating multiple dataset examples. A corrected amount cannot bypass financial validation. A feedback record alone cannot publish an alias, change policy thresholds or authorize a Bill.

Keep candidate results isolated from live business actions during shadow execution. Preserve held-out cases and historical benchmark results so an improvement remains reproducible.

### Verification and exit gate

Test feedback idempotency, revision conflicts, source validation, sanitization and dataset lineage. Re-run development and held-out benchmarks and the existing financial, authorization and replay safety tests. Publish counts and denominators, regressions, cost and latency differences, and unresolved failure classes.

Exit when one reviewer correction can be followed through an evaluation case, a candidate comparison, shadow results and a documented release or rejection decision.

## Phase 5 — Release acceptance and evaluator handoff

### Architecture and scope

Assemble the verified workflows, benchmark, operational evidence and investigation comparison into a repeatable release. Keep local fixture, connected-provider, private staging and QuickBooks sandbox results identifiable in the acceptance record.

### Deliverables

- Update README, system architecture and ADRs to match implemented behavior and the selected investigation approach.
- Finalize one-command local startup, the offline benchmark entry point, environment examples, CI checks and the verification runbook.
- Add a release record containing code and dataset revisions, environment configuration references, test evidence, known limitations, the shadow decision and rollback target.
- Prepare a short product walkthrough covering a clean case, a held exception with evidence, a recovered workflow, the confirmed sandbox effect, and measured baseline/candidate results.
- Add `artifacts/runbooks/release_acceptance.md` and `artifacts/verification/release_acceptance_report.md` when actual acceptance evidence is available.

### Contracts and failure modes

The release manifest binds one code revision to dataset, prompt, model, tool and migration versions. Retain environment and credential references without embedding secret values. A partial live check, skipped provider run, missing attachment or unresolved posting outcome keeps that acceptance item open. Keep deployment rollback and data restoration as separately verified operations.

### Verification and exit gate

From a clean checkout, execute local startup and the offline benchmark. Re-run staging access, synthetic clean, exception-resume and recovery checks. Verify the separately connected sandbox Bill and attachment and repeat the document without another Bill. Check approval safety, evidence eligibility and unsupported-alias gates before promotion.

Exit with a reproducible evaluator, observed staging recovery, confirmed sandbox records, and one measured improvement decision. A failed candidate gate retains the last accepted baseline.

## Phase handoff and documentation discipline

Before implementation, explain the phase's architecture, input/output contracts, failure modes and chosen pattern. During implementation, reuse existing adapters and state contracts, add migrations for additive schema changes, and test the financial or recovery behavior affected. After implementation, update the component specification and runbook, provide exact verification commands and measured outcomes, open the phase PR, and pause for confirmation before starting the next phase.

The paths proposed above reserve the next component numbers. Create each component document with Purpose & Scope, Data Contracts / Schemas, Invariants & Edge Cases, and Verification Commands. Keep proposed functionality and completed verification distinct. Preserve earlier migration files and the business problem statement.

## Dependencies and decisions to resolve during delivery

| Dependency or decision | First required | Resolution |
| --- | --- | --- |
| Disposable PostgreSQL with pgvector | Phase 0 | Verify isolation from any retained demo or live data. |
| Live generation key and approved model budget | Phase 1 connected suite | Configure externally and record the actual model and measured usage. |
| Hosting account, staging access mechanism and deployment budget | Phase 2 deployment | Select before provisioning; prepare deployable configuration and local checks independently. |
| Current Intuit sandbox OAuth credentials and receiving facts | Phase 2 connected proof | Reconnect the sandbox and verify the same realm across PO, receipt, invoice and posting records. |
| Investigation tool, time and cost budgets | Phase 3 | Set finite limits in configuration and test each limit. |
| Explicit alias publication authority and revision rules | Phase 3 | Document the role, reviewed source and audited exact-record update. |
| Candidate quality, cost and latency targets | Phase 1 baseline, applied in Phases 3–5 | Set targets before candidate promotion and report both accepted and failed gates. |
