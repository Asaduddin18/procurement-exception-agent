# Bounded SKU investigation

## Purpose & Scope

Supplier documents may print a vendor part number missing from the exact catalog. Phase 3 gives a reviewer a way to find a scoped cross-reference and evaluate its source. It runs in shadow. A separately confirmed alias is stored for future promotion, and the existing PO or invoice remains blocked.

```mermaid
flowchart TD
    E["Blocked document line"] --> S["Vendor and unit scope from the run"]
    S --> T["Read-only evidence lookups"]
    T --> C{"Do the cited sources agree?"}
    C -->|Yes| P["Versioned suggestion"]
    C -->|No| U["Unresolved proposal"]
    P --> R["Reviewer confirms exact alias"]
    R --> A["Separate alias and audit records"]
```

## Data Contracts / Schemas

Migration 011 adds versioned source records, the latest proposal per run and line, and reviewed aliases. Proposal ID is stable per line. Audit records preserve earlier revisions and who submitted or confirmed them. Current sources are scoped to exact vendor, original SKU, unit, the decision date, and a compatible catalog item. Effective windows use an inclusive start and exclusive end. The latest applicable inactive version suppresses its earlier versions.

| Tool | Input | Output |
| --- | --- | --- |
| Aliases | Server-owned scope | Verified exact aliases |
| Candidates | Server-owned scope | Scoped canonical SKUs and source IDs |
| Sources | IDs previously returned by Candidates | Versioned records and supporting references |

The fixture selector is deterministic. The opt-in DeepSeek selector uses the same typed actions and shadow graph. The three lookups are private to the graph and use a PostgreSQL read-only transaction to load the scoped snapshot. The model sees neither prices nor writable tools. The API accepts only a document line number for investigation and the proposal ID and revision for confirmation.

## Invariants & Edge Cases

The graph allows at most four read calls, 12 eligible records, and eight seconds of execution. Repeated calls, invalid IDs, timeouts, unsupported citations, and conflicting verified records produce an unresolved proposal. Unverified hints may enter the read-only trace. A suggestion needs a verified source that the agent actually retrieved, and competing verified records block a suggestion even if the model chose to omit them.

Confirmation requires a reviewer, the current proposal revision, a still-open exception and revalidated evidence. The database serializes proposal and confirmation writes with the run lock. An existing resolution or alias prevents another confirmation. Existing exact matching is unchanged while the experiment runs in shadow.

## Verification Commands

```bash
python -m evals --sku --report /tmp/procurement-sku.json
python -m pytest -q backend/tests/test_sku_investigation.py
```

For the database test, set `TEST_DATABASE_URL` to the disposable PostgreSQL test server. For the live comparison, configure the existing DeepSeek key as `OPENAI_API_KEY` and run `python -m evals --sku --connected`. CI runs the offline comparison and the actual Control Tower workflow using fixture mode.

For a hands-on demo, upload `seed/sample_pdfs/PO-2026-421_Unknown_SKU.pdf` to the Control Tower. Open the exception, enter a reviewer token and click **Investigate line 1**. Expect `VLV-X316 → SS-316 Valve (EA)` and source `apex-current:2`. Click **Confirm exact alias** to store the reviewed mapping. The approval block should remain in place.
