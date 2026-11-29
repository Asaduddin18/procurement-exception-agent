"""PostgreSQL worker heartbeat and an operator-facing queue health check."""

import argparse
import asyncio
import json
import os
from time import monotonic

from backend.store import IngestionStore

WORKERS = {"PROCESS": "extraction", "EVALUATE": "review", "RESUME": "review", "QBO_POST": "ap-posting"}


class Heartbeat:
    """A worker reports progress from its polling loop, at most once every ten seconds."""

    def __init__(self, store: IngestionStore, kind: str):
        self.store = store
        self.kind = kind
        self.next_at = 0.0

    async def tick(self):
        now = monotonic()
        if now < self.next_at:
            return
        async with await self.store.connect() as connection:
            await connection.execute("""
                INSERT INTO procurement_worker_heartbeat VALUES (%s, now())
                ON CONFLICT (worker_kind) DO UPDATE SET last_seen_at = excluded.last_seen_at
            """, (self.kind,))
        self.next_at = now + 10


async def snapshot(store: IngestionStore, *, posting_enabled: bool = False) -> dict:
    async with await store.connect() as connection:
        queues = await connection.execute("""
            SELECT kind, count(*) FILTER (WHERE status='QUEUED' AND available_at <= now()) AS ready,
                   coalesce(max(extract(epoch FROM now()-available_at))
                     FILTER (WHERE status='QUEUED' AND available_at <= now()), 0)::int AS oldest_ready_seconds,
                   count(*) FILTER (WHERE status='RUNNING' AND lease_expires_at <= now()) AS expired_leases,
                   count(*) FILTER (WHERE status='QUEUED' AND attempts > 0) AS queued_retries,
                   count(*) FILTER (WHERE status='FAILED') AS failed
            FROM procurement_jobs WHERE status <> 'COMPLETED' GROUP BY kind ORDER BY kind
        """)
        heartbeats = await connection.execute("""
            SELECT worker_kind, extract(epoch FROM now()-last_seen_at)::int AS age_seconds
            FROM procurement_worker_heartbeat
        """)
        unresolved = await connection.execute("""
            SELECT count(*) FILTER (WHERE status='POST_UNKNOWN') AS unresolved_bill,
                   count(*) FILTER (WHERE qbo_bill_id IS NOT NULL AND a.invoice_id IS NULL) AS missing_attachment
            FROM vendor_invoices LEFT JOIN qbo_bill_attachments a USING (invoice_id)
        """)
        blocks = await connection.execute("""
            SELECT count(*) AS blocked_approvals FROM procurement_runs
            WHERE status = 'AWAITING_REVIEW'
              AND decision_evidence #>> '{decision,approval_blocked}' = 'true'
        """)
        rows = await queues.fetchall()
        ages = {row["worker_kind"]: row["age_seconds"] for row in await heartbeats.fetchall()}
        posting = await unresolved.fetchone()
        review = await blocks.fetchone()

    alerts = []
    for row in rows:
        kind = row["kind"]
        if kind == "QBO_POST" and not posting_enabled:
            continue
        worker = WORKERS[kind]
        age = ages.get(worker)
        if row["expired_leases"]:
            alerts.append({"kind": kind, "reason": "expired_lease"})
        if row["oldest_ready_seconds"] >= 150:
            alerts.append({"kind": kind, "reason": "stalled_worker" if age is None or age >= 150 else "aged_queue"})
        if row["failed"]:
            alerts.append({"kind": kind, "reason": "failed_jobs"})
    if posting_enabled:
        alerts.extend({"kind": "QBO_POST", "reason": reason} for reason, count in posting.items() if count)
    return {"queues": rows, "heartbeat_age_seconds": ages, "posting_enabled": posting_enabled,
            **posting, **review, "alerts": alerts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--posting-enabled", action="store_true")
    args = parser.parse_args()
    report = asyncio.run(snapshot(IngestionStore(os.environ["DATABASE_URL"]), posting_enabled=args.posting_enabled))
    print(json.dumps(report, sort_keys=True))
    raise SystemExit(int(bool(report["alerts"])))


if __name__ == "__main__":
    main()
