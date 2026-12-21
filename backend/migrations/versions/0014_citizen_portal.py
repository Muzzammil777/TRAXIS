"""Store expiring citizen contact challenges and reporter updates."""

from alembic import op

revision = "0014_citizen_portal"
down_revision = "0013_casework"
TABLES = ("citizen_challenges", "citizen_sessions", "citizen_updates")


def upgrade():
    op.execute("""
        CREATE TABLE traxis.citizen_challenges (
            report_id bigint PRIMARY KEY REFERENCES traxis.citizen_reports(id) ON DELETE CASCADE,
            code_digest text NOT NULL,
            attempts integer NOT NULL DEFAULT 0,
            expires_at timestamptz NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE traxis.citizen_sessions (
            digest text PRIMARY KEY,
            report_id bigint NOT NULL REFERENCES traxis.citizen_reports(id) ON DELETE CASCADE,
            expires_at timestamptz NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE traxis.citizen_updates (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            report_id bigint NOT NULL REFERENCES traxis.citizen_reports(id) ON DELETE CASCADE,
            kind text NOT NULL CHECK (kind IN ('more_information','withdrawal_requested','recovery_requested')),
            note text NOT NULL,
            submitted_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX citizen_update_report_idx ON traxis.citizen_updates (report_id,id DESC)")
    op.execute("CREATE INDEX citizen_session_expiry_idx ON traxis.citizen_sessions (expires_at)")
    for table in TABLES:
        op.execute(f"REVOKE ALL ON traxis.{table} FROM PUBLIC, anon, authenticated")
        op.execute(f"ALTER TABLE traxis.{table} ENABLE ROW LEVEL SECURITY")


def downgrade():
    for table in reversed(TABLES):
        op.drop_table(table, schema="traxis")
