"""Link private, normalized reporter images to their report."""

from alembic import op

revision = "0016_citizen_attachments"
down_revision = "0015_traffic_categories"


def upgrade():
    op.execute("""
        CREATE TABLE traxis.citizen_attachments (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            report_id bigint NOT NULL REFERENCES traxis.citizen_reports(id) ON DELETE CASCADE,
            kind text NOT NULL CHECK (kind IN ('vehicle_photo','document_scan')),
            object_path text NOT NULL,
            content_digest text NOT NULL,
            uploaded_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (report_id,kind,content_digest)
        )
    """)
    op.execute("REVOKE ALL ON traxis.citizen_attachments FROM PUBLIC, anon, authenticated")
    op.execute("ALTER TABLE traxis.citizen_attachments ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_table("citizen_attachments", schema="traxis")
