"""Add watchlist review and snapshot observation times and camera coordinates."""

from alembic import op
import sqlalchemy as sa


revision = "0004_watchlist_review"
down_revision = "0003_camera_deletion"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("locations", "sightings"):
        op.add_column(table, sa.Column("latitude", sa.Float()), schema="traxis")
        op.add_column(table, sa.Column("longitude", sa.Float()), schema="traxis")
        op.create_check_constraint(
            f"{table}_coordinates", table,
            "(latitude is null and longitude is null) or (latitude is not null and longitude is not null "
            "and latitude between -90 and 90 and longitude between -180 and 180)", schema="traxis",
        )
    op.add_column("cameras", sa.Column("recording_started_at", sa.DateTime(timezone=True)), schema="traxis")
    op.add_column("sightings", sa.Column("observed_at", sa.DateTime(timezone=True)), schema="traxis")
    op.add_column("sightings", sa.Column("plate_key", sa.Text()), schema="traxis")
    op.execute("""
        update traxis.sightings
        set observed_at = captured_at,
            plate_key = case when read_status <> 'unreadable' and key ~ '^[A-Z0-9]+$' then key end
        from (
            select id, translate(coalesce(raw_ocr, normalized_plate),
                                 'abcdefghijklmnopqrstuvwxyz -', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ') as key
            from traxis.sightings
        ) as original
        where traxis.sightings.id = original.id
          and (captured_at is not null or read_status <> 'unreadable')
    """)
    op.create_index("sightings_plate_key_idx", "sightings", ["plate_key", "id"], schema="traxis")

    op.create_table(
        "watchlist_entries",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("case_id", sa.BigInteger(), sa.ForeignKey("traxis.missing_cases.id"), unique=True),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("plate", sa.Text(), nullable=False),
        sa.Column("plate_key", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("active_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("active_until", sa.DateTime(timezone=True)),
        sa.Column("retired_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("(category = 'missing' and case_id is not null) or "
                           "(category = 'flagged' and case_id is null)", name="watchlist_category"),
        sa.CheckConstraint("active_until is null or active_until > active_from", name="watchlist_period"),
        schema="traxis",
    )
    op.create_index("watchlist_plate_key_idx", "watchlist_entries", ["plate_key"], schema="traxis")
    op.execute("""
        insert into traxis.watchlist_entries (case_id, category, plate, plate_key, reason, active_from)
        select id, 'missing', plate, key, 'Vehicle reported missing', reported_at
        from (
            select id, plate, reported_at,
                   translate(plate, 'abcdefghijklmnopqrstuvwxyz -', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ') as key
            from traxis.missing_cases
        ) as original
        where key ~ '^[A-Z0-9]+$'
    """)
    op.create_table(
        "incidents",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("sighting_id", sa.BigInteger(), sa.ForeignKey("traxis.sightings.id"), nullable=False),
        sa.Column("watchlist_id", sa.BigInteger(), sa.ForeignKey("traxis.watchlist_entries.id"), nullable=False),
        sa.Column("watchlist_reason", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("reviewer", sa.Text()),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("decision_reason", sa.Text()),
        sa.UniqueConstraint("sighting_id", "watchlist_id", name="incident_sighting_watchlist"),
        sa.CheckConstraint(
            "(status = 'pending' and reviewer is null and reviewed_at is null and decision_reason is null) or "
            "(status in ('confirmed', 'dismissed') and reviewer is not null and reviewed_at is not null "
            "and decision_reason is not null)", name="incident_review_fields",
        ),
        schema="traxis",
    )
    op.create_index("incidents_watchlist_idx", "incidents", ["watchlist_id"], schema="traxis")
    op.create_index("incidents_status_idx", "incidents", ["status", "id"], schema="traxis")
    for table in ("incidents", "watchlist_entries"):
        op.execute(f"revoke all on traxis.{table} from public, anon, authenticated")
        op.execute(f"alter table traxis.{table} enable row level security")


def downgrade():
    op.drop_table("incidents", schema="traxis")
    op.drop_table("watchlist_entries", schema="traxis")
    op.drop_index("sightings_plate_key_idx", table_name="sightings", schema="traxis")
    for table in ("locations", "sightings"):
        op.drop_constraint(f"{table}_coordinates", table, schema="traxis", type_="check")
        op.drop_column(table, "latitude", schema="traxis")
        op.drop_column(table, "longitude", schema="traxis")
    for column in ("observed_at", "plate_key"):
        op.drop_column("sightings", column, schema="traxis")
    op.drop_column("cameras", "recording_started_at", schema="traxis")
