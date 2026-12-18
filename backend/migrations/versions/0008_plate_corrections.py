"""Preserve machine observations and append reviewer amendments."""
from alembic import op

revision = "0008_plate_corrections"
down_revision = "0007_citizen_reports"


def upgrade():
    op.execute("""
        CREATE TABLE traxis.plate_corrections (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            sighting_id bigint NOT NULL REFERENCES traxis.sightings(id),
            original text, corrected text NOT NULL, reason text NOT NULL,
            reviewer text NOT NULL, corrected_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX correction_sighting_idx ON traxis.plate_corrections(sighting_id,id)")
    op.execute("REVOKE ALL ON traxis.plate_corrections FROM PUBLIC, anon, authenticated")
    op.execute("ALTER TABLE traxis.plate_corrections ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_table("plate_corrections", schema="traxis")
