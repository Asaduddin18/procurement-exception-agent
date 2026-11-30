CREATE TABLE sku_proposal_evidence_snapshots (
    proposal_id uuid NOT NULL REFERENCES sku_investigations (proposal_id),
    revision integer NOT NULL CHECK (revision > 0),
    evidence_revision text NOT NULL CHECK (evidence_revision ~ '^[a-f0-9]{64}$'),
    sources jsonb NOT NULL CHECK (jsonb_typeof(sources) = 'array'),
    PRIMARY KEY (proposal_id, revision),
    UNIQUE (proposal_id, revision, evidence_revision)
);

CREATE TABLE sku_reviewer_feedback (
    feedback_id uuid PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES procurement_runs (run_id),
    proposal_id uuid NOT NULL,
    revision integer NOT NULL,
    evidence_revision text NOT NULL,
    reviewer text NOT NULL,
    review jsonb NOT NULL CHECK (jsonb_typeof(review) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (proposal_id, revision, reviewer),
    FOREIGN KEY (proposal_id, revision, evidence_revision)
      REFERENCES sku_proposal_evidence_snapshots (proposal_id, revision, evidence_revision)
);
