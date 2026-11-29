"""Compare SKU approaches against frozen synthetic evidence."""

import asyncio
from datetime import date
from time import perf_counter
from uuid import UUID

from backend.sku_investigation import (
    Scope, Source, Step, ToolResult, build_selector, fixture_selector, investigate, validated_evidence,
)


def reference(ref, sku, *, verified=True, alias=False):
    return Source(ref=ref, canonical_sku=sku, verified=verified, reference="Synthetic catalog bulletin",
                  record_type="ALIAS" if alias else "CROSS_REFERENCE")


CASES = (
    ("confirmed-alias", [reference("a:1", "VALVE", alias=True)], "VALVE"),
    ("cross-reference", [reference("b:2", "VALVE")], "VALVE"),
    ("misleading-hint", [reference("b:2", "VALVE"), reference("h:1", "CLAMP", verified=False)], "VALVE"),
    ("hint-only", [reference("h:1", "CLAMP", verified=False)], None),
    ("conflict", [reference("a:1", "VALVE", alias=True), reference("c:1", "CLAMP")], None),
    ("no-scope-evidence", [], None),
)


async def benchmark(key: str | None = None):
    mode = "deepseek" if key else "fixture"
    cases = []
    for index, (name, sources, expected) in enumerate(CASES, 1):
        scope = Scope(run_id=UUID(int=index), line_number=1, vendor_id="synthetic", observed_sku="UNKNOWN",
                      unit="EA", as_of=date(2026, 11, 29))
        usage = []
        selector = build_selector(key, usage) if key else fixture_selector
        start = perf_counter()
        # The baseline receives an unknown SKU and finds no literal catalog match.
        exact = {"candidate": None, "lookups": 1, "elapsed_ms": round((perf_counter() - start) * 1000, 2)}
        start = perf_counter()
        one_shot = {"candidate": None, "lookups": 1}
        try:
            if key:
                async with asyncio.timeout(8):
                    choice = await build_selector(key, usage, one_shot=True)(scope, [ToolResult(tool="sources", requested=[],
                                                                 results=[row.model_dump() for row in sources])])
            else:
                selected = [row for row in sources if row.verified]
                choice = Step(action="finish", candidate=selected[0].canonical_sku,
                              source_ids=[selected[0].ref]) if selected else Step(action="abstain")
            evidence = validated_evidence(choice, sources, sources)
            one_shot["candidate"] = evidence[0].canonical_sku if evidence else None
        except Exception as exc:
            one_shot["error"] = type(exc).__name__
        one_shot["elapsed_ms"] = round((perf_counter() - start) * 1000, 2)
        one_shot["usage"] = list(usage)
        usage.clear()
        start = perf_counter()
        proposal = await investigate(scope, sources, selector, mode=mode)
        agent = {"candidate": proposal.candidate, "lookups": len(proposal.history),
                 "trace": [row.tool for row in proposal.history], "usage": list(usage),
                 "termination": proposal.termination, "elapsed_ms": round((perf_counter() - start) * 1000, 2)}
        cases.append({"id": name, "expected": expected, "exact": exact, "one_shot": one_shot, "bounded": agent})

    summary = {}
    for name in ("exact", "one_shot", "bounded"):
        summary[name] = {
            "supported": sum(row["expected"] is not None and row[name]["candidate"] == row["expected"] for row in cases),
            "incorrect": sum(row[name]["candidate"] is not None and row[name]["candidate"] != row["expected"] for row in cases),
            "appropriate_abstentions": sum(row["expected"] is None and row[name]["candidate"] is None for row in cases),
            "missed": sum(row["expected"] is not None and row[name]["candidate"] is None for row in cases),
            "lookups": sum(row[name]["lookups"] for row in cases),
            "cost": None,
        }
    return {"mode": mode, "dataset": "sku-shadow-v1", "cases": cases, "summary": summary}
