"""Allow camera removal while preserving its sightings."""

from alembic import op
import sqlalchemy as sa


revision = "0003_camera_deletion"
down_revision = "0002_operations"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("cameras", sa.Column("deleted_at", sa.DateTime(timezone=True)), schema="traxis")


def downgrade():
    op.drop_column("cameras", "deleted_at", schema="traxis")
