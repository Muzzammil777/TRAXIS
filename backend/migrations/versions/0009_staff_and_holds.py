"""Provision staff identities and protect evidence under explicit holds."""
from alembic import op

revision = "0009_staff_and_holds"
down_revision = "0008_plate_corrections"

TABLES = ("staff_members", "staff_sessions", "access_events", "evidence_holds")


def upgrade():
    op.execute("""
        CREATE TABLE traxis.staff_members (
            user_id uuid PRIMARY KEY, display_name text UNIQUE NOT NULL,
            roles text[] NOT NULL, enabled boolean NOT NULL DEFAULT true,
            CHECK (roles <@ ARRAY['view','review','case','admin']::text[] AND 'view'=ANY(roles))
        )
    """)
    op.execute("""
        CREATE TABLE traxis.staff_sessions (
            digest text PRIMARY KEY, user_id uuid NOT NULL REFERENCES traxis.staff_members,
            expires_at timestamptz NOT NULL
        )
    """)
    op.execute("CREATE INDEX staff_sessions_expiry ON traxis.staff_sessions (expires_at)")
    op.execute("""
        CREATE TABLE traxis.access_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, actor text NOT NULL,
            action text NOT NULL, resource_id bigint, http_status int,
            occurred_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE traxis.evidence_holds (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            sighting_id bigint NOT NULL REFERENCES traxis.sightings,
            placed_at timestamptz NOT NULL DEFAULT now(), placed_by text NOT NULL,
            released_at timestamptz, released_by text
        )
    """)
    op.execute("CREATE UNIQUE INDEX current_hold ON traxis.evidence_holds (sighting_id) WHERE released_at IS NULL")
    for table in TABLES:
        op.execute(f"REVOKE ALL ON traxis.{table} FROM PUBLIC, anon, authenticated")
        op.execute(f"ALTER TABLE traxis.{table} ENABLE ROW LEVEL SECURITY")


def downgrade():
    for table in reversed(TABLES):
        op.drop_table(table, schema="traxis")
