"""Persist proposals and record separately reviewed exact aliases."""

import os
from time import perf_counter
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from backend.ap_workflow import invoice_detail
from backend.review_auth import authenticate
from backend.sku_candidate import select_candidate
from backend.sku_feedback import FeedbackRequest, evidence_digest, save_feedback
from backend.sku_investigation import (
    MAX_SOURCES, Proposal, Scope, Step, build_selector, investigate, load_sources, validated_evidence,
)

CODES = {"SKU_PRICE_MISSING", "SKU_MISSING_OR_AMBIGUOUS"}


class InvestigationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    line_number: int = Field(gt=0)


class AliasReview(InvestigationRequest):
    proposal_id: UUID
    revision: int = Field(gt=0)


async def active_scope(store, run_id, line_number):
    run = await store.get_run(run_id)
    if run is None:
        raise HTTPException(404, "Procurement run was not found.")
    outcome = run.decision_evidence
    decision = outcome.decision if outcome else None
    if run.status != "AWAITING_REVIEW" or not decision or not any(
        finding.line_number == line_number and finding.code in CODES for finding in decision.findings
    ):
        raise HTTPException(409, "This line has no open SKU exception.")
    if run.document_type == "INVOICE":
        detail = await invoice_detail(store.database_url, run_id)
        document = detail["evidence"]["document"] if detail else {}
    else:
        document = run.extracted_po.model_dump() if run.extracted_po else {}
    line = next((row for row in document.get("lines", []) if row["line_number"] == line_number), None)
    async with await store.connect() as conn:
        vendor = await conn.execute("SELECT vendor_id FROM vendors WHERE vendor_name = %s",
                                    (document.get("vendor_name"),))
        row = await vendor.fetchone()
    if not line or not row:
        raise HTTPException(409, "An exact vendor and document line are required.")
    return Scope(run_id=run_id, line_number=line_number, vendor_id=row["vendor_id"],
                 observed_sku=line["sku"], unit=line["unit"], as_of=decision.evaluated_on)


async def lock_open_run(connection, run_id):
    cursor = await connection.execute("SELECT status FROM procurement_runs WHERE run_id = %s FOR UPDATE", (run_id,))
    row = await cursor.fetchone()
    queued = await connection.execute("SELECT 1 FROM procurement_resolutions WHERE run_id = %s", (run_id,))
    if not row or row["status"] != "AWAITING_REVIEW" or await queued.fetchone():
        raise HTTPException(409, "The run no longer accepts SKU investigation changes.")


async def proposals_for_run(store, run_id):
    async with await store.connect() as conn:
        cursor = await conn.execute("""
            SELECT proposal FROM sku_investigations WHERE run_id = %s ORDER BY line_number
        """, (run_id,))
        return [row["proposal"] for row in await cursor.fetchall()]


