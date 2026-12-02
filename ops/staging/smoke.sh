#!/usr/bin/env bash
# Run only against a fresh, disposable staging fixture deployment.
set -euo pipefail
: "${SMOKE_USER:?}" "${SMOKE_PASSWORD:?}" "${SMOKE_REVIEWER:?}"
base="http://127.0.0.1:${STAGING_PORT:-8080}"
if docker compose version >/dev/null 2>&1; then
  compose=(docker compose)
else
  compose=(docker-compose)
fi
compose+=(--env-file "${STAGING_ENV_FILE:-.env.staging}" -f docker-compose.yml -f docker-compose.staging.yml)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

code() {
  curl -sS --max-time 10 -o "$tmp/response" -w '%{http_code}' "$@"
}
expect() {
  local wanted="$1"
  shift
  local actual
  actual=$(code "$@")
  if [[ "$actual" != "$wanted" ]]; then
    printf 'Expected HTTP %s, got %s for %s\n' "$wanted" "$actual" "${*: -1}" >&2
    exit 1
  fi
}
auth=(-u "$SMOKE_USER:$SMOKE_PASSWORD")
api="$base/api/procurement"
expect 401 "$base/"
expect 401 "$api/runs"
expect 401 -X POST "$api/ingest"
expect 200 "${auth[@]}" "$base/"
expect 200 "${auth[@]}" "$api/runs"
"${compose[@]}" exec -T api python - <<'PY'
from urllib.request import urlopen
from urllib.error import HTTPError
try:
    urlopen("http://127.0.0.1:8000/api/v1/runs")
except HTTPError as exc:
    assert exc.code == 401, exc.code
else:
    raise AssertionError("Direct API request unexpectedly succeeded")
PY

wait_status() {
  local run="$1" wanted="$2"
  for _ in {1..30}; do
    if curl -fsS "${auth[@]}" "$api/runs/$run" |
        python3 -c 'import json,sys; sys.exit(json.load(sys.stdin)["status"] != sys.argv[1])' "$wanted"; then
      return
    fi
    sleep 1
  done
  printf 'Run %s did not reach %s\n' "$run" "$wanted" >&2
  exit 1
}
run_id() {
  python3 -c 'import json,sys; print(json.load(sys.stdin)["run_id"])' < "$tmp/response"
}

expect 202 "${auth[@]}" -F file=@seed/sample_pdfs/PO-2026-420_Clean.pdf "$api/ingest"
clean=$(run_id)
wait_status "$clean" APPROVED

expect 202 "${auth[@]}" -F file=@seed/sample_pdfs/PO-2026-419_Apex_Overcharge.pdf "$api/ingest"
exception=$(run_id)
wait_status "$exception" AWAITING_REVIEW
expect 401 "$api/runs/$exception/audit"
expect 401 -X POST "$api/runs/$exception/test-duplicate"
expect 401 -X POST "$api/runs/$exception/retry-sync"
expect 200 "${auth[@]}" "$api/runs/$exception/audit"
expect 200 "${auth[@]}" -X POST "$api/runs/$exception/test-duplicate"
expect 401 "${auth[@]}" -X POST "$api/runs/$exception/retry-sync"
resolution=(-H 'Content-Type: application/json' -d '{"action":"REJECT","notes":"Staging checkpoint recovery check"}')
expect 401 "${auth[@]}" "${resolution[@]}" "$api/runs/$exception/resolve"
expect 403 "${auth[@]}" -H 'Origin: https://other.example' "${resolution[@]}" "$api/runs/$exception/resolve"

"${compose[@]}" stop review
expect 202 "${auth[@]}" -H "X-Procurement-Reviewer: $SMOKE_REVIEWER" "${resolution[@]}" "$api/runs/$exception/resolve"

# Advance timestamps in disposable data so the stalled-worker signal can be tested immediately.
"${compose[@]}" exec -T postgres psql -v ON_ERROR_STOP=1 -U procurement -d procurement <<'SQL'
UPDATE procurement_worker_heartbeat SET last_seen_at = now() - interval '160 seconds' WHERE worker_kind = 'review';
UPDATE procurement_jobs SET available_at = now() - interval '160 seconds' WHERE kind = 'RESUME' AND status = 'QUEUED';
SQL
monitor_status=0
"${compose[@]}" exec -T api python -m backend.operations > "$tmp/health" || monitor_status=$?
test "$monitor_status" = 1
python3 -c 'import json,sys; assert {"kind":"RESUME","reason":"stalled_worker"} in json.load(sys.stdin)["alerts"]' < "$tmp/health"

"${compose[@]}" up -d --force-recreate review
wait_status "$exception" REJECTED
"${compose[@]}" exec -T api python -m backend.operations > "$tmp/health"

"${compose[@]}" exec -T postgres pg_dump -U procurement -Fc procurement > "$tmp/backup"
"${compose[@]}" exec -T postgres createdb -U procurement staging_restore_check
"${compose[@]}" exec -T postgres pg_restore -U procurement --exit-on-error -d staging_restore_check < "$tmp/backup"
restored=$("${compose[@]}" exec -T postgres psql -At -U procurement -d staging_restore_check \
  -c "SELECT status FROM procurement_runs WHERE run_id = '$exception'")
test "$restored" = REJECTED
printf '%s\n' 'Staging access, clean PO, checkpoint recovery, stalled worker signal and restore passed.'

if [[ "${SMOKE_SKU_SHADOW:-0}" == 1 ]]; then
  expect 202 "${auth[@]}" -F file=@seed/sample_pdfs/PO-2026-421_Unknown_SKU.pdf "$api/ingest"
  sku_run=$(run_id)
  wait_status "$sku_run" AWAITING_REVIEW
  reviewer=(-H "X-Procurement-Reviewer: $SMOKE_REVIEWER" -H 'Content-Type: application/json')
  expect 200 "${auth[@]}" "${reviewer[@]}" -d '{"line_number":1}' "$api/runs/$sku_run/investigate-sku"
  feedback=$(python3 -c 'import json,sys; p=json.load(sys.stdin); print(json.dumps({
      "line_number":1,"proposal_id":p["proposal_id"],"revision":p["revision"],
      "evidence_revision":p["evidence_revision"],"decision":"accept","reason":"Synthetic staging review"}))' < "$tmp/response")
  expect 200 "${auth[@]}" "${reviewer[@]}" -d "$feedback" "$api/runs/$sku_run/sku-feedback"
  expect 200 "${auth[@]}" "$api/runs/$sku_run/audit"
  python3 -c 'import json,sys; events={r["event_type"]:r["details"] for r in json.load(sys.stdin)}
s=events["SKU_CANDIDATE_SHADOW"]
assert s["candidate"]["candidate"] == s["baseline"]["candidate"] == "SS-316 Valve"
assert s["candidate"]["lookups"] == 1 and s["baseline"]["lookups"] == 3
assert events["SKU_FEEDBACK_RECORDED"]["evidence_revision"] == s["evidence_revision"]' < "$tmp/response"
  wait_status "$sku_run" AWAITING_REVIEW
  printf '%s\n' 'SKU shadow and reviewer feedback passed.'
fi
