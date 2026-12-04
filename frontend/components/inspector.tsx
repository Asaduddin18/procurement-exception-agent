"use client";

import { useState } from "react";
import { AlertTriangle, ArrowUpRight, Check, Clipboard, FileSearch, Mail, ShieldCheck } from "lucide-react";
import { request, label, money, type Action, type Finding, type RunDetail, type SkuProposal } from "../lib/procurement";

export function Status({ value }: { value: string }) {
  const tone = value === "APPROVED" || value === "SYNCED_TO_QBO" ? "green" : value === "AWAITING_REVIEW" || value === "DISPUTED"
    ? "amber" : value === "FAILED" || value === "REJECTED" ? "red" : "neutral";
  return <span className={"status " + tone}><span />{label(value)}</span>;
}

const skuCodes = new Set(["SKU_PRICE_MISSING", "SKU_MISSING_OR_AMBIGUOUS"]);

const findingHelp: Record<string, string> = {
  SKU_PRICE_MISSING: "This supplier SKU has no exact price in the approved catalog.",
  SKU_MISSING_OR_AMBIGUOUS: "This SKU could not be matched to one purchase order line.",
  FINANCE_APPROVAL_REQUIRED: "The total is above the limit for procurement approval.",
  STATEMENT_BLOCKED: "This document is an account statement. Ask the supplier for the original invoice.",
  PO_MISSING_OR_AMBIGUOUS: "Verify the purchase order number and supplier on the invoice.",
  QUANTITY_EXCEEDS_AVAILABLE: "Check the warehouse receipts and quantities already allocated to other invoices.",
  DUPLICATE: "Review the original invoice record before responding to the supplier.",
  IDENTITY_CONFLICT: "This invoice number is already recorded with different details.",
};

function ReviewSummary({ run, pending }: { run: RunDetail; pending: boolean }) {
  const decision = run.decision_evidence?.decision;
  if (run.status === "DISPUTED" && run.decision_evidence?.dispute_draft) {
    return <section className="review-summary">
      <h3>Dispute draft ready</h3>
      <p>Review and copy the draft when you’re ready to contact the supplier.</p>
      <a className="btn" href="#dispute-draft">Open dispute draft</a>
    </section>;
  }
  if (run.status !== "AWAITING_REVIEW") return null;
  const findings = decision?.findings ?? [];
  const hasSku = findings.some((finding) => skuCodes.has(finding.code) && finding.line_number !== null);
  const blocked = decision?.approval_blocked ?? true;
  const director = decision?.approval_tier === "FINANCE_DIRECTOR";
  const heading = pending ? "Decision submitted" : blocked ? "Approval blocked"
    : director ? "Finance Director sign-off required" : "Review required";
  const guidance = pending ? "The workflow is applying your decision. This view updates automatically."
    : hasSku && blocked ? "Investigate the supplier SKU and check the source. This document stays blocked during investigation."
    : blocked ? "Check the issues below. Approval requires compatible evidence. You can draft a dispute or reject the document."
    : director ? "Check the price and policy findings below. A Finance Director can approve this exception."
    : "Compare the reported values with the expected evidence, then choose a document decision.";
  return <section className="review-summary" aria-labelledby="next-review-step">
    <h3 id="next-review-step">{heading}</h3>
    <p role={pending ? "status" : undefined}>{guidance}</p>
    {!pending && findings.length > 0 && <ul className="review-issues">
      {[...new Set(findings.map((finding) => finding.code))].map((code) => <li key={code}>{label(code)}</li>)}
    </ul>}
    {!pending && <a className="btn primary" href={hasSku ? "#sku-investigation" : "#findings-title"}>
      {hasSku ? "Go to SKU investigation" : "Review flagged evidence"}
    </a>}
  </section>;
}

