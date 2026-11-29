"""Verify staging access controls and diagnostics with tracing disabled."""

import asyncio
import json
import logging
from uuid import uuid4

import httpx
import pytest
import psycopg

from backend.api import create_app
from backend.operations import Heartbeat, snapshot
from backend.store import IngestionStore
from backend.telemetry import event, trace_stage
from seed.seed import bootstrap


def test_sensitive_routes_require_service_access(monkeypatch):
    monkeypatch.setenv("PROCUREMENT_REQUIRE_ACCESS", "1")
    monkeypatch.delenv("PROCUREMENT_ACCESS_TOKEN", raising=False)
    with pytest.raises(ValueError, match="Staging requires"):
        create_app(reviewer_credentials="{}")
    monkeypatch.setenv("PROCUREMENT_ACCESS_TOKEN", "internal-service-test-token-123456")

    async def check():
        run = uuid4()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app(reviewer_credentials="{}")), base_url="http://api",
        ) as client:
            for method, path in (
                ("GET", "/runs"), ("GET", f"/runs/{run}"), ("GET", f"/runs/{run}/audit"),
                ("POST", "/ingest"), ("POST", f"/runs/{run}/test-duplicate"),
                ("POST", f"/runs/{run}/resolve"), ("POST", f"/runs/{run}/retry-sync"),
            ):
                assert (await client.request(method, "/api/v1" + path)).status_code == 401
            assert (await client.post(
                f"/api/v1/runs/{run}/retry-sync",
                headers={"X-Procurement-Access": "internal-service-test-token-123456"},
            )).status_code == 401

    asyncio.run(check())


def test_correlation_without_provider_and_context_resets(monkeypatch, caplog):
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        with trace_stage("procurement.evaluate", "run-id", job_id="job-id", attempt=2):
            event("mcp.call", tool="search_sop_policy")
        event("outside")
    tool, stage, outside = (json.loads(record.message) for record in caplog.records)
    assert (tool["run_id"], tool["job_id"], tool["attempt"]) == ("run-id", "job-id", 2)
    assert stage["duration_ms"] >= 0
    assert "run_id" not in outside


def test_idle_and_stalled_worker_are_distinct(database_url):
    bootstrap(database_url, migrate_only=True)
    store = IngestionStore(database_url)

    async def check():
        assert not (await snapshot(store))["alerts"]
        with psycopg.connect(database_url) as conn:
            run = uuid4()
            conn.execute("""
                INSERT INTO procurement_runs (run_id, thread_id, category, region)
                VALUES (%s, %s, 'procurement', 'US')
            """, (run, uuid4()))
            conn.execute("""
                INSERT INTO procurement_jobs (job_id, run_id, kind, available_at)
                VALUES (gen_random_uuid(), %s, 'EVALUATE', now() - interval '160 seconds')
            """, (run,))
        assert (await snapshot(store))["alerts"] == [{"kind": "EVALUATE", "reason": "stalled_worker"}]
        await Heartbeat(store, "review").tick()
        assert (await snapshot(store))["alerts"] == [{"kind": "EVALUATE", "reason": "aged_queue"}]

    asyncio.run(check())
