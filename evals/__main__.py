"""Replay the versioned benchmark and optionally measure connected extraction."""

import argparse
import asyncio
from collections import Counter
from dataclasses import asdict
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter
import xml.etree.ElementTree as ET

import httpx
from pydantic import BaseModel, ConfigDict

from backend.ap_workflow import invoice_decision
from backend.contracts import ExtractedPurchaseOrder
from backend.extraction import (
    DEEPSEEK_BASE_URL, DEEPSEEK_MODEL, ExtractionError, build_extractor, build_invoice_extractor, parse_pdf,
)
from backend.invoice_matching import match_invoice
from backend.invoice_models import APDocument, InvoiceEvidence, MatchFinding, MatchPolicy, MatchResult
from backend.review_models import Evidence
from backend.risk import evaluate
from evals.v1.cases import AS_OF, cases
from evals.v1.documents import PDF_DIR

VERSION = "v1"
ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "evals" / VERSION / "manifest.json"
WORKFLOW_TESTS = (
    "mcp_server/tests/test_evidence.py::test_pgvector_ranks_only_sql_eligible_policies",
    "backend/tests/test_review.py::test_checkpoint_restart_and_reviewer_resolution",
    "backend/tests/test_ap_workflow.py::test_clean_invoice_enters_posting_outbox_and_syncs_once",
    "backend/tests/test_ap_workflow.py::test_statements_and_unreceived_quantities_cannot_be_approved",
    "backend/tests/test_invoice_matching.py::test_evaluation_reads_receipts_and_previously_billed_quantities",
    "backend/tests/test_qbo_adapter.py::test_bill_and_pdf_reconcile_without_recreating_bill",
)


class APOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_open: bool
    currency: str


class APLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    qbo_line_id: str
    sku: str
    unit: str
    is_active: bool
    unit_price: Decimal
    catalog_price: Decimal | None
    catalog_unit: str | None
    ordered_quantity: Decimal
    received_quantity: Decimal
    allocated_quantity: Decimal


class APSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    orders: list[APOrder]
    lines: list[APLine]


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def manifest() -> dict:
    return {
        "version": VERSION,
        "cases": {case.id: digest(json.dumps(asdict(case), sort_keys=True).encode()) for case in cases()},
        "pdfs": {p.name: digest(p.read_bytes()) for p in sorted(PDF_DIR.glob("*.pdf"))},
    }


def typed_document(case):
    if case.kind == "PO":
        return ExtractedPurchaseOrder.model_validate(case.document)
    return APDocument.model_validate({"document": case.document}).document


def replay(case, document) -> dict:
    if case.kind == "PO":
        evidence = Evidence.model_validate(case.evidence)
        if evidence.evaluated_on != AS_OF or any(
            row.region != "US" or row.category != "procurement" or row.effective_date > AS_OF
            for row in evidence.citations
        ):
            raise ValueError("Ineligible frozen policy evidence")
        decision = evaluate(document, evidence)
    else:
        result = (
            match_invoice(document, APSnapshot.model_validate(case.evidence).model_dump(), MatchPolicy())
            if isinstance(document, InvoiceEvidence)
            else MatchResult(findings=[MatchFinding(code=f"{document.document_type}_BLOCKED")])
        )
        decision = invoice_decision(result, case.document.get("total_amount", "0"), AS_OF)

    actual = Counter(item.code for item in decision.findings)
    expected = Counter(case.expected_findings)
    citations = sorted(item.citation.chunk_number for item in decision.findings if item.citation)
    auto_approval = not decision.findings and not decision.approval_blocked
    expected_auto_approval = not case.expected_findings and not case.expected_blocked
    checks = {
        "findings": actual == expected,
        "citation_correctness": citations == sorted(case.expected_citations),
        "approval_eligibility": decision.approval_blocked == case.expected_blocked,
        "approval_tier": decision.approval_tier == case.expected_tier,
        "posting_eligibility": int(case.kind == "AP" and auto_approval) == case.expected_qbo_jobs,
    }
    return {
        "checks": checks,
        "expected_citations": len(case.expected_citations),
        "findings": dict(actual),
        "missed_findings": sum((expected - actual).values()),
        "unexpected_findings": sum((actual - expected).values()),
        "false_block": decision.approval_blocked and not case.expected_blocked,
        "unsupported_approval": (auto_approval and not expected_auto_approval)
        or (case.expected_blocked and not decision.approval_blocked),
    }


