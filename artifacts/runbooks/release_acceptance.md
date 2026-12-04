# Release acceptance and evaluator handoff

The acceptance record separates fixture behavior, connected model extraction, private staging, and QuickBooks sandbox effects. Record the tested commit and keep the replay reports together. A pending connected check remains open in the release record.

## Start from a clean checkout

Keep existing demo data separate by choosing a fresh Compose project. From the repository root:

```bash
docker compose -p procurement-release-demo up -d --build --wait
```

Use `docker-compose` in that command if your Mac has standalone Compose. Start Colima first if it supplies your Docker engine. With the default ports, open the [Control Tower](http://127.0.0.1:3000). If a port is already in use, set `FRONTEND_PORT`, `API_PORT`, or `POSTGRES_PORT` before starting. Use fixture settings from [the environment example](../../.env.example). Use the same database credentials whenever reusing a volume.

## Walk through the product

| Step | Action | Evidence to show |
| --- | --- | --- |
| Clean PO | Upload `PO-2026-420_Clean.pdf` | The $4,200 PO is approved automatically. |
| Held exception | Upload `PO-2026-419_Apex_Overcharge.pdf` | Line 3 has a $1,250 overcharge, the terms mismatch is cited, and approval requires a Finance Director. |
| Durable recovery | Follow the [staging recovery drill](staging_operations.md) | Stop review, queue the resolution, observe the stalled-worker signal, restart and confirm the same run completes. |
| Invoice controls | Upload `AP_DEMO_Clean.pdf` as an invoice, then repeat the upload | The run shows ordered, received and billed quantities, one approval and one receipt identity. Posting waits for a connected worker. |
| Sandbox effect | Follow the connected AP runbook below | Show the confirmed Bill, linked PO line, original PDF and audit reference. |
| Review feedback | Upload `PO-2026-421_Unknown_SKU.pdf`; investigate line 1 | Inspect the source, record feedback and show that approval remains blocked. |
| Candidate decision | Compare the 6 frozen SKU cases | Both approaches match 6/6 with zero incorrect links. The bundle uses 6 logical lookups versus 13. It stays in shadow. |

All PDFs are in [the fixture directory](../../seed/sample_pdfs).

## Reproduce the offline evidence

Install Python dependencies in your project environment, then run:

```bash
python -m pip install -r seed/requirements-test.txt -r backend/requirements.txt -r mcp_server/requirements.txt
python -m evals --report /tmp/procurement-replay.json
python -m evals.sku_candidate --report /tmp/procurement-candidate.json
python -m ops.release.manifest --replay /tmp/procurement-replay.json \
  --candidate /tmp/procurement-candidate.json --output /tmp/procurement-release-manifest.json
```

Expect 30 decision cases, five PDF checks, and zero unsupported approvals, missed findings or false blocks. The manifest records skipped workflow checks explicitly when you run without PostgreSQL. CI adds `--workflow` and replays the curated SKU correction. Its artifact includes the manifest, frozen replay, candidate report and sanitized correction. Browser and staging jobs publish their own evidence on the same revision.

## Verify connected paths

- **DeepSeek.** Configure `OPENAI_API_KEY` for DeepSeek, run `python -m evals --connected --report /tmp/procurement-connected.json`, and record field accuracy, failures and provider usage. Run `python -m evals --sku --connected` for a live selector comparison. Keep these reports distinct from fixture results.
- **QuickBooks.** Use a dedicated sandbox realm and follow the [connected AP walkthrough](ap_verification_and_demo.md#quickbooks-sandbox-walkthrough). Record the run ID, sandbox Bill ID, native PO line link, attachment ID and audit reference. Upload the identical PDF again and verify the original run is returned and the sandbox has exactly one Bill for that invoice. Keep the check open if a Bill, link, attachment or duplicate result cannot be confirmed.
- **Private staging.** Use the [staging runbook](staging_operations.md) for access, restart and restore. Record alert delivery and the target deployment revision separately. Before an application rollback, record the last accepted deployment revision and test pending checkpoint compatibility. A backup restore drills recovery of data. An application rollback drills the previous deployment and is recorded separately.

Review [the acceptance report](../verification/release_acceptance_report.md) before promoting the release. Stop the isolated demo with `docker compose -p procurement-release-demo stop` when finished.
