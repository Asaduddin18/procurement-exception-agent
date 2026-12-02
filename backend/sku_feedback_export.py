"""Review and export a single explicitly selected synthetic feedback example."""

import argparse
import asyncio
import json
import os
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from backend.sku_feedback import evidence_digest
from backend.sku_investigation import MAX_SOURCES, Source
from backend.store import IngestionStore
from seed.generate_pdfs import OUTPUT_DIR

FIXTURE = "PO-2026-421_Unknown_SKU.pdf"


async def curate_feedback(connection, feedback_id: UUID) -> dict:
    cursor = await connection.execute("""
        SELECT f.proposal_id, f.revision, f.evidence_revision, f.review, s.sources, e.sha256, a.details
        FROM sku_reviewer_feedback f
        JOIN sku_proposal_evidence_snapshots s USING (proposal_id, revision, evidence_revision)
        JOIN processed_events e ON e.run_id=f.run_id
        JOIN audit_logs a ON a.run_id=f.run_id AND a.event_key='sku:' || f.proposal_id || ':' || f.revision
        WHERE f.feedback_id=%s
    """, (feedback_id,))
    row = await cursor.fetchone()
    if not row or row["sha256"] != sha256((OUTPUT_DIR / FIXTURE).read_bytes()).hexdigest():
        raise ValueError("Only explicitly selected feedback on the bundled synthetic SKU document can be exported.")
    sources = [Source.model_validate(item) for item in row["sources"]]
    if evidence_digest(sources) != row["evidence_revision"]:
        raise ValueError("The source snapshot differs from the reviewed revision.")
    label = row["review"]["label"]
    verified = {item.ref: item.canonical_sku for item in sources if item.verified}
    candidates = set(verified.values())
    expected = next(iter(candidates)) if len(candidates) == 1 else None
    if len(sources) > MAX_SOURCES or label["candidate"] != expected or not set(label["source_ids"]) <= verified.keys():
        raise ValueError("Review label disagrees with verified evidence. Keep it out of the dataset.")

    sku_tokens = {sku: f"SKU_{index}" for index, sku in enumerate(
        sorted({source.canonical_sku for source in sources}), 1)}
    curated_sources = [
        {"ref": f"source-{index}:1", "canonical_sku": sku_tokens[source.canonical_sku],
         "record_type": source.record_type, "verified": source.verified, "reference": "Synthetic source"}
        for index, source in enumerate(sorted(sources, key=lambda item: item.ref), 1)
    ]
    # One case per proposal revision, regardless of how many reviewers submitted feedback.
    origin = sha256(f'{row["proposal_id"]}:{row["revision"]}:{row["evidence_revision"]}'.encode()).hexdigest()
    return {
        "dataset": "sku-feedback-v1", "case_id": f"review-{origin}", "split": "development",
        "sources": curated_sources, "expected": sku_tokens.get(label["candidate"]),
        "observed_baseline": sku_tokens.get(row["details"]["candidate"]),
        "lineage": {"fixture_sha256": row["sha256"], "proposal_revision": row["revision"],
                    "evidence_revision": row["evidence_revision"], "review_id_sha256": sha256(str(feedback_id).encode()).hexdigest()},
    }


async def run(args):
    async with await IngestionStore(os.environ["DATABASE_URL"]).connect() as conn:
        await conn.execute("SET TRANSACTION READ ONLY")
        item = await curate_feedback(conn, args.feedback_id)
    if args.output:
        with args.output.open("x") as output:
            json.dump(item, output, indent=2, sort_keys=True)
            output.write("\n")
    else:
        print(json.dumps(item, indent=2, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("feedback_id", type=UUID)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        asyncio.run(run(args))
    except (ValueError, FileExistsError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
