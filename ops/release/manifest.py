"""Build the credential-free evidence record for a tested Git revision."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
FINGERPRINTS = (
    "evals/v1/manifest.json", "evals/sku.py", "evals/sku_candidate.py",
    "backend/extraction.py", "backend/sku_investigation.py", "backend/sku_candidate.py",
    "backend/contracts.py", "backend/invoice_models.py", "mcp_server/contracts.py",
    "mcp_server/server.py", "mcp_server/embeddings.py", "docker-compose.yml",
    "docker-compose.staging.yml", ".env.example",
)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text())


def build_manifest(replay_path: Path, candidate_path: Path) -> dict:
    from backend.extraction import DEEPSEEK_MODEL
    from backend.sku_candidate import CANDIDATE_VERSION
    from mcp_server.embeddings import FixtureEmbedder, OpenAIEmbedder

    def git(*args: str) -> str:
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()

    revision = git("rev-parse", "HEAD")
    changed = git("status", "--porcelain", "--untracked-files=no")
    if changed:
        raise SystemExit("Create release evidence from a checkout with clean tracked files.")

    paths = [ROOT / name for name in FINGERPRINTS]
    paths += sorted((ROOT / "seed/migrations").glob("*.sql"))
    fingerprints = {path.relative_to(ROOT).as_posix(): sha256(path.read_bytes()).hexdigest() for path in paths}
    replay = read_json(replay_path)
    candidate = read_json(candidate_path)
    if replay["code_revision"] != revision or replay["dataset_digest"] != fingerprints["evals/v1/manifest.json"]:
        raise SystemExit("Replay evidence does not match the checkout and dataset revision.")
    if (candidate["code_revision"] != revision or candidate["version"] != CANDIDATE_VERSION
            or candidate["mode"] != "fixture"):
        raise SystemExit("Candidate report does not match the fixture release profile.")

    summary = replay["summary"]
    baseline, bundle = (candidate["summary"][key] for key in ("baseline", "candidate"))
    candidate_cases = candidate["cases"]
    correction = candidate.get("development_case")
    dataset_lock = read_json(ROOT / "evals/v1/manifest.json")
    expected_cases = len(dataset_lock["cases"])
    expected_pdfs = len(dataset_lock["pdfs"])
    fixture_passed = (
        summary["decision_cases"] == expected_cases and summary["pdf_cases"] == expected_pdfs
        and summary["citation_correct_cases"] == summary["decision_cases"]
        and not any(summary[name] for name in (
            "decision_failures", "pdf_failures", "missed_findings", "unexpected_findings",
            "false_block", "unsupported_approval", "connected_attempted",
        ))
        and bool(candidate_cases) and baseline["passed"] == bundle["passed"] == len(candidate_cases)
        and baseline["incorrect_links"] == bundle["incorrect_links"] == 0
        and bundle["lookups"] < baseline["lookups"]
        and (correction is None or (correction["expected"] is not None
             and correction["candidate"]["candidate"] == correction["expected"]))
    )
    rollback = git("rev-parse", "HEAD^1")
    return {
        "schema": "procurement-release-evidence-v1",
        "code_revision": revision,
        "previous_git_revision": rollback,
        "fingerprints": fingerprints,
        "execution_profile": {
            "extraction": "fixture", "embedding_space": FixtureEmbedder.space,
            "configured_connected_model": DEEPSEEK_MODEL,
            "configured_connected_embedding_space": OpenAIEmbedder.space,
            "posting": "QuickBooks HTTP mocked in workflow tests",
        },
        "checks": {
            "fixture_benchmark": "passed" if fixture_passed else "failed",
            "postgres_workflow": replay["workflow"]["status"],
            "browser_and_staging": "see corresponding CI jobs on this revision",
            "connected_extraction": "pending",
            "connected_quickbooks": "pending",
            "hosted_rollback_and_alert_delivery": "pending",
        },
        "replay": {"dataset": replay["dataset"], "summary": summary, "workflow": replay["workflow"]},
        "sku": {"dataset": candidate["frozen_dataset"], "version": candidate["version"],
                "summary": candidate["summary"], "development_correction_replayed": correction is not None,
                "decision": "retain bounded baseline; verified bundle stays in shadow"},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--require-workflow", action="store_true")
    args = parser.parse_args()
    report = build_manifest(args.replay, args.candidate)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    accepted_workflow = {"passed"} if args.require_workflow else {"passed", "skipped"}
    if args.require_workflow and not report["sku"]["development_correction_replayed"]:
        raise SystemExit("CI release evidence requires the curated development correction replay.")
    raise SystemExit(int(report["checks"]["fixture_benchmark"] != "passed"
                         or report["checks"]["postgres_workflow"] not in accepted_workflow))


if __name__ == "__main__":
    main()
