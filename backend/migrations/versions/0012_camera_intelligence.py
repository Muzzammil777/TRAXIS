"""Store versioned camera geometry and periodic availability samples."""

from alembic import op

revision = "0012_camera_intelligence"
down_revision = "0011_appearance_search"


def upgrade():
    op.execute("""
        CREATE TABLE traxis.camera_calibrations (
            camera_id bigint NOT NULL REFERENCES traxis.cameras(id),
            revision integer NOT NULL,
            configured_at timestamptz NOT NULL DEFAULT now(),
            actor text NOT NULL,
            configuration jsonb NOT NULL,
            PRIMARY KEY (camera_id,revision)
        )
    """)
    op.execute("CREATE INDEX camera_calibration_at_idx ON traxis.camera_calibrations (camera_id,configured_at DESC)")
    op.execute("""
        CREATE TABLE traxis.camera_availability (
            camera_id bigint NOT NULL REFERENCES traxis.cameras(id),
            sampled_at timestamptz NOT NULL,
            status text NOT NULL,
            diagnostics jsonb NOT NULL,
            PRIMARY KEY (camera_id,sampled_at)
        )
    """)
    for table in ("camera_calibrations", "camera_availability"):
        op.execute(f"REVOKE ALL ON traxis.{table} FROM PUBLIC, anon, authenticated")
        op.execute(f"ALTER TABLE traxis.{table} ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_table("camera_availability", schema="traxis")
    op.drop_table("camera_calibrations", schema="traxis")
