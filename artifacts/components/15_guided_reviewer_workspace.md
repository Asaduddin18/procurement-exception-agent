# Guided reviewer workspace

## Purpose

Help a reviewer understand why a document paused, inspect the relevant evidence, and choose an available next action.

## Research and design plan

- [GOV.UK Check answers](https://design-system.service.gov.uk/patterns/check-answers/) and [Button](https://design-system.service.gov.uk/components/button/) place the decision after a checkable summary and give the main action a clear label. Put the reason for review first and use one submission button for the selected outcome.
- [GitHub's review workflow](https://docs.github.com/en/pull-requests/how-tos/review-pull-requests/reviewing-proposed-changes-in-a-pull-request) separates reviewing evidence from choosing and submitting an outcome. Keep the document comparison visible and ask for notes only after the reviewer chooses an outcome.
- [Microsoft Research's human–AI interaction guidelines](https://www.microsoft.com/en-us/research/blog/guidelines-for-human-ai-interaction-design/) encourage explaining suggestions and supporting corrections. Put SKU evidence, optional feedback and alias confirmation in a separate investigation area and explain what each action changes.

## States and contracts

| State | Guidance |
| --- | --- |
| Exception can be approved | Review findings, then choose a resolution. |
| Finance Director required | Identify who may approve. Drafting a dispute and rejection remain separately available. |
| SKU exception blocks approval | Investigate the affected line and inspect sources. SKU feedback and alias confirmation leave the current approval block in place. |
| Other approval blocker | Show the relevant issue and explain the missing or incompatible evidence. Offer eligible resolution actions. |
| Decision queued | Show that the workflow is applying the decision and prevent resubmission from the current screen. |
| Dispute draft ready | Provide a direct link to the draft and state that it has not been sent. |

The UI maps the existing run state, approval tier, and evidence to guidance. FastAPI remains the authority for role checks and resolution. A reviewer token lives in memory for the selected run.

## Verification

Run the Control Tower Playwright suite against the disposable fixture stack. It exercises Finance Director authorization, invoice dispute, statement blocking, and the SKU investigation and feedback path. The suite captures desktop and narrow-screen screenshots.
