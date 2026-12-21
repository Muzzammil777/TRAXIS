"""Preserve a detector vehicle category from newly ingested passages."""

from alembic import op
import sqlalchemy as sa

revision = "0015_traffic_categories"
down_revision = "0014_citizen_portal"


def upgrade():
    op.add_column("sightings", sa.Column("vehicle_category", sa.Text()), schema="traxis")
    op.create_check_constraint("valid_vehicle_category", "sightings",
                               "vehicle_category IN ('car','motorcycle','bus','truck')", schema="traxis")


def downgrade():
    op.drop_constraint("valid_vehicle_category", "sightings", schema="traxis")
    op.drop_column("sightings", "vehicle_category", schema="traxis")
