"""One-bundle SKU selector evaluated alongside the bounded graph in shadow."""

from backend.sku_investigation import MAX_SOURCES, Source, Step, validated_evidence

CANDIDATE_VERSION = "verified-bundle-v1"


def select_candidate(sources: list[Source]) -> dict:
    verified = [source for source in sources if source.verified]
    candidates = {source.canonical_sku for source in verified}
    reason = "no_verified_source"
    evidence = []
    if len(sources) > MAX_SOURCES:
        reason = "evidence_budget"
    elif len(candidates) > 1:
        reason = "conflicting_sources"
    elif verified:
        step = Step(action="finish", candidate=verified[0].canonical_sku, source_ids=[row.ref for row in verified])
        evidence = validated_evidence(step, sources, sources)
        reason = "supported" if evidence else "unsupported_evidence"
    return {"version": CANDIDATE_VERSION, "candidate": evidence[0].canonical_sku if evidence else None,
            "source_ids": [source.ref for source in evidence], "termination": reason, "lookups": 1}
