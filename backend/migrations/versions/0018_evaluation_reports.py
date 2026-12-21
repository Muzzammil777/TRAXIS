"""Store aggregate benchmark reports without sample data."""
from alembic import op

revision = "0018_evaluation_reports"
down_revision = "0017_parking_baselines"


def upgrade():
    op.execute("""
        CREATE TABLE traxis.evaluation_reports (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            digest text UNIQUE NOT NULL,
            report jsonb NOT NULL,
            registered_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("REVOKE ALL ON traxis.evaluation_reports FROM PUBLIC, anon, authenticated")
    op.execute("ALTER TABLE traxis.evaluation_reports ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_table("evaluation_reports", schema="traxis")
