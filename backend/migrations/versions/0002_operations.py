"""Add camera configuration and restricted case intake."""

from alembic import op
import sqlalchemy as sa

revision = "0002_operations"
down_revision = "0001_sightings"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "locations",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False, unique=True),
        schema="traxis",
    )
    op.create_table(
        "cameras",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("location_id", sa.BigInteger(), sa.ForeignKey("traxis.locations.id"), nullable=False),
        sa.Column("source_type", sa.Text(), nullable=False),
        sa.Column("source_ref", sa.Text(), nullable=False),
        sa.Column("sample_hz", sa.Float(), nullable=False),
        sa.Column("mode", sa.Text(), server_default="stopped", nullable=False),
        sa.Column("revision", sa.Integer(), server_default="0", nullable=False),
        sa.CheckConstraint("source_type in ('replay', 'mjpeg')", name="cameras_source_type"),
        sa.CheckConstraint("sample_hz between 0.2 and 5", name="cameras_sample_hz"),
        sa.CheckConstraint("mode in ('stopped', 'test', 'running')", name="cameras_mode"),
        schema="traxis",
    )
    op.create_index("cameras_location_idx", "cameras", ["location_id"], schema="traxis")
    op.create_table(
        "missing_cases",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("plate", sa.Text(), nullable=False),
        sa.Column("vehicle_description", sa.Text(), nullable=False),
        sa.Column("reported_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_known_location", sa.Text(), nullable=False),
        sa.Column("owner_contact", sa.Text(), nullable=False),
        sa.Column("contact_verified_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        schema="traxis",
    )
    for table in ("locations", "cameras", "missing_cases"):
        op.execute(f"revoke all on traxis.{table} from public, anon, authenticated")
        op.execute(f"alter table traxis.{table} enable row level security")

    op.add_column("sightings", sa.Column("camera_id", sa.BigInteger()), schema="traxis")
    op.add_column("sightings", sa.Column("location_name", sa.Text()), schema="traxis")
    op.add_column("sightings", sa.Column("captured_at", sa.DateTime(timezone=True)), schema="traxis")
    op.create_foreign_key("sightings_camera_fk", "sightings", "cameras", ["camera_id"], ["id"],
                          source_schema="traxis", referent_schema="traxis")
    op.create_index("sightings_camera_id_idx", "sightings", ["camera_id", "id"], schema="traxis")


def downgrade():
    op.drop_index("sightings_camera_id_idx", table_name="sightings", schema="traxis")
    op.drop_constraint("sightings_camera_fk", "sightings", schema="traxis", type_="foreignkey")
    for column in ("captured_at", "location_name", "camera_id"):
        op.drop_column("sightings", column, schema="traxis")
    for table in ("missing_cases", "cameras", "locations"):
        op.drop_table(table, schema="traxis")
