"""Capture authenticated feedback with exact proposal and source lineage."""

import json
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.sku_investigation import MAX_SOURCES, Proposal, Source, Step, validated_evidence


class FeedbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    line_number: int = Field(gt=0)
    proposal_id: UUID
    revision: int = Field(gt=0)
    evidence_revision: str = Field(pattern="^[a-f0-9]{64}$")
    decision: Literal["accept", "reject", "correct"]
    corrected_sku: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] | None = None
    source_ids: list[Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,99}:[1-9][0-9]*$")]] = Field(
        default_factory=list, max_length=MAX_SOURCES
    )
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


def evidence_digest(sources: list[Source]) -> str:
    data = [row.model_dump() for row in sorted(sources, key=lambda row: row.ref)]
    return sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


async def save_feedback(conn, run_id: UUID, actor: str, body: FeedbackRequest):
    cursor = await conn.execute("""
        SELECT p.proposal, s.sources FROM sku_investigations p
        JOIN sku_proposal_evidence_snapshots s USING (proposal_id, revision)
        WHERE p.run_id=%s AND p.line_number=%s AND p.proposal_id=%s AND p.revision=%s AND s.evidence_revision=%s
    """, (run_id, body.line_number, body.proposal_id, body.revision, body.evidence_revision))
    row = await cursor.fetchone()
    if not row:
        raise HTTPException(409, "The proposal or evidence revision is no longer current. Investigate the line again.")
    proposal = Proposal.model_validate(row["proposal"])
    sources = [Source.model_validate(item) for item in row["sources"]]
    if evidence_digest(sources) != body.evidence_revision:
        raise HTTPException(409, "The evidence snapshot is invalid.")

    request = body.model_dump(mode="json", exclude={"proposal_id", "revision", "line_number", "evidence_revision"})
    request["source_ids"].sort()
    previous = await conn.execute("""
        SELECT feedback_id, review FROM sku_reviewer_feedback WHERE proposal_id=%s AND revision=%s AND reviewer=%s
    """, (body.proposal_id, body.revision, actor))
    saved = await previous.fetchone()
    if saved:
        if saved["review"]["request"] != request:
            raise HTTPException(409, "You already reviewed this revision with different feedback.")
        return {"feedback_id": saved["feedback_id"], "status": "recorded"}

    if body.decision == "correct":
        candidate = body.corrected_sku
        ids = body.source_ids
        if candidate == proposal.candidate:
            raise HTTPException(422, "Use accept to endorse the existing suggestion.")
    else:
        if body.corrected_sku or body.source_ids:
            raise HTTPException(422, "Only corrections can supply a replacement SKU and source IDs.")
        candidate = proposal.candidate if body.decision == "accept" else None
        ids = [source.ref for source in proposal.evidence] if candidate else []
    if body.decision in {"accept", "correct"}:
        evidence = validated_evidence(Step(action="finish", candidate=candidate, source_ids=ids), sources, sources)
        if len(sources) > MAX_SOURCES or not evidence:
            raise HTTPException(422, "A supported exact SKU and its evidence are required.")
    label = {"candidate": candidate, "source_ids": sorted(ids)}
    feedback_id = uuid4()
    await conn.execute("""
        INSERT INTO sku_reviewer_feedback
            (feedback_id, run_id, proposal_id, revision, evidence_revision, reviewer, review)
        VALUES (%s,%s,%s,%s,%s,%s,%s)
    """, (feedback_id, run_id, body.proposal_id, body.revision, body.evidence_revision, actor,
          Jsonb({"request": request, "label": label})))
    await conn.execute("""
        INSERT INTO audit_logs (run_id, event_key, event_type, actor_id, details)
        VALUES (%s,%s,'SKU_FEEDBACK_RECORDED',%s,%s)
    """, (run_id, f"sku-feedback:{feedback_id}", actor,
          Jsonb({"feedback_id": str(feedback_id), "proposal_id": str(body.proposal_id),
                 "revision": body.revision, "evidence_revision": body.evidence_revision, "decision": body.decision})))
    return {"feedback_id": feedback_id, "status": "recorded"}
