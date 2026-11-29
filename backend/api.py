"""Async HTTP intake and run status for the procurement agent."""

import os
from base64 import b64decode
from binascii import Error as Base64Error
from hmac import compare_digest
from uuid import UUID

import psycopg
from fastapi import FastAPI, HTTPException, Query, Request, Response
from pydantic import ValidationError
from starlette.datastructures import UploadFile

from backend.contracts import AcceptedRun, EmailIntake, IntakeMetadata, RunStatus, RunSummary
from backend.review_auth import authenticate, load_reviewers, review_configuration
from backend.review_models import AuditEvent, Resolution, ResolutionRequest
from backend.sku_review import proposals_for_run, sku_router
from backend.telemetry import event, trace_url
from backend.review_store import ReviewConflict, ReviewForbidden, ReviewNotFound, ReviewStore

DEFAULT_DATABASE_URL = "postgresql://procurement:procurement@127.0.0.1:5432/procurement"
MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_REQUEST_BYTES = 4 * ((MAX_PDF_BYTES + 2) // 3) + 64 * 1024

INGEST_SCHEMA = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {
                        "file": {"type": "string", "format": "binary"},
                        **IntakeMetadata.model_json_schema()["properties"],
                    },
                },
            },
            "application/json": {"schema": EmailIntake.model_json_schema()},
        },
    },
}


