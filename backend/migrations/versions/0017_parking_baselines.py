"""Record monitored parking gates and the measured starting occupancy."""

from alembic import op

revision = "0017_parking_baselines"
down_revision = "0016_citizen_attachments"


def upgrade():
    op.execute("""
        CREATE TABLE traxis.parking_baselines (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            name text UNIQUE NOT NULL,
            capacity integer NOT NULL CHECK (capacity>0),
            occupied integer NOT NULL CHECK (occupied BETWEEN 0 AND capacity),
            observed_at timestamptz NOT NULL DEFAULT now(),
            recorded_by text NOT NULL,
            gates jsonb NOT NULL
        )
    """)
    op.execute("REVOKE ALL ON traxis.parking_baselines FROM PUBLIC, anon, authenticated")
    op.execute("ALTER TABLE traxis.parking_baselines ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_table("parking_baselines", schema="traxis")
