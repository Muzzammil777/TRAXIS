"""Preserve staff handovers, notes and incident assignments."""

from alembic import op

revision = "0013_casework"
down_revision = "0012_camera_intelligence"
TABLES = ("incident_assignments", "case_notes", "shift_handovers")


def upgrade():
    op.execute("""
        CREATE TABLE traxis.incident_assignments (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            incident_id bigint NOT NULL REFERENCES traxis.incidents(id),
            assignee uuid REFERENCES traxis.staff_members(user_id),
            actor text NOT NULL,
            assigned_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX incident_assignment_history_idx ON traxis.incident_assignments (incident_id,id DESC)")
    op.execute("""
        CREATE TABLE traxis.case_notes (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            case_id bigint NOT NULL REFERENCES traxis.missing_cases(id),
            sighting_id bigint REFERENCES traxis.sightings(id),
            note text NOT NULL,
            actor text NOT NULL,
            written_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX case_notes_history_idx ON traxis.case_notes (case_id,id DESC)")
    op.execute("""
        CREATE TABLE traxis.shift_handovers (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            note text NOT NULL,
            actor text NOT NULL,
            recorded_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    for table in TABLES:
        op.execute(f"REVOKE ALL ON traxis.{table} FROM PUBLIC, anon, authenticated")
        op.execute(f"ALTER TABLE traxis.{table} ENABLE ROW LEVEL SECURITY")


def downgrade():
    for table in reversed(TABLES):
        op.drop_table(table, schema="traxis")