async def bounded_body(request: Request) -> bytes:
    advertised = request.headers.get("content-length")
    if advertised is not None and advertised.isascii() and advertised.isdecimal():
        if len(advertised) > 20 or int(advertised) > MAX_REQUEST_BYTES:
            raise HTTPException(413, "Intake request is too large.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_REQUEST_BYTES:
            raise HTTPException(413, "Intake request is too large.")
        body.extend(chunk)
    return bytes(body)


async def intake_payload(request: Request, webhook_token: str | None) -> tuple[bytes, IntakeMetadata]:
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type not in {"multipart/form-data", "application/json"}:
        raise HTTPException(415, "Use multipart/form-data or application/json.")
    if media_type == "application/json":
        if not webhook_token:
            raise HTTPException(403, "Email intake is disabled.")
        expected = f"Bearer {webhook_token}".encode()
        received = request.headers.get("authorization", "").encode()
        if not compare_digest(received, expected):
            raise HTTPException(401, "Invalid email intake credential.", {"WWW-Authenticate": "Bearer"})

    body = await bounded_body(request)
    try:
        if media_type == "application/json":
            email = EmailIntake.model_validate_json(body)
            pdf = b64decode(email.pdf_base64, validate=True)
            metadata = IntakeMetadata.model_validate(email.model_dump(exclude={"pdf_base64"}))
        else:
            # Parse multipart only after enforcing a bound on the raw request stream.
            async def receive():
                return {"type": "http.request", "body": body, "more_body": False}

            buffered = Request(request.scope, receive=receive)
            async with buffered.form(max_files=1, max_fields=4, max_part_size=4096) as form:
                files = form.getlist("file")
                if len(files) != 1 or not isinstance(files[0], UploadFile):
                    raise HTTPException(422, "A PDF file field named 'file' is required.")
                metadata_fields = {}
                for key, value in form.multi_items():
                    if key == "file":
                        continue
                    if not isinstance(value, str) or key in metadata_fields:
                        raise HTTPException(422, "Invalid or repeated intake field.")
                    metadata_fields[key] = value
                metadata = IntakeMetadata.model_validate(metadata_fields)
                pdf = await files[0].read(MAX_PDF_BYTES + 1)
    except (ValidationError, Base64Error):
        raise HTTPException(422, "Invalid intake metadata or attachment encoding.") from None

    if len(pdf) > MAX_PDF_BYTES:
        raise HTTPException(413, "PDF exceeds 10 MiB.")
    if not pdf.startswith(b"%PDF-"):
        raise HTTPException(422, "Attachment must start with a PDF header.")
    return pdf, metadata


def create_app(
    database_url: str | None = None, webhook_token: str | None = None,
    reviewer_credentials: str | None = None,
) -> FastAPI:
    store = ReviewStore(database_url or os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL)
    email_token = webhook_token if webhook_token is not None else os.environ.get("INGEST_WEBHOOK_TOKEN")
    reviewers = load_reviewers(
        reviewer_credentials if reviewer_credentials is not None
        else review_configuration()
    )
    access_token = os.environ.get("PROCUREMENT_ACCESS_TOKEN", "")
    if os.environ.get("PROCUREMENT_REQUIRE_ACCESS") == "1" and len(access_token) < 32:
        raise ValueError("Staging requires a procurement access token of at least 32 characters.")
    app = FastAPI(title="Procurement workflow", version="0.4.0")

    app.include_router(sku_router(store, reviewers))

    @app.middleware("http")
    async def service_access(request: Request, call_next):
        if access_token and request.url.path != "/health/ready":
            credential = request.headers.get("x-procurement-access", "")
            if not compare_digest(credential.encode(), access_token.encode()):
                return Response(status_code=401)
        return await call_next(request)

    @app.get("/health/ready", include_in_schema=False)
    async def ready():
        try:
            async with await store.connect() as connection:
                await connection.execute("SELECT 1 FROM procurement_worker_heartbeat LIMIT 1")
        except psycopg.Error:
            return Response(status_code=503)
        return Response(status_code=204)


    @app.post(
        "/api/v1/ingest",
        status_code=202,
        response_model=AcceptedRun,
        responses={200: {"model": AcceptedRun, "description": "Duplicate PDF"}},
        openapi_extra=INGEST_SCHEMA,
    )
    async def ingest(request: Request, response: Response) -> AcceptedRun:
        pdf, metadata = await intake_payload(request, email_token)
        try:
            result = await store.register(pdf, metadata)
        except psycopg.Error:
            raise HTTPException(503, "Procurement intake storage is unavailable.") from None
        if result.status == "duplicate_ignored":
            response.status_code = 200
        event("intake.receipt", run_id=result.run_id, thread_id=result.thread_id, outcome=result.status)
        return result

    @app.get("/api/v1/runs", response_model=list[RunSummary])
    async def list_runs(limit: int = Query(50, ge=1, le=100)) -> list[RunSummary]:
        try:
            return await store.list_runs(limit)
        except psycopg.Error:
            raise HTTPException(503, "Procurement run storage is unavailable.") from None

    @app.get("/api/v1/runs/{run_id}", response_model=RunStatus)
    async def get_run(run_id: UUID) -> RunStatus:
        try:
            result = await store.get_run(run_id)
        except psycopg.Error:
            raise HTTPException(503, "Procurement intake storage is unavailable.") from None
        if result is None:
            raise HTTPException(404, "Procurement run was not found.")
        if result.document_type == "INVOICE":
            from backend.ap_workflow import invoice_detail
            try:
                result.ap = await invoice_detail(store.database_url, run_id)
            except psycopg.Error:
                raise HTTPException(503, "AP evidence storage is unavailable.") from None
        if result.decision_evidence is not None:
            try:
                result.sku_proposals = await proposals_for_run(store, run_id)
            except psycopg.Error:
                raise HTTPException(503, "SKU investigation storage is unavailable.") from None
            result.trace_url = trace_url(str(run_id))
        return result

    @app.post("/api/v1/runs/{run_id}/test-duplicate", response_model=AcceptedRun)
    async def test_duplicate(run_id: UUID) -> AcceptedRun:
        try:
            result = await store.test_duplicate(run_id)
        except psycopg.Error:
            raise HTTPException(503, "Procurement intake storage is unavailable.") from None
        if result is None:
            raise HTTPException(404, "Original receipt could not be verified.")
        return result

    @app.post("/api/v1/runs/{run_id}/resolve", status_code=202)
    async def resolve(run_id: UUID, body: ResolutionRequest, request: Request) -> dict[str, str]:
        reviewer = authenticate(reviewers, request.headers.get("authorization", ""))
        if reviewer is None:
            raise HTTPException(401, "Reviewer credential required.", {"WWW-Authenticate": "Bearer"})
        actor, role = reviewer
        try:
            await store.queue_resolution(run_id, Resolution(
                **body.model_dump(), actor_id=actor, role=role,
            ))
        except ReviewNotFound as exc:
            raise HTTPException(404, str(exc)) from None
        except ReviewForbidden as exc:
            raise HTTPException(403, str(exc)) from None
        except ReviewConflict as exc:
            raise HTTPException(409, str(exc)) from None
        except psycopg.Error:
            raise HTTPException(503, "Procurement review storage is unavailable.") from None
        event("review.resolution", run_id=run_id, outcome="queued")
        return {"status": "resolution_queued", "run_id": str(run_id)}

    @app.post("/api/v1/runs/{run_id}/retry-sync", status_code=202)
    async def retry_sync(run_id: UUID, request: Request):
        reviewer = authenticate(reviewers, request.headers.get("authorization", ""))
        if reviewer is None:
            raise HTTPException(401, "Reviewer credential required.")
        async with await store.connect() as connection:
            cursor = await connection.execute("""
                UPDATE procurement_jobs job SET status = 'QUEUED', attempts = 0, available_at = now()
                FROM procurement_runs run
                WHERE job.run_id = run.run_id AND run.run_id = %s
                    AND run.status = 'APPROVED' AND job.kind = 'QBO_POST' AND job.status = 'FAILED'
                RETURNING job.job_id
            """, (run_id,))
            if await cursor.fetchone() is None:
                raise HTTPException(409, "No failed QuickBooks posting job can be retried.")
            await connection.execute("""
                INSERT INTO audit_logs (run_id, event_key, event_type, actor_id)
                VALUES (%s, gen_random_uuid()::text, 'QBO_SYNC_RETRY', %s)
            """, (run_id, reviewer[0]))
        event("posting.retry", run_id=run_id, outcome="queued")
        return {"status": "sync_queued", "run_id": str(run_id)}

    @app.get("/api/v1/runs/{run_id}/audit", response_model=list[AuditEvent])
    async def get_audit(run_id: UUID) -> list[AuditEvent]:
        try:
            return await store.get_audit(run_id)
        except ReviewNotFound as exc:
            raise HTTPException(404, str(exc)) from None
        except psycopg.Error:
            raise HTTPException(503, "Procurement review storage is unavailable.") from None

    return app