def fields(value, prefix=""):
    if isinstance(value, dict):
        for key, item in value.items():
            yield from fields(item, f"{prefix}/{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from fields(item, f"{prefix}/{index}")
    else:
        yield prefix, value


def compare(expected, actual) -> dict:
    truth = dict(fields(expected.model_dump()))
    observed = dict(fields(actual.model_dump()))
    mismatches = sorted(path for path in truth.keys() | observed.keys()
                        if path not in truth or path not in observed or truth[path] != observed[path])
    return {"matched_fields": len(truth.keys() - set(mismatches)), "expected_fields": len(truth),
            "mismatches": mismatches}


def valid_pages(document, pages):
    if hasattr(document, "lines"):
        references = [document.total_source_page, *(line.source_page for line in document.lines)]
        return all(1 <= index <= len(pages) and pages[index - 1].strip() for index in references)
    return True


async def extraction(case, expected, key):
    data = (PDF_DIR / f"{case.pdf_layout}.pdf").read_bytes()
    try:
        pages = await parse_pdf(data)
    except ExtractionError as exc:
        return {"frozen_source_references_valid": False, "connected_status": "skipped",
                "parser_error": str(exc)}
    result = {"pages": len(pages), "frozen_source_references_valid": bool(valid_pages(expected, pages))}
    if not key:
        return result | {"connected_status": "skipped"}
    usage = []

    async def capture(response):
        if response.is_success:
            await response.aread()
            try:
                payload = response.json()
            except ValueError:
                return
            if not isinstance(payload, dict):
                return
            usage.append({"model": payload.get("model"), "usage": payload.get("usage")})

    start = perf_counter()
    async with httpx.AsyncClient(event_hooks={"response": [capture]}, trust_env=False) as client:
        extract = build_extractor(key, client) if case.kind == "PO" else build_invoice_extractor(key, client)
        try:
            actual = await extract(pages)
            if isinstance(actual, APDocument):
                actual = actual.document
            result.update(compare(expected, actual), connected_status="completed",
                          connected_source_references_valid=bool(valid_pages(actual, pages)))
        except ExtractionError as exc:
            result.update(connected_status="failed", error=str(exc))
    return result | {"latency_ms": round((perf_counter() - start) * 1000), "provider_usage": usage,
                     "cost": None}


def workflow_report(enabled: bool):
    if not enabled:
        return {"status": "skipped"}
    from tempfile import TemporaryDirectory

    # Only the selected local database tests run. All QBO writes are mocked.
    with TemporaryDirectory() as temp:
        xml = Path(temp) / "results.xml"
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", *WORKFLOW_TESTS, f"--junitxml={xml}"],
            cwd=ROOT, stdout=sys.stderr, check=False,
        )
        tests = ET.parse(xml).getroot().findall(".//testcase") if xml.exists() else []
    counts = Counter(
        "skipped" if test.find("skipped") is not None else
        "failed" if test.find("failure") is not None or test.find("error") is not None else "passed"
        for test in tests
    )
    return {"status": "passed" if result.returncode == 0 and counts["passed"] and
            not counts["skipped"] else "incomplete_or_failed", "total": len(tests), **counts}