function FindingCard({ finding }: { finding: Finding }) {
  return (
    <article className="finding">
      <div className="flex items-center justify-between gap-3">
        <h4><AlertTriangle size={14} />{label(finding.code)}</h4>
        {finding.line_number !== null && <span className="small-tag">Line {finding.line_number}</span>}
      </div>
      {findingHelp[finding.code] && <p className="reference">{findingHelp[finding.code]}</p>}
      {(finding.observed !== null || finding.expected !== null) && (
        <dl className="comp">
          <div><dt>Observed</dt><dd>{finding.currency && finding.observed !== null
            ? money(finding.observed, finding.currency) : finding.observed ?? "—"}</dd></div>
          <div><dt>Expected</dt><dd>{finding.currency && finding.expected !== null
            ? money(finding.expected, finding.currency) : finding.expected ?? "—"}</dd></div>
        </dl>
      )}
      {finding.overcharge !== null && (
        <p className="variance">{money(finding.overcharge, finding.currency)} overcharge
          {finding.variance_percent !== null && " · " + finding.variance_percent + "% above catalog"}</p>
      )}
      {finding.contract_reference && <p className="reference">Contract · {finding.contract_reference}</p>}
      {finding.citation && (
        <details className="citation">
          <summary>{finding.citation.policy_id} v{finding.citation.version} · {finding.citation.source_location}</summary>
          <p>{finding.citation.content}</p>
        </details>
      )}
    </article>
  );
}

function SkuFeedback({ runId, proposal, credential }: {
  runId: string; proposal: SkuProposal; credential: string;
}) {
  const [decision, setDecision] = useState("accept");
  const [reason, setReason] = useState("");
  const [sku, setSku] = useState("");
  const [sources, setSources] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  if (!proposal.evidence_revision) return null;
  const outcome = !proposal.candidate && decision === "accept" ? "reject" : decision;
  async function submit() {
    setBusy(true);
    try {
      const result = await request<{ feedback_id: string }>(`runs/${runId}/sku-feedback`, {
        method: "POST",
        headers: { "X-Procurement-Reviewer": credential.trim(), "Content-Type": "application/json" },
        body: JSON.stringify({
          line_number: proposal.scope.line_number, proposal_id: proposal.proposal_id,
          revision: proposal.revision, evidence_revision: proposal.evidence_revision,
          decision: outcome, reason,
          ...(outcome === "correct" ? { corrected_sku: sku, source_ids: sources.split(",").map((id) => id.trim()).filter(Boolean) } : {}),
        }),
      });
      setMessage(`Feedback recorded. Reference: ${result.feedback_id}`);
      setSaved(true);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not record feedback.");
    } finally {
      setBusy(false);
    }
  }
  return <details className="my-2">
    <summary>Review SKU suggestion</summary>
    <div className="review-fields">
      <label>Feedback decision
        <select value={outcome} onChange={(event) => setDecision(event.target.value)}>
          {proposal.candidate && <option value="accept">Accept suggestion</option>}
          <option value="reject">Reject result</option>
          <option value="correct">Correct SKU</option>
        </select>
      </label>
      {outcome === "correct" && <>
        <label>Canonical SKU<input maxLength={120} value={sku} onChange={(event) => setSku(event.target.value)} /></label>
        <label>Source IDs, separated by commas<input maxLength={1200} value={sources} onChange={(event) => setSources(event.target.value)} /></label>
      </>}
      <label>Feedback reason<textarea maxLength={1000} value={reason} onChange={(event) => setReason(event.target.value)} /></label>
    </div>
    <button className="btn" disabled={busy || saved || !credential.trim() || !reason.trim()
      || (outcome === "correct" && (!sku.trim() || !sources.trim()))} onClick={() => void submit()}>
      Record SKU feedback
    </button>
    {message && <p role="status">{message}</p>}
  </details>;
}

