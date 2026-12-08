"""Index observation times and add configured camera links."""

from alembic import op
import sqlalchemy as sa


revision = "0006_traffic_camera_links"
down_revision = "0005_owner_email_closure"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("sightings_observed_at_idx", "sightings", ["observed_at"],
                    schema="traxis", postgresql_where=sa.text("observed_at is not null"))
    op.create_table(
        "camera_links",
        sa.Column("from_camera_id", sa.BigInteger(), sa.ForeignKey("traxis.cameras.id"), primary_key=True),
        sa.Column("to_camera_id", sa.BigInteger(), sa.ForeignKey("traxis.cameras.id"), primary_key=True),
        sa.CheckConstraint("from_camera_id <> to_camera_id", name="camera_link_distinct_endpoints"),
        schema="traxis",
    )
    op.create_index("camera_links_destination_idx", "camera_links", ["to_camera_id"], schema="traxis")
    op.execute("revoke all on traxis.camera_links from public, anon, authenticated")
    op.execute("alter table traxis.camera_links enable row level security")


def downgrade():
    op.drop_table("camera_links", schema="traxis")
    op.drop_index("sightings_observed_at_idx", table_name="sightings", schema="traxis")
