-- Local test proposal only. Deliberately outside the Alembic release chain.
ALTER TABLE traxis.cameras DROP CONSTRAINT cameras_source_type;
ALTER TABLE traxis.cameras ADD CONSTRAINT cameras_source_type CHECK (
    source_type IN ('replay', 'mjpeg') OR
    (source_type = 'phone' AND source_ref = 'on-device' AND recording_started_at IS NULL
     AND mode IN ('stopped', 'running'))
);

CREATE TABLE traxis.edge_credentials (
    camera_id bigint PRIMARY KEY REFERENCES traxis.cameras(id) ON DELETE CASCADE,
    digest text NOT NULL UNIQUE CHECK (digest ~ '^[0-9a-f]{64}$')
);
REVOKE ALL ON traxis.edge_credentials FROM PUBLIC, anon, authenticated;
ALTER TABLE traxis.edge_credentials ENABLE ROW LEVEL SECURITY;
