"""Verify reviewer correction through a sanitized replay and a shadow comparison."""

import asyncio
import json
import os
from datetime import date
from pathlib import Path
from uuid import UUID

import httpx
from psycopg.types.json import Jsonb
from pydantic import ValidationError
import pytest

from backend import sku_review
from backend.api import create_app
from backend.contracts import IntakeMetadata
from backend.demo_extraction import fixture_order
from backend.review_models import Decision, Finding, ReviewOutcome
from backend.sku_feedback import FeedbackRequest
from backend.sku_feedback_export import FIXTURE, curate_feedback
from backend.sku_investigation import Step, investigate
from backend.store import IngestionStore
from evals.sku_candidate import CuratedCase, compare_candidate
from seed.generate_pdfs import OUTPUT_DIR
from seed.seed import bootstrap


def test_feedback_rejects_unrelated_financial_fields():
    with pytest.raises(ValidationError, match="amount"):
        FeedbackRequest.model_validate({
            "line_number": 1, "proposal_id": str(UUID(int=1)), "revision": 1,
            "evidence_revision": "a" * 64, "decision": "reject", "reason": "test", "amount": "100",
        })


def test_correction_to_curated_case_and_shadow(database_url, monkeypatch):
    bootstrap(database_url)
    store = IngestionStore(database_url)
    monkeypatch.setenv("PROCUREMENT_SKU_SHADOW", "1")

    async def missed_source(*_):
        return Step(action="abstain")

    async def fault(scope, sources):
        return await investigate(scope, sources, choose=missed_source)

    monkeypatch.setattr(sku_review, "investigate", fault)

    async def check():
        run = await store.register((OUTPUT_DIR / FIXTURE).read_bytes(), IntakeMetadata())
        order = fixture_order(2)
        decision = Decision(evaluated_on=date(2026, 10, 19), approval_blocked=True,
                            approval_tier="PROCUREMENT_REVIEWER",
                            findings=[Finding(code="SKU_PRICE_MISSING", line_number=1)])
        async with await store.connect() as conn:
            await conn.execute("""
                UPDATE procurement_runs SET extracted_po=%s, decision_evidence=%s, status='AWAITING_REVIEW'
                WHERE run_id=%s
            """, (Jsonb(order.model_dump(mode="json")),
                  Jsonb(ReviewOutcome(status="AWAITING_REVIEW", decision=decision).model_dump(mode="json")), run.run_id))
        app = create_app(database_url, reviewer_credentials=(
            '{"reviewer":{"role":"PROCUREMENT_REVIEWER","token":"sku-reviewer-test-token"}}'
        ))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            root = f"/api/v1/runs/{run.run_id}"
            headers = {"Authorization": "Bearer sku-reviewer-test-token"}
            first = (await client.post(root + "/investigate-sku", headers=headers, json={"line_number": 1})).json()
            current = (await client.post(root + "/investigate-sku", headers=headers, json={"line_number": 1})).json()
            assert not current["candidate"]
            payload = {"line_number": 1, "proposal_id": current["proposal_id"], "revision": 1,
                       "evidence_revision": current["evidence_revision"], "decision": "correct",
                       "corrected_sku": "SS-316 Valve", "source_ids": ["apex-current:2"], "reason": "Internal review note"}
            path = root + "/sku-feedback"
            assert (await client.post(path, json=payload)).status_code == 401
            assert first["revision"] == 1
            assert (await client.post(path, headers=headers, json=payload)).status_code == 409
            payload["revision"] = current["revision"]
            assert (await client.post(path, headers=headers, json=payload | {"evidence_revision": "b" * 64})).status_code == 409
            assert (await client.post(path, headers=headers, json=payload | {"source_ids": ["apex-hint:1"]})).status_code == 422
            response = await client.post(path, headers=headers, json=payload)
            assert response.status_code == 200, response.text
            saved = response.json()
            repeat = await client.post(path, headers=headers, json=payload)
            assert repeat.json() == saved
            assert (await client.post(path, headers=headers, json=payload | {"reason": "Different review"})).status_code == 409
            assert (await client.get(root)).json()["decision_evidence"]["decision"]["approval_blocked"]
            audit = (await client.get(root + "/audit")).json()
            shadow = [item["details"] for item in audit if item["event_type"] == "SKU_CANDIDATE_SHADOW"][-1]
            assert shadow["baseline"]["candidate"] is None
            assert shadow["candidate"]["candidate"] == "SS-316 Valve"

        async with await store.connect() as conn:
            exported = await curate_feedback(conn, UUID(saved["feedback_id"]))
            assert len(await (await conn.execute("SELECT 1 FROM sku_reviewer_feedback")).fetchall()) == 1
            assert not await (await conn.execute("SELECT 1 FROM reviewed_vendor_sku_aliases")).fetchone()
        encoded = json.dumps(exported)
        assert all(value not in encoded for value in (
            str(run.run_id), current["proposal_id"], saved["feedback_id"], "Internal review note",
            "SS-316 Valve", "apex-current", "Apex bulletin", "reviewer-test-token",
        ))
        report = await compare_candidate(CuratedCase.model_validate(exported))
        assert report["development_case"]["observed_baseline"] is None
        assert report["development_case"]["candidate"]["candidate"] == exported["expected"]
        assert report["summary"]["candidate"]["lookups"] < report["summary"]["baseline"]["lookups"]
        if artifact := os.getenv("SKU_CURATED_CASE_PATH"):
            Path(artifact).write_text(json.dumps(exported, indent=2, sort_keys=True) + "\n")

    asyncio.run(check())
