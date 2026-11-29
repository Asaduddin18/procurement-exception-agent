"""Synthetic v1 benchmark. Expected outcomes are authored independently of runtime rules."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

AS_OF = date(2026, 10, 19)
SKU = "SS-316 Valve"
VENDOR = "Apex Industrial Supply"
VENDOR_FACTS = dict(vendor_id="apex", vendor_name=VENDOR, payment_terms_days=30,
                    contract_reference="BENCHMARK-CONTRACT-1")


@dataclass(frozen=True)
class Case:
    id: str
    family: str
    split: str
    kind: str
    document: dict
    evidence: dict
    expected_findings: tuple[str, ...]
    expected_blocked: bool
    expected_tier: str | None
    expected_qbo_jobs: int = 0
    expected_citations: tuple[int, ...] = ()
    pdf_layout: str | None = None


def document(kind, *, rate="120", quantity="2", freight="0", total_page=1, **updates):
    amount = Decimal(rate) * Decimal(quantity)
    total = str(amount + Decimal(freight))
    data = dict(vendor_name=VENDOR, po_number="BENCH-PO-1", currency="USD",
                total_source_page=total_page, lines=[dict(
                    line_number=1, sku=SKU, description="Stainless steel valve", unit="EA",
                    quantity=quantity, unit_price=rate, line_total=str(amount), source_page=1,
                )])
    if kind == "PO":
        data.update(payment_terms="Net-30", grand_total=total, freight=freight, tax="0", discount="0")
    else:
        data.update(document_type="INVOICE", invoice_number="BENCH-INV-1", total_amount=total,
                    freight_amount=freight, tax_amount="0", discount_amount="0")
    return data | updates


def po_evidence():
    policy = dict(policy_id="US-PROCUREMENT", version=2026)
    return dict(
        evaluated_on=AS_OF.isoformat(), vendor=VENDOR_FACTS.copy(),
        prices=[dict(sku=SKU, description="Stainless steel valve", currency="USD",
                     unit="EA", unit_price="120")],
        rules=[dict(policy, rule_code=code, rule_value=value, currency=currency, source_chunk_number=i)
               for i, (code, value, currency, _) in enumerate(RULES, 1)],
        citations=[dict(policy, chunk_number=i, status="ACTIVE", effective_date="2026-01-01",
                        category="procurement", region="US", source_location=f"Section {i}",
                        content=content, cosine_distance=0.1)
                   for i, (_, _, _, content) in enumerate(RULES, 1)],
    )


RULES = (
    ("PAYMENT_TERMS_DAYS", "30", None, "Payment terms are Net-30."),
    ("FINANCE_DIRECTOR_CAP", "10000", "USD", "Amounts above USD 10,000 require Finance Director approval."),
    ("PRICE_VARIANCE_FRACTION", "0.05", None, "Price increases above 5% require review."),
)


def ap_evidence(**line_changes):
    return dict(orders=[dict(is_open=True, currency="USD")], lines=[dict(
        qbo_line_id="1", sku=SKU, unit="EA", is_active=True, unit_price="120",
        catalog_price="120", catalog_unit="EA", ordered_quantity="10",
        received_quantity="6", allocated_quantity="4",
    ) | line_changes])


def po(case_id, family, flags=(), *, blocked=False, tier=None, cites=(), evidence=None, **doc):
    split = "held-out" if family in {"commercial-conflict", "scope-loss"} else "development"
    return Case(case_id, family, split, "PO", document("PO", **doc),
                po_evidence() | (evidence or {}), flags, blocked,
                tier or ("PROCUREMENT_REVIEWER" if flags else None), expected_citations=cites)


def ap(case_id, family, flags=(), *, blocked=False, evidence=None, **doc):
    split = "held-out" if family in {"ambiguous-reference", "surcharge"} else "development"
    return Case(case_id, family, split, "AP", document("AP", **doc),
                evidence if evidence is not None else ap_evidence(), flags, blocked,
                "PROCUREMENT_REVIEWER", expected_qbo_jobs=int(not flags))


def cases():
    return [
        po("po-clean", "po-price"),
        po("po-exact-five-percent", "po-price", rate="126"),
        po("po-over-five-percent", "po-price", ("PRICE_VARIANCE",), rate="126.01", cites=(3,)),
        po("po-discounted", "po-price", rate="110"),
        po("po-exact-cap", "po-authority", freight="9760"),
        po("po-over-cap", "po-authority", ("FINANCE_APPROVAL_REQUIRED",), freight="9760.01",
           tier="FINANCE_DIRECTOR", cites=(2,)),
        po("po-terms", "po-terms", ("PAYMENT_TERMS_MISMATCH",), payment_terms="Net-15", cites=(1,)),
        po("po-unknown-terms", "po-terms", ("UNRECOGNIZED_PAYMENT_TERMS",),
           payment_terms="Due immediately", blocked=True),
        po("po-missing-price", "commercial-conflict", ("SKU_PRICE_MISSING",),
           evidence={"prices": []}, blocked=True),
        po("po-incompatible-price", "commercial-conflict", ("SKU_PRICE_INCOMPATIBLE",),
           evidence={"prices": [po_evidence()["prices"][0] | {"unit": "BOX"}]}, blocked=True),
        po("po-conflicting-vendor", "commercial-conflict",
           ("CONTRACT_EVIDENCE_CHANGED", "APPROVED_RULES_UNAVAILABLE", "VENDOR_NOT_FOUND", "SKU_PRICE_MISSING"),
           evidence={"issue": "CONTRACT_EVIDENCE_CHANGED", "vendor": None, "rules": [], "prices": [],
                     "citations": []}, blocked=True),
        po("po-missing-rule", "scope-loss", ("APPROVED_RULES_UNAVAILABLE",),
           evidence={"rules": po_evidence()["rules"][:2]}, blocked=True),
        po("po-missing-citation", "scope-loss", ("POLICY_CITATION_MISSING",),
           evidence={"citations": po_evidence()["citations"][:2]}, blocked=True),
        ap("ap-partial", "receipt-capacity"),
        ap("ap-over-available", "receipt-capacity", ("QUANTITY_EXCEEDS_AVAILABLE",), quantity="3", blocked=True),
        ap("ap-no-receipts", "receipt-capacity", ("QUANTITY_EXCEEDS_AVAILABLE",),
           evidence=ap_evidence(received_quantity="0", allocated_quantity="0"), blocked=True),
        ap("ap-exact-tolerance", "ap-price", rate="122"),
        ap("ap-over-tolerance", "ap-price", ("PO_PRICE_VARIANCE", "CONTRACT_PRICE_VARIANCE"), rate="122.01"),
        ap("ap-freight", "surcharge", ("FREIGHT_UNAUTHORIZED",), freight="10"),
        ap("ap-po-absent", "ambiguous-reference", ("PO_MISSING_OR_AMBIGUOUS",),
           evidence=dict(orders=[], lines=[]), blocked=True),
        ap("ap-po-ambiguous", "ambiguous-reference", ("PO_MISSING_OR_AMBIGUOUS",),
           evidence=dict(orders=ap_evidence()["orders"] * 2, lines=[]), blocked=True),
        ap("ap-sku-ambiguous", "ambiguous-reference", ("SKU_MISSING_OR_AMBIGUOUS",),
           evidence=ap_evidence() | {"lines": ap_evidence()["lines"] * 2}, blocked=True),
        ap("ap-wrong-unit", "ambiguous-reference", ("UOM_MISMATCH",),
           evidence=ap_evidence(unit="BOX"), blocked=True),
        ap("ap-missing-catalog", "ambiguous-reference", ("CATALOG_EVIDENCE_MISSING",),
           evidence=ap_evidence(catalog_price=None, catalog_unit=None), blocked=True),
        ap("ap-closed", "ambiguous-reference", ("PO_CLOSED",),
           evidence=ap_evidence() | {"orders": [dict(is_open=False, currency="USD")]}, blocked=True),
        Case("pdf-po-table", "table-layout", "development", "PO", document("PO"), po_evidence(),
             (), False, None, pdf_layout="table"),
        Case("pdf-po-two-pages", "continued-layout", "held-out", "PO",
             document("PO", total_page=2), po_evidence(), (), False, None, pdf_layout="continued"),
        Case("pdf-invoice-labeled", "labels-layout", "development", "AP", document("AP"), ap_evidence(),
             (), False, "PROCUREMENT_REVIEWER", 1, pdf_layout="labels"),
        Case("pdf-invoice-compact", "compact-layout", "held-out", "AP", document("AP"), ap_evidence(),
             (), False, "PROCUREMENT_REVIEWER", 1, pdf_layout="compact"),
        Case("pdf-statement", "statement-layout", "held-out", "AP", {"document_type": "STATEMENT"}, {},
             ("STATEMENT_BLOCKED",), True, "PROCUREMENT_REVIEWER", pdf_layout="statement"),
    ]