function SkuInvestigation({ run, credential, setCredential }: {
  run: RunDetail; credential: string; setCredential: (value: string) => void;
}) {
  const [updates, setUpdates] = useState<Record<number, SkuProposal>>({});
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const lines = [...new Set(run.decision_evidence?.decision?.findings.filter(
    (finding) => skuCodes.has(finding.code)
  ).map((finding) => finding.line_number).filter((line): line is number => line !== null))];
  if (!lines.length) return null;

  const submit = async (line: number, proposal?: SkuProposal) => {
    setBusy(true);
    setMessage("");
    try {
      const headers = { "X-Procurement-Reviewer": credential.trim(), "Content-Type": "application/json" };
      if (proposal) {
        await request(`runs/${run.run_id}/confirm-sku-alias`, {
          method: "POST", headers, body: JSON.stringify({
            line_number: line, proposal_id: proposal.proposal_id, revision: proposal.revision,
          }),
        });
        setMessage("Alias recorded for review. The document approval remains blocked.");
      } else {
        const result = await request<SkuProposal>(`runs/${run.run_id}/investigate-sku`, {
          method: "POST", headers, body: JSON.stringify({ line_number: line }),
        });
        setUpdates((previous) => ({ ...previous, [line]: result }));
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "SKU request failed.");
    } finally {
      setBusy(false);
    }
  };

  return <section id="sku-investigation" className="review-form" aria-labelledby="sku-investigation-title">
    <h3 id="sku-investigation-title">Investigate the supplier SKU</h3>
    <p className="muted">Enter your reviewer token, then look up evidence for the flagged line.</p>
    <CredentialField credential={credential} setCredential={setCredential} />
    {lines.map((line) => {
      const stored = run.sku_proposals?.find((item) => item.scope.line_number === line);
      const local = updates[line];
      const proposal = local && (!stored || stored.revision <= local.revision) ? local : stored;
      return <div key={line} className="my-3">
        <button className="btn" disabled={busy || !credential.trim()} onClick={() => void submit(line)}>
          Investigate line {line}
        </button>
        {proposal && <div className="sku-result">
          <h4>{proposal.candidate ? "Suggested match" : "No supported match"}</h4>
          <p>{proposal.candidate
            ? `${proposal.scope.observed_sku} → ${proposal.candidate} (${proposal.scope.unit})`
            : `Unresolved: ${label(proposal.termination)}`}</p>
          {proposal.evidence.map((source) => <p key={source.ref}>{source.ref} · {source.reference}</p>)}
          <p className="muted">You can record feedback on this suggestion. Confirming an alias records the mapping separately. Document approval stays blocked.</p>
          {proposal.candidate && <button className="btn" disabled={busy || !credential.trim()}
            onClick={() => void submit(line, proposal)}>Confirm exact alias</button>}
          <SkuFeedback key={proposal.revision} runId={run.run_id} proposal={proposal} credential={credential} />
        </div>}
      </div>;
    })}
    {message && <p role="status">{message}</p>}
  </section>;
}

function CredentialField({ credential, setCredential }: {
  credential: string; setCredential: (value: string) => void;
}) {
  return <label className="review-field">Reviewer token
    <input autoComplete="off" type="password" required placeholder="Enter your reviewer token"
      value={credential} onChange={(event) => setCredential(event.target.value)} />
  </label>;
}

const decisionTitles: Record<Action, string> = {
  APPROVE: "Approve exception", DISPUTE: "Draft dispute email", REJECT: "Reject document",
};

function ReviewerForm({ run, resolve, credential, setCredential, hasSku }: {
  run: RunDetail; credential: string; setCredential: (value: string) => void; hasSku: boolean;
  resolve: (action: Action, notes: string, credential: string) => Promise<boolean>;
}) {
  const [notes, setNotes] = useState("");
  const [action, setAction] = useState<Action | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const decision = run.decision_evidence?.decision;
  const blocked = decision?.approval_blocked ?? true;
  const finance = decision?.approval_tier === "FINANCE_DIRECTOR";
  const invoice = run.document_type === "INVOICE";
  const titles = { ...decisionTitles, REJECT: invoice ? "Reject invoice" : "Reject PO" };
  const descriptions: Record<Action, string> = {
    APPROVE: blocked ? "Unavailable until compatible evidence is available."
      : finance ? "Requires a Finance Director token."
      : invoice ? "Allow the approved invoice to proceed toward QuickBooks posting."
      : "Accept the flagged differences and approve this PO.",
    DISPUTE: "Create a draft for you to review and send to the supplier.",
    REJECT: invoice ? "Close this invoice as rejected." : "Close this PO as rejected.",
  };
  const selected = action === "APPROVE" && blocked ? null : action;

  return (
    <form className="review-form" aria-labelledby="decision-title" onSubmit={async (event) => {
      event.preventDefault();
      if (!selected || !notes.trim() || !credential.trim() || submitting) return;
      setSubmitting(true);
      try {
        if (await resolve(selected, notes.trim(), credential.trim())) {
          setCredential("");
        }
      } finally {
        setSubmitting(false);
      }
    }}>
      <h3 id="decision-title"><ShieldCheck size={17} />Document decision</h3>
      <fieldset className="decision-options" disabled={submitting}>
        <legend>Choose what happens next</legend>
        {(["APPROVE", "DISPUTE", "REJECT"] as const).map((option) => (
          <label key={option} className="decision-option">
            <input type="radio" name="document-decision" checked={selected === option}
              disabled={option === "APPROVE" && blocked} onChange={() => setAction(option)} />
            <span><strong>{titles[option]}</strong><small>{descriptions[option]}</small></span>
          </label>
        ))}
      </fieldset>
      {selected && <>
        <div className="review-fields">
          <label>Reviewer notes
            <textarea autoComplete="off" required placeholder="Explain why you chose this outcome"
              maxLength={2000} value={notes} onChange={(event) => setNotes(event.target.value)} rows={2} />
          </label>
          {!hasSku && <CredentialField credential={credential} setCredential={setCredential} />}
          {hasSku && !credential.trim() && <a href="#sku-investigation">Enter your reviewer token in SKU investigation</a>}
        </div>
        <button type="submit" className={"btn " + (selected === "REJECT" ? "danger" : "primary")}
          disabled={!notes.trim() || !credential.trim() || submitting}>
          {submitting ? "Submitting…" : titles[selected]}
        </button>
      </>}
    </form>
  );
}

