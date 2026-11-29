# Private staging operations

## Deploy

Run on a dedicated Docker Compose host with SSH access. Pin a reviewed Git revision for every deployment and record the prior revision. Compose must support the `!reset` and `!override` tags. Use a separate project name, volume and credentials from any other environment.

Generate a gateway bcrypt hash interactively.

```bash
docker run --rm -it caddy:2.10.2-alpine caddy hash-password
```

Create a mode-600 `.env.staging` file with `STAGING_USER`, single-quoted `STAGING_PASSWORD_HASH`, a random `PROCUREMENT_ACCESS_TOKEN` of at least 32 characters, separate `POSTGRES_PASSWORD` and `MCP_DB_PASSWORD`, and explicit `REVIEWER_CREDENTIALS_JSON`. Use the reviewer JSON shape in `.env.example`. Keep the plaintext gateway password separately. The fixture profile uses the seeded synthetic evidence.

```bash
export COMPOSE_PROJECT_NAME=procurement-staging
stage() { docker compose --env-file .env.staging -f docker-compose.yml -f docker-compose.staging.yml "$@"; }
stage up -d --build --wait
stage ps
stage exec -T postgres psql -U procurement -d procurement \
  -c 'SELECT migration_name FROM schema_migrations ORDER BY migration_name'
```

On a host with standalone Compose, replace `docker compose` with `docker-compose` in the helper.

From your workstation use `ssh -N -L 8080:127.0.0.1:8080 user@staging-host` and open `http://127.0.0.1:8080`. Access without the gateway credential should receive HTTP 401.

## Diagnose and recover

```bash
stage exec -T api python -m backend.operations
stage logs --since=15m api extraction review
```

The operations command writes a JSON snapshot and exits 1 when an alert is present. Schedule it through the host's monitoring system and route failed checks to the staging operator. Verify delivery with the synthetic stalled queue before relying on the notification route. Record the run ID from intake and use it to find the job, checkpoint thread and audit outcome. A successful stage span records execution. Consult the durable outcome or error event for the business result.

On `stalled_worker`, inspect the worker's logs and heartbeat, correct the cause, recreate the worker and check that the queue clears. On `expired_lease`, confirm a worker reclaims it. Review failures before retrying. For posting investigation use `backend.operations --posting-enabled` and check the existing Bill and attachment IDs before retrying through the authenticated application.

Run the scripted recovery exercise against fresh disposable staging fixtures only. Set `SMOKE_USER`, `SMOKE_PASSWORD` and `SMOKE_REVIEWER` in the shell. The smoke script stops review, ages a queued synthetic job, verifies the alert exit status and resumes from PostgreSQL.

## Backup, restore and roll back

```bash
umask 077
stage exec -T postgres pg_dump -U procurement -Fc procurement > procurement-staging.dump
stage exec -T postgres createdb -U procurement staging_restore_check
stage exec -T postgres pg_restore -U procurement --exit-on-error -d staging_restore_check < procurement-staging.dump
```

Restore into an isolated database and verify migration inventory, run states and checkpoint records. Retain database role setup and secret references separately. Before deploying, record the commit and images plus the backup location. For an application rollback, pause ingress and workers, select the prior revision and rebuild from its deployment configuration. Test a copy of a pending checkpoint against that version before allowing traffic. Migration 010 is additive. For an incompatible schema or state transition, restore to an isolated database and reconcile queued jobs and any confirmed external IDs before switching over.

## Verify the QuickBooks sandbox separately

Use a dedicated deployment with `--profile staging-qbo` and a connected sandbox realm, token encryption key and valid OAuth credentials. Follow the [demo guide](verification_and_demo_guide.md) for OAuth, PO sync and receipt setup. Confirm native PO line links, the original PDF, and matching audit IDs in a clean Bill. Resubmit the same invoice and confirm the Bill count stays unchanged. Record the observed identifiers and realm in the private verification record.