def sku_router(store, reviewers):
    router = APIRouter()
    mode = os.getenv("PROCUREMENT_SKU_PROVIDER", "fixture")
    if mode not in {"fixture", "deepseek"}:
        raise ValueError("Invalid PROCUREMENT_SKU_PROVIDER.")
    shadow = os.getenv("PROCUREMENT_SKU_SHADOW") == "1"
    key = os.getenv("OPENAI_API_KEY")
    if mode == "deepseek" and not key:
        raise ValueError("DeepSeek SKU investigation requires OPENAI_API_KEY.")

    def reviewer(request):
        verified = authenticate(reviewers, request.headers.get("authorization", ""))
        if not verified:
            raise HTTPException(401, "Reviewer credential required.")
        return verified[0]

    @router.post("/api/v1/runs/{run_id}/investigate-sku", response_model=Proposal)
    async def propose(run_id: UUID, body: InvestigationRequest, request: Request):
        actor = reviewer(request)
        scope = await active_scope(store, run_id, body.line_number)
        async with await store.connect() as conn:
            await conn.execute("SET TRANSACTION READ ONLY")
            sources = await load_sources(conn, scope)
        started = perf_counter()
        proposal = await investigate(scope, sources, build_selector(key), mode="deepseek") if mode == "deepseek" else (
            await investigate(scope, sources)
        )
        elapsed = round((perf_counter() - started) * 1000, 2)
        proposal.evidence_revision = evidence_digest(sources)
        async with await store.connect() as conn:
            await lock_open_run(conn, run_id)
            existing = await conn.execute("SELECT revision FROM sku_investigations WHERE proposal_id=%s",
                                          (proposal.proposal_id,))
            row = await existing.fetchone()
            proposal.revision = row["revision"] + 1 if row else 1
            await conn.execute("""
                INSERT INTO sku_investigations VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (proposal_id) DO UPDATE SET revision = excluded.revision, proposal = excluded.proposal
            """, (proposal.proposal_id, run_id, body.line_number, proposal.revision,
                  Jsonb(proposal.model_dump(mode="json"))))
            await conn.execute("""
                INSERT INTO sku_proposal_evidence_snapshots VALUES (%s,%s,%s,%s)
            """, (proposal.proposal_id, proposal.revision, proposal.evidence_revision,
                  Jsonb([source.model_dump() for source in sources])))
            if shadow:
                started = perf_counter()
                candidate = select_candidate(sources)
                candidate["elapsed_ms"] = round((perf_counter() - started) * 1000, 2)
                await conn.execute("""
                    INSERT INTO audit_logs (run_id, event_key, event_type, actor_id, details)
                    VALUES (%s,%s,'SKU_CANDIDATE_SHADOW',%s,%s)
                """, (run_id, f"sku-shadow:{proposal.proposal_id}:{proposal.revision}", actor, Jsonb({
                    "proposal_id": str(proposal.proposal_id), "revision": proposal.revision,
                    "evidence_revision": proposal.evidence_revision, "candidate": candidate,
                    "baseline": {"candidate": proposal.candidate, "lookups": len(proposal.history),
                                 "elapsed_ms": elapsed, "mode": proposal.mode},
                })))
            await conn.execute("""
                INSERT INTO audit_logs (run_id, event_key, event_type, actor_id, details)
                VALUES (%s, %s, 'SKU_INVESTIGATED', %s, %s)
            """, (run_id, f"sku:{proposal.proposal_id}:{proposal.revision}", actor,
                  Jsonb(proposal.model_dump(mode="json"))))
        return proposal

    @router.post("/api/v1/runs/{run_id}/sku-feedback")
    async def feedback(run_id: UUID, body: FeedbackRequest, request: Request):
        actor = reviewer(request)
        async with await store.connect() as conn:
            await lock_open_run(conn, run_id)
            return await save_feedback(conn, run_id, actor, body)

    @router.post("/api/v1/runs/{run_id}/confirm-sku-alias", status_code=201)
    async def confirm(run_id: UUID, body: AliasReview, request: Request):
        actor = reviewer(request)
        scope = await active_scope(store, run_id, body.line_number)
        async with await store.connect() as conn:
            await lock_open_run(conn, run_id)
            cursor = await conn.execute("""
                SELECT proposal FROM sku_investigations
                WHERE proposal_id=%s AND run_id=%s AND line_number=%s AND revision=%s
            """, (body.proposal_id, run_id, body.line_number, body.revision))
            row = await cursor.fetchone()
            if not row:
                raise HTTPException(409, "The proposal revision is no longer current.")
            proposal = Proposal.model_validate(row["proposal"])
            current = await load_sources(conn, scope)
            step = Step(action="finish", candidate=proposal.candidate, source_ids=[row.ref for row in proposal.evidence])
            evidence = validated_evidence(step, proposal.evidence, current)
            by_ref = {source.ref: source for source in current}
            if proposal.scope != scope or len(current) > MAX_SOURCES or not evidence or any(
                by_ref.get(source.ref) != source for source in evidence
            ):
                raise HTTPException(409, "Current evidence does not support this proposal.")
            saved = await conn.execute("""
                INSERT INTO reviewed_vendor_sku_aliases
                    (vendor_id, observed_sku, unit, canonical_sku, proposal_id, revision, evidence, reviewer)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (vendor_id, observed_sku, unit) DO NOTHING
            """, (scope.vendor_id, scope.observed_sku, scope.unit, proposal.candidate, proposal.proposal_id,
                  proposal.revision, Jsonb([item.model_dump() for item in evidence]), actor))
            if not saved.rowcount:
                raise HTTPException(409, "A reviewed alias already exists for this vendor SKU and unit.")
            await conn.execute("""
                INSERT INTO audit_logs (run_id, event_key, event_type, actor_id, details)
                VALUES (%s, %s, 'SKU_ALIAS_CONFIRMED', %s, %s)
            """, (run_id, f"sku-confirm:{proposal.proposal_id}:{proposal.revision}", actor,
                  Jsonb(proposal.model_dump(mode="json"))))
        return {"status": "confirmed", "candidate": proposal.candidate}

    return router