async def run(args):
    locked = json.loads(LOCK.read_text())
    if locked != manifest() or len(locked["cases"]) != len(cases()):
        raise SystemExit("Dataset version, cases, or PDF digest do not match the frozen manifest.")
    key = os.getenv("OPENAI_API_KEY") if args.connected else None
    if args.connected and not key:
        raise SystemExit("Set OPENAI_API_KEY to opt in to DeepSeek extraction.")
    rows = []
    for case in cases():
        if args.split and case.split != args.split:
            continue
        document = typed_document(case)
        row = {"id": case.id, "split": case.split, "family": case.family,
               "decision": replay(case, document)}
        if case.pdf_layout:
            row["extraction"] = await extraction(case, document, key)
        rows.append(row)
    decisions = [row["decision"] for row in rows]
    extracted = [row["extraction"] for row in rows if "extraction" in row]
    workflow = workflow_report(args.workflow)
    failed = sum(not all(item["checks"].values()) for item in decisions)
    document_failures = sum(
        not item["frozen_source_references_valid"] or item["connected_status"] == "failed"
        or bool(item.get("mismatches")) or item.get("connected_source_references_valid") is False
        for item in extracted
    )
    status = int(bool(failed or document_failures or (args.workflow and workflow["status"] != "passed")))
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    report = {
        "dataset": VERSION, "dataset_digest": digest(LOCK.read_bytes()),
        "code_revision": revision.stdout.strip() or None,
        "module_digests": {
            path: digest((ROOT / path).read_bytes()) for path in (
                "backend/extraction.py", "backend/contracts.py", "backend/invoice_models.py",
                "backend/risk.py", "backend/invoice_matching.py", "backend/ap_workflow.py",
                "mcp_server/contracts.py", "evals/__main__.py",
            )
        },
        "as_of": AS_OF.isoformat(), "embedding": "frozen evidence; no embedding calls",
        "extraction_provider": {"url": DEEPSEEK_BASE_URL, "requested_model": DEEPSEEK_MODEL} if key else None,
        "summary": {
            "decision_cases": len(decisions), "decision_failures": failed,
            "pdf_cases": len(extracted), "pdf_failures": document_failures,
            "connected_attempted": sum(item["connected_status"] != "skipped" for item in extracted),
            "matched_fields": sum(item.get("matched_fields", 0) for item in extracted),
            "expected_fields_on_completed_calls": sum(item.get("expected_fields", 0) for item in extracted),
            "citation_correct_cases": sum(item["checks"]["citation_correctness"] for item in decisions),
            "cases_requiring_citations": sum(bool(item["expected_citations"]) for item in decisions),
            "connected_completed": sum(item["connected_status"] == "completed" for item in extracted),
            "connected_failed": sum(item["connected_status"] == "failed" for item in extracted),
            **{name: sum(item[name] for item in decisions) for name in (
                "missed_findings", "unexpected_findings", "false_block", "unsupported_approval"
            )},
        },
        "workflow": workflow, "cases": rows,
    }
    encoded = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.report:
        args.report.write_text(encoded)
    else:
        print(encoded, end="")
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("development", "held-out"))
    parser.add_argument("--connected", action="store_true", help="Send selected synthetic PDFs to DeepSeek.")
    parser.add_argument("--sku", action="store_true", help="Run the Phase 3 SKU shadow comparison.")
    parser.add_argument("--workflow", action="store_true", help="Run local PostgreSQL workflow tests with mocked QBO.")
    parser.add_argument("--report", type=Path, help="Save JSON here instead of standard output.")
    args = parser.parse_args()
    if args.sku:
        from evals.sku import benchmark
        key = os.getenv("OPENAI_API_KEY") if args.connected else None
        if args.connected and not key:
            parser.error("--connected requires OPENAI_API_KEY")
        comparison = asyncio.run(benchmark(key))
        output = json.dumps(comparison, indent=2) + "\n"
        if args.report:
            args.report.write_text(output)
        else:
            print(output, end="")
        bounded = comparison["summary"]["bounded"]
        raise SystemExit(int(bool(bounded["incorrect"] or bounded["missed"])))
    if args.workflow and not os.getenv("TEST_DATABASE_URL"):
        parser.error("--workflow requires TEST_DATABASE_URL for a disposable PostgreSQL test server")
    raise SystemExit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
