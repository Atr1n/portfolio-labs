CREATE TABLE IF NOT EXISTS captures (
    id uuid PRIMARY KEY,
    filename text NOT NULL,
    mime_type text NOT NULL CHECK (mime_type IN ('image/png', 'image/jpeg', 'image/webp')),
    image_bytes bytea NOT NULL,
    digest text UNIQUE NOT NULL,
    demo_case text UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now(),
    draft jsonb NOT NULL DEFAULT '{}',
    suggestion jsonb,
    version integer NOT NULL DEFAULT 0 CHECK (version >= 0),
    manually_edited boolean NOT NULL DEFAULT false,
    reviewed_at timestamptz
);

CREATE TABLE IF NOT EXISTS extraction_jobs (
    capture_id uuid PRIMARY KEY REFERENCES captures(id) ON DELETE CASCADE,
    status text NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'ready', 'failed')),
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    queued_at timestamptz NOT NULL DEFAULT now(),
    lease_until timestamptz,
    lease_token uuid,
    captured_version integer,
    last_error text,
    CHECK ((status = 'running') = (lease_until IS NOT NULL)),
    CHECK ((status = 'running') = (lease_token IS NOT NULL))
);

CREATE INDEX IF NOT EXISTS extraction_jobs_claim_idx
    ON extraction_jobs (queued_at, capture_id) WHERE status IN ('queued', 'running');
