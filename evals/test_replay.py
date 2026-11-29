"""Regression tests for the evaluator's comparison and input validation."""

from dataclasses import replace

import pytest
from pydantic import ValidationError

from evals.__main__ import compare, replay, typed_document
from evals.v1.cases import cases


def test_replay_rejects_out_of_scope_and_incomplete_evidence():
    po = cases()[0]
    po.evidence["citations"][0]["region"] = "EU"
    with pytest.raises(ValueError, match="Ineligible frozen policy"):
        replay(po, typed_document(po))

    invoice = next(case for case in cases() if case.id == "ap-partial")
    del invoice.evidence["lines"][0]["received_quantity"]
    with pytest.raises(ValidationError, match="received_quantity"):
        replay(invoice, typed_document(invoice))


def test_false_approval_is_detected_by_independent_label():
    case = replace(cases()[0], expected_findings=("PRICE_VARIANCE",))
    report = replay(case, typed_document(case))
    assert report["unsupported_approval"]
    assert report["missed_findings"] == 1
    assert not report["checks"]["findings"]


def test_extraction_compares_numeric_values_and_source_pages():
    case = next(case for case in cases() if case.id == "pdf-po-two-pages")
    expected = typed_document(case)
    actual = typed_document(replace(case, document=case.document | {"grand_total": "240.00",
                                                                    "total_source_page": 1}))
    assert compare(expected, actual)["mismatches"] == ["/total_source_page"]