export function Inspector({ run, pending, resolve }: {
  run: RunDetail; pending: boolean;
  resolve: (action: Action, notes: string, credential: string) => Promise<boolean>;
}) {
  const [credential, setCredential] = useState("");
  const [copyState, setCopyState] = useState("");
  const [retryToken, setRetryToken] = useState("");
  const [retryMessage, setRetryMessage] = useState("");
  const invoice = run.ap?.evidence.document;
  const po = run.document_type === "INVOICE" && invoice?.lines ? {
    ...invoice, currency: invoice.currency ?? "", grand_total: invoice.total_amount ?? "",
    payment_terms: "Invoice", lines: invoice.lines,
  } : run.extracted_po;
  const evidence = run.decision_evidence;
  const findings = evidence?.decision?.findings ?? [];
  const hasSku = findings.some((finding) => skuCodes.has(finding.code) && finding.line_number !== null);
  const flagged = new Set(findings.map((item) => item.line_number));
  const draft = evidence?.dispute_draft;
  return (
    <>
      <ReviewSummary run={run} pending={pending} />
      {run.document_type === "INVOICE" && <section className="inset">
        <div className="inset-head"><h3>Three-way invoice match</h3></div>
        <p className="inset-empty">Invoice {invoice?.invoice_number ?? invoice?.document_type ?? "extracting"}
          {run.status === "APPROVED" && " · Approved; awaiting QuickBooks connection or posting"}
          {run.ap?.posting?.qbo_bill_id && " · QuickBooks Bill " + run.ap.posting.qbo_bill_id}
          {run.ap?.posting?.qbo_attachable_id && " · Source PDF attached"}</p>
        <div className="table-scroll"><table aria-label="Three-way invoice comparison">
          <thead><tr><th>SKU</th><th>PO Ordered</th><th>Warehouse Received</th><th>Previously allocated</th><th>Vendor Billed</th><th>Exceptions</th></tr></thead>
          <tbody>{invoice?.lines?.map((line) => {
            const matches = run.ap?.evidence.match_snapshot.lines?.filter((row) => row.sku === line.sku) ?? [];
            const matched = matches.length === 1 ? matches[0] : null;
            const flags = findings.filter((finding) => finding.line_number === line.line_number);
            return <tr key={line.line_number} className={flags.length ? "flagged" : ""}>
              <td>{line.sku}</td><td>{matched?.ordered_quantity ?? "Review mapping"}</td>
              <td>{matched?.received_quantity ?? "—"}</td><td>{matched?.allocated_quantity ?? "—"}</td>
              <td>{line.quantity} {line.unit}</td>
              <td>{flags.map((finding) => <span className="status red" key={finding.code}>{label(finding.code)}</span>)}</td>
            </tr>;
          })}</tbody>
        </table></div>
      </section>}
      <div className="inspector-grid">
        <section className="inset" aria-labelledby="lines-title">
          <div className="inset-head"><FileSearch size={16} /><h3 id="lines-title">Extracted line items</h3>
            <span className="small-tag">{po?.lines.length ?? 0} items</span></div>
          {po ? <>
            <div className="table-scroll"><table className="line-table">
              <thead><tr><th scope="col">Line / SKU</th><th scope="col">Qty</th><th scope="col">Unit price</th><th scope="col">Line total</th></tr></thead>
              <tbody>{po.lines.map((line) => (
                <tr key={line.line_number} className={flagged.has(line.line_number) ? "flagged" : ""}>
                  <td><div className="line-sku"><span className="line-number">{line.line_number.toString().padStart(2, "0")}</span>
                    <span><strong>{line.sku}</strong><small>{line.description} · p. {line.source_page}</small></span>
                    {flagged.has(line.line_number) && <AlertTriangle size={14} aria-label="Flagged line" />}
                  </div></td>
                  <td>{line.quantity} {line.unit}</td>
                  <td>{money(line.unit_price, po.currency)}</td>
                  <td>{money(line.line_total, po.currency)}</td>
                </tr>
              ))}</tbody>
            </table></div>
            <div className="line-total"><span>Payment terms <strong>{po.payment_terms}</strong></span>
              <span>Grand total <strong>{money(po.grand_total, po.currency)}</strong></span></div>
          </> : <p className="empty inset-empty">{run.error_code ? label(run.error_code) : "Line items appear after extraction."}</p>}
        </section>

        <section className="inset" aria-labelledby="findings-title">
          <div className="inset-head"><ShieldCheck size={16} /><h3 id="findings-title">Catalog &amp; policy findings</h3>
            <span className="small-tag">{findings.length} {findings.length === 1 ? "finding" : "findings"}</span></div>
          <div className="findings">
            {findings.map((finding, index) => (
              <FindingCard key={finding.code + ":" + (finding.line_number ?? index)} finding={finding} />
            ))}
            {!findings.length && <p className="empty inset-empty">{evidence?.decision
              ? "No catalog or policy exceptions." : "Findings appear after policy evaluation."}</p>}
          </div>
        </section>
      </div>

      {run.document_type === "INVOICE" && run.error_code === "qbo_sync_pending" &&
        <section className="review-form">
          <p>QuickBooks posting needs attention. Confirm the connection, then retry.</p>
          <label>Posting reviewer token<input type="password" autoComplete="off" value={retryToken}
            onChange={(event) => setRetryToken(event.target.value)} /></label>
          <button className="btn" disabled={!retryToken} onClick={async () => {
            try {
              await request("runs/" + run.run_id + "/retry-sync", {
                method: "POST", headers: { "X-Procurement-Reviewer": retryToken },
              });
              setRetryToken(""); setRetryMessage("QuickBooks retry queued.");
            } catch (error) {
              setRetryMessage(error instanceof Error ? error.message : "Retry failed.");
            }
          }}>Retry QuickBooks Sync</button>
          {retryMessage && <p role="status">{retryMessage}</p>}
        </section>}
      {run.status === "AWAITING_REVIEW" && !pending && <>
        <SkuInvestigation run={run} credential={credential} setCredential={setCredential} />
        <ReviewerForm run={run} resolve={resolve} credential={credential} setCredential={setCredential} hasSku={hasSku} />
      </>}
      {evidence?.resolution && (
        <p className="resolution"><Check size={15} />{label(evidence.resolution.action)} · {evidence.resolution.actor_id}
          <span>{evidence.resolution.notes}</span></p>
      )}
      {draft && <section id="dispute-draft" className="review-form draft">
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <h3><Mail size={17} />Dispute email draft</h3>
          <button className="btn" onClick={async () => {
            try {
              await navigator.clipboard.writeText(draft);
              setCopyState("Draft copied.");
            } catch {
              setCopyState("Clipboard unavailable. Select and copy the draft.");
            }
          }}><Clipboard size={15} />Copy draft <ArrowUpRight size={13} /></button>
        </div>
        {copyState && <p className="muted" role="status">{copyState}</p>}
        <pre>{draft}</pre>
      </section>}
    </>
  );
}
