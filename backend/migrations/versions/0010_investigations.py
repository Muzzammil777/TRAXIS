"""Record case-scoped historical search windows and their review candidates."""

from alembic import op

revision = "0010_investigations"
down_revision = "0009_staff_and_holds"


def upgrade():
    op.execute("""
        CREATE TABLE traxis.investigations (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            case_id bigint NOT NULL REFERENCES traxis.missing_cases(id),
            started_at timestamptz NOT NULL,
            ended_at timestamptz NOT NULL,
            plate_pattern text NOT NULL,
            camera_id bigint REFERENCES traxis.cameras(id),
            location_name text,
            actor text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            CHECK (started_at < ended_at)
        )
    """)
    op.execute("CREATE INDEX investigations_case_idx ON traxis.investigations (case_id, id DESC)")
    op.execute("""
        CREATE TABLE traxis.investigation_matches (
            investigation_id bigint NOT NULL REFERENCES traxis.investigations(id),
            incident_id bigint NOT NULL REFERENCES traxis.incidents(id),
            PRIMARY KEY (investigation_id, incident_id)
        )
    """)
    for table in ("investigations", "investigation_matches"):
        op.execute(f"REVOKE ALL ON traxis.{table} FROM PUBLIC, anon, authenticated")
        op.execute(f"ALTER TABLE traxis.{table} ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_table("investigation_matches", schema="traxis")
    op.drop_table("investigations", schema="traxis")
