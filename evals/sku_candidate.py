"""Replay a curated correction and compare the candidate on frozen SKU cases."""

import argparse
import asyncio
import json
from pathlib import Path
import subprocess
from time import perf_counter
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.sku_candidate import CANDIDATE_VERSION, select_candidate
from backend.sku_investigation import MAX_SOURCES, Source
from evals.sku import CASES, benchmark


class CuratedCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset: Literal["sku-feedback-v1"]
    case_id: str = Field(pattern="^review-[a-f0-9]{64}$")
    split: Literal["development"]
    sources: list[Source] = Field(max_length=MAX_SOURCES + 1)
    expected: str | None
    observed_baseline: str | None
    lineage: dict


async def compare_candidate(curated: CuratedCase | None = None) -> dict:
    baseline = await benchmark()
    rows = []
    for (name, sources, expected), previous in zip(CASES, baseline["cases"], strict=True):
        start = perf_counter()
        candidate = select_candidate(sources)
        candidate["elapsed_ms"] = round((perf_counter() - start) * 1000, 2)
        rows.append({"id": name, "expected": expected, "baseline": previous["bounded"], "candidate": candidate})
    report = {"version": CANDIDATE_VERSION, "frozen_dataset": baseline["dataset"], "mode": "fixture",
              "cases": rows, "summary": {}}
    for strategy in ("baseline", "candidate"):
        report["summary"][strategy] = {
            "passed": sum(row[strategy]["candidate"] == row["expected"] for row in rows),
            "incorrect_links": sum(row[strategy]["candidate"] is not None
                                   and row[strategy]["candidate"] != row["expected"] for row in rows),
            "lookups": sum(row[strategy]["lookups"] for row in rows),
            "elapsed_ms": round(sum(row[strategy]["elapsed_ms"] for row in rows), 2),
            "provider_calls": 0,
        }
    if curated:
        report["development_case"] = {
            "case_id": curated.case_id, "lineage": curated.lineage, "expected": curated.expected,
            "observed_baseline": curated.observed_baseline, "candidate": select_candidate(curated.sources),
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--feedback-case", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    case = CuratedCase.model_validate_json(args.feedback_case.read_bytes()) if args.feedback_case else None
    report = asyncio.run(compare_candidate(case))
    revision = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
    report["code_revision"] = revision.stdout.strip() or None
    rendered = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.report:
        args.report.write_text(rendered)
    else:
        print(rendered, end="")
    raise SystemExit(int(
        report["summary"]["candidate"]["passed"] != len(CASES)
        or (case is not None and report["development_case"]["candidate"]["candidate"] != case.expected)
    ))


if __name__ == "__main__":
    main()
