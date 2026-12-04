# Release acceptance record

## Decision

Retain the bounded SKU investigator as the reviewer-facing baseline. Keep the verified-bundle candidate in shadow. The synthetic comparison shows fewer logical steps with identical outputs. Live provider and broader vendor evidence are required before promotion.

## Evidence

| Gate | Evidence and status |
| --- | --- |
| Offline fixture baseline | Phase 1 established 30/30 decisions and 5/5 PDF checks. Release CI reruns the full benchmark and binds the counts to the tested revision in `release-manifest.json`. |
| Financial safety and workflow recovery | CI exercises PostgreSQL checkpoints, invoice identity, unsupported approvals and mocked QuickBooks writes. Review the PostgreSQL workflow record for the tested revision. |
| Local startup and UI | The Chromium workflow builds and starts a clean fixture stack and exercises actual uploads, review and feedback. Review the browser job and its screenshots. |
| Private staging | The disposable staging job checks access, worker stop and resume, pending job diagnostics, fixture shadow comparison and database restore. |
| Connected DeepSeek | Pending a fresh configured provider run for the release revision. |
| Connected QuickBooks | Pending a fresh sandbox run with Bill, linked PO line, original attachment and duplicate proof. |
| Persistent staging | Hosted alert delivery and application image rollback remain open. Database restore evidence is separate. |

The CI artifact includes the code revision, prior Git parent, dataset and source fingerprints, migration checksums, adapter/model settings, evaluation outcomes and shadow decision. Use the previous accepted **deployed** revision as the rollback target after checking checkpoint compatibility. The Git parent in the manifest is a source reference. No hosted release tag or rollback exercise is recorded here.

Use the [acceptance runbook](../runbooks/release_acceptance.md) for exact reproduction commands and the connected verification procedure.
