"""Store replay sightings and evidence object paths."""

from alembic import op
import sqlalchemy as sa

revision = "0001_sightings"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("create schema traxis")
    op.create_table(
        "sightings",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("passage_key", sa.Text(), nullable=False, unique=True),
        sa.Column("payload_hash", sa.Text(), nullable=False),
        sa.Column("camera", sa.Text(), nullable=False),
        sa.Column("clip_sha256", sa.Text(), nullable=False),
        sa.Column("passage_start_ms", sa.BigInteger(), nullable=False),
        sa.Column("timestamp_ms", sa.BigInteger(), nullable=False),
        sa.Column("frame_count", sa.Integer(), nullable=False),
        sa.Column("raw_ocr", sa.Text()),
        sa.Column("normalized_plate", sa.Text()),
        sa.Column("read_status", sa.Text(), nullable=False),
        sa.Column("vehicle_confidence", sa.Float()),
        sa.Column("plate_confidence", sa.Float()),
        sa.Column("ocr_confidence", sa.Float()),
        sa.Column("vehicle_path", sa.Text(), nullable=False),
        sa.Column("plate_path", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("passage_start_ms >= 0 and timestamp_ms >= passage_start_ms and frame_count > 0",
                           name="sightings_passage_bounds"),
        sa.CheckConstraint(
            "(read_status = 'unreadable' and normalized_plate is null) or "
            "(read_status in ('readable', 'uncertain') and normalized_plate is not null)",
            name="sightings_read_status",
        ),
        *[
            sa.CheckConstraint(f"{name}_confidence between 0 and 1", name=f"sightings_{name}_confidence")
            for name in ("vehicle", "plate", "ocr")
        ],
        schema="traxis",
    )
    op.execute("revoke all on schema traxis from public")
    op.execute("revoke all on traxis.sightings from public")
    op.execute("alter table traxis.sightings enable row level security")


def downgrade():
    op.drop_table("sightings", schema="traxis")
    op.execute("drop schema traxis")
