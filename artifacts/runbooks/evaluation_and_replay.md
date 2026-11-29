# Verify evaluation and replay

Use Python 3.11 or newer from the repository root and install the repository test dependencies.

```bash
python -m pip install -r seed/requirements-test.txt -r mcp_server/requirements.txt -r backend/requirements.txt
python -m evals --report /tmp/procurement-a.json
python -m evals --report /tmp/procurement-b.json
cmp /tmp/procurement-a.json /tmp/procurement-b.json
python -m evals --split held-out --report /tmp/procurement-held-out.json
python -m pytest -q evals
```

The full offline run checks 30 decisions and five PDFs. Check `summary` for zero decision failures, missed findings, false blocks and unsupported approvals. Three cases require a finding citation. Review individual `checks` and `findings` under `cases`. The held-out run is limited to the reserved scenario and layout families.

To verify the workflow boundary, point the test URL to a disposable PostgreSQL instance with pgvector and database creation permission. For a fresh Compose project using a separate port:

```bash
export COMPOSE_PROJECT_NAME=procurement-evaluation POSTGRES_PORT=55438
docker compose up -d --wait postgres
TEST_DATABASE_URL=postgresql://procurement:procurement@127.0.0.1:55438/procurement \
  python -m evals --workflow --report /tmp/procurement-workflow.json
docker compose stop postgres
```

Use `docker-compose` in place of `docker compose` on hosts that install the standalone command. The PostgreSQL run should report a passed workflow suite. It exercises policy scope, restart after checkpoint, invoice identity and QBO idempotency against mocked HTTP. A skip counts as incomplete for this run.

To verify connected extraction, load your DeepSeek API key into `OPENAI_API_KEY` through your shell or secret manager and opt in:

```bash
python -m evals --connected --report /tmp/procurement-connected.json
```

This sends five synthetic document text payloads to the configured DeepSeek model. Check each case for field differences, evidence pages, latency, provider model and token usage when returned. Review provider failures and missing usage separately. A nonzero exit means a gate or expected extraction field failed. Preserve the report with the dataset and code revision before changing prompts, rules or providers.
