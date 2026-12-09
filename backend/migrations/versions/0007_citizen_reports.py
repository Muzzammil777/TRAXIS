"""Store citizen submissions outside the watchlist until case staff review them."""

from alembic import op
import sqlalchemy as sa


revision = "0007_citizen_reports"
down_revision = "0006_traffic_camera_links"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("missing_cases", sa.Column("last_known_at", sa.DateTime(timezone=True)), schema="traxis")
    op.create_table(
        "citizen_reports",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("receipt", sa.Uuid(), nullable=False, unique=True),
        sa.Column("plate", sa.Text(), nullable=False),
        sa.Column("vehicle_description", sa.Text(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_known_location", sa.Text(), nullable=False),
        sa.Column("owner_contact", sa.Text(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("reviewed_by", sa.Text()),
        sa.Column("dismissal_reason", sa.Text()),
        sa.Column("case_id", sa.BigInteger(), sa.ForeignKey("traxis.missing_cases.id"), unique=True),
        schema="traxis",
    )
    op.create_index("citizen_reports_pending_idx", "citizen_reports", ["id"],
                    schema="traxis", postgresql_where=sa.text("reviewed_at is null"))
    op.execute("revoke all on traxis.citizen_reports from public, anon, authenticated")
    op.execute("alter table traxis.citizen_reports enable row level security")


def downgrade():
    op.drop_table("citizen_reports", schema="traxis")
    op.drop_column("missing_cases", "last_known_at", schema="traxis")
