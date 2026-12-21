"""Persist bounded photo searches and versioned camera appearance features."""

from alembic import op

revision = "0011_appearance_search"
down_revision = "0010_investigations"
TABLES = ("appearance_searches", "appearance_gallery", "appearance_embeddings")


def upgrade():
    op.execute("""
        CREATE TABLE traxis.appearance_searches (
            id uuid PRIMARY KEY,
            actor text NOT NULL,
            model_version text NOT NULL,
            reference_jpeg bytea,
            reference_embedding real[],
            started_at timestamptz NOT NULL,
            ended_at timestamptz NOT NULL,
            camera_id bigint REFERENCES traxis.cameras(id),
            state text NOT NULL CHECK (state IN ('pending','ready','failed','cancelled')),
            attempts integer NOT NULL DEFAULT 0,
            lease_id uuid,
            lease_until timestamptz,
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE traxis.appearance_embeddings (
            sighting_id bigint NOT NULL REFERENCES traxis.sightings(id) ON DELETE CASCADE,
            model_version text NOT NULL,
            embedding real[],
            state text NOT NULL CHECK (state IN ('pending','ready','skipped')),
            attempts integer NOT NULL DEFAULT 0,
            lease_id uuid,
            lease_until timestamptz,
            PRIMARY KEY (sighting_id,model_version)
        )
    """)
    op.execute("""
        CREATE TABLE traxis.appearance_gallery (
            search_id uuid NOT NULL REFERENCES traxis.appearance_searches(id) ON DELETE CASCADE,
            sighting_id bigint NOT NULL REFERENCES traxis.sightings(id) ON DELETE CASCADE,
            PRIMARY KEY (search_id,sighting_id)
        )
    """)
    op.execute("""
        DO $$
        DECLARE vector_type text;
        BEGIN
            SELECT format('%I.vector(576)', namespace.nspname) INTO vector_type
            FROM pg_extension ext JOIN pg_namespace namespace ON namespace.oid=ext.extnamespace
            WHERE ext.extname='vector';
            IF vector_type IS NOT NULL THEN
                EXECUTE format('ALTER TABLE traxis.appearance_embeddings ADD COLUMN vector_embedding %s '
                               'GENERATED ALWAYS AS (embedding::%s) STORED', vector_type, vector_type);
            END IF;
        END
        $$
    """)
    op.execute("CREATE INDEX appearance_search_state_idx ON traxis.appearance_searches (state,created_at)")
    op.execute("CREATE INDEX appearance_pending_idx ON traxis.appearance_embeddings (state,lease_until)")
    for table in TABLES:
        op.execute(f"REVOKE ALL ON traxis.{table} FROM PUBLIC, anon, authenticated")
        op.execute(f"ALTER TABLE traxis.{table} ENABLE ROW LEVEL SECURITY")


def downgrade():
    for table in ("appearance_gallery", "appearance_embeddings", "appearance_searches"):
        op.drop_table(table, schema="traxis")
