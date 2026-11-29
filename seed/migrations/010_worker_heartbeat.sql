CREATE TABLE procurement_worker_heartbeat (
    worker_kind text PRIMARY KEY CHECK (worker_kind IN ('extraction', 'review', 'ap-posting')),
    last_seen_at timestamptz NOT NULL
);
