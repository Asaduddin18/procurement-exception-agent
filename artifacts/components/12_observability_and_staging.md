# Observability and private staging

## Purpose & Scope

Operators can follow an intake receipt through extraction, review and QuickBooks posting using the run ID. Queue diagnostics operate from PostgreSQL even when Langfuse is disabled. The private staging deployment is a single Docker Compose host with a gateway bound to loopback, reachable remotely through an authenticated SSH tunnel.

```mermaid
flowchart TD
    B["Operator browser through SSH tunnel"] --> G["Gateway authenticates operator"]
    G --> F["Control Tower"]
    F -->|"Server-only service credential"| A["FastAPI"]
    A --> D["PostgreSQL"]
    W["Workers and checkpoint recovery"] --> D
    W --> M["Private MCP"]
    A --> L["Structured events"]
    W --> L
    D --> O["Queue health check"]
```

The reviewer credential still determines whether a user can resolve or retry a run. Gateway login grants access to the staged workspace. Use a dedicated workspace for each access boundary.

## Data Contracts / Schemas

| Signal | Contract |
| --- | --- |
| API receipt | Event name, run ID, thread ID and whether intake queued or deduplicated |
| Worker stage | Run ID, job ID, attempt, duration and outcome. Review spans also carry the graph thread ID. |
| Model call | Model ID, SHA-256 of exact prompt, attempt, duration, outcome and available input/output tokens. Cost is null. |
| MCP call | Tool name, duration and outcome joined by the worker context |
| Posting confirmation | Run and job IDs, attempt and confirmed Bill and attachment flags. Durable IDs remain in audited business records. |
| Worker heartbeat | Worker kind and last completed poll heartbeat. A kind represents the active worker pool. |
| Queue snapshot | Age and count of runnable jobs, expired leases, queued retries, failures, blocked approvals, unresolved Bills and missing attachments |

The service credential is attached server-side by the Next.js proxy. Review actions use a separate reviewer header through the browser and a bearer credential at FastAPI. Readiness returns only a status code. The API verifies the staging service token before reading intake bodies or serving run data.

## Invariants & Edge Cases

- The overlay removes host bindings for PostgreSQL, FastAPI and the frontend. FastMCP remains inside the Compose network. The gateway listens on host loopback. Transport from a remote browser is encrypted by SSH.
- Stage context is scoped to one job attempt and survives asynchronous calls within that attempt. Logs contain IDs, counters and outcomes. Document text, prompts, request bodies, reviewer notes, OAuth values and lease credentials are excluded.
- A worker heartbeat is written at most every 10 seconds from the polling loop. A runnable queue older than 150 seconds with an absent or stale heartbeat signals a stalled worker. A fresh heartbeat with the same backlog signals an aged queue. An idle queue can have an absent worker.
- Expired leases and failed jobs produce alerts immediately. The QuickBooks backlog remains visible in fixture mode, with posting alerts enabled only for an intentional sandbox run.
- Migration 010 adds worker heartbeats. Applied migrations are checked against their recorded checksums. A previous image can leave the additive table in place. Test pending checkpoint compatibility before promoting an image rollback.
- The staged dataset is synthetic, with fixture extraction and embeddings by default. QBO posting requires the explicit `staging-qbo` profile and sandbox credentials for the same realm as the purchase and receipt records.

## Verification Commands

```bash
python -m pytest -q backend/tests/test_operations.py seed/tests/test_database.py
bash ops/staging/smoke.sh
```

The smoke script needs a fresh staged fixture stack. It checks the access boundaries, clean PO, stopped review worker, resumed checkpoint and restored database. See the [operations runbook](../runbooks/staging_operations.md).
