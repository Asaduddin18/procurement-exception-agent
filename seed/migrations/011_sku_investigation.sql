CREATE TABLE vendor_sku_sources (
    source_id text NOT NULL CHECK (source_id ~ '^[a-z0-9][a-z0-9_-]{0,99}$'),
    version integer NOT NULL CHECK (version > 0),
    vendor_id text NOT NULL,
    observed_sku text NOT NULL,
    canonical_sku text NOT NULL,
    unit text NOT NULL,
    record_type text NOT NULL CHECK (record_type IN ('ALIAS', 'CROSS_REFERENCE')),
    verified boolean NOT NULL,
    active boolean NOT NULL,
    effective_from date NOT NULL,
    effective_until date,
    reference text NOT NULL CHECK (length(reference) BETWEEN 1 AND 500),
    PRIMARY KEY (source_id, version),
    FOREIGN KEY (vendor_id, canonical_sku) REFERENCES price_catalog (vendor_id, sku),
    CHECK (effective_until IS NULL OR effective_until > effective_from)
);

CREATE INDEX vendor_sku_sources_scope_idx ON vendor_sku_sources (vendor_id, observed_sku, unit);

CREATE TABLE sku_investigations (
    proposal_id uuid PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES procurement_runs (run_id),
    line_number integer NOT NULL CHECK (line_number > 0),
    revision integer NOT NULL CHECK (revision > 0),
    proposal jsonb NOT NULL,
    UNIQUE (run_id, line_number)
);

CREATE TABLE reviewed_vendor_sku_aliases (
    vendor_id text NOT NULL,
    observed_sku text NOT NULL,
    unit text NOT NULL,
    canonical_sku text NOT NULL,
    proposal_id uuid NOT NULL REFERENCES sku_investigations (proposal_id),
    revision integer NOT NULL,
    evidence jsonb NOT NULL,
    reviewer text NOT NULL,
    reviewed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (vendor_id, observed_sku, unit),
    FOREIGN KEY (vendor_id, canonical_sku) REFERENCES price_catalog (vendor_id, sku)
);
