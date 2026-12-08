"""Add independent email verification, notification attempts and case closure."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "0005_owner_email_closure"
down_revision = "0004_watchlist_review"
branch_labels = None
depends_on = None


def upgrade():
    for name in ("owner_email", "email_verified_by", "recovery_reason", "closed_by"):
        op.add_column("missing_cases", sa.Column(name, sa.Text()), schema="traxis")
    for name in ("email_verified_at", "recovery_verified_at", "closed_at"):
        op.add_column("missing_cases", sa.Column(name, sa.DateTime(timezone=True)), schema="traxis")
    op.create_check_constraint("case_email_verification", "missing_cases",
        "(email_verified_at is null and email_verified_by is null) or "
        "(owner_email is not null and email_verified_at is not null and email_verified_by is not null)", schema="traxis")
    op.create_check_constraint("case_verified_closure", "missing_cases",
        "(closed_at is null and closed_by is null and recovery_verified_at is null and recovery_reason is null) or "
        "(closed_at is not null and closed_by is not null and recovery_verified_at is not null and recovery_reason is not null)",
        schema="traxis")
    op.create_table(
        "notifications",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("case_id", sa.BigInteger(), sa.ForeignKey("traxis.missing_cases.id"), nullable=False),
        sa.Column("sighting_id", sa.BigInteger(), sa.ForeignKey("traxis.sightings.id"), nullable=False),
        sa.Column("channel", sa.Text(), server_default="email", nullable=False),
        sa.Column("requested_by", sa.Text(), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("case_id", "sighting_id", "channel", name="notification_case_sighting_channel"),
        sa.CheckConstraint("channel = 'email'", name="notification_email_channel"),
        schema="traxis",
    )
    op.create_index("notifications_sighting_idx", "notifications", ["sighting_id"], schema="traxis")
    op.create_table(
        "email_attempts",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("notification_id", sa.BigInteger(), sa.ForeignKey("traxis.notifications.id"), nullable=False),
        sa.Column("recipient", sa.Text(), nullable=False),
        sa.Column("requested_by", sa.Text(), nullable=False),
        sa.Column("provider_key", sa.Text(), nullable=False, unique=True),
        sa.Column("provider_id", sa.Text()),
        sa.Column("payload", JSONB()),
        sa.Column("status", sa.Text(), server_default="pending", nullable=False),
        sa.Column("detail", sa.Text()),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("next_check_at", sa.DateTime(timezone=True)),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status in ('pending', 'uncertain', 'submitted', 'delivered', 'failed', 'suppressed')",
                           name="email_attempt_status"),
        sa.CheckConstraint("status <> 'delivered' or (provider_id is not null and delivered_at is not null)",
                           name="delivery_evidence_required"),
        schema="traxis",
    )
    op.create_index("email_attempts_notification_idx", "email_attempts", ["notification_id", "id"], schema="traxis")
    op.create_index("email_attempts_due_idx", "email_attempts", ["next_check_at", "id"], schema="traxis",
                    postgresql_where=sa.text("next_check_at is not null"))
    for table in ("notifications", "email_attempts"):
        op.execute(f"revoke all on traxis.{table} from public, anon, authenticated")
        op.execute(f"alter table traxis.{table} enable row level security")


def downgrade():
    op.drop_table("email_attempts", schema="traxis")
    op.drop_table("notifications", schema="traxis")
    for constraint in ("case_email_verification", "case_verified_closure"):
        op.drop_constraint(constraint, "missing_cases", schema="traxis", type_="check")
    for name in ("owner_email", "email_verified_at", "email_verified_by", "recovery_verified_at", "recovery_reason",
                 "closed_at", "closed_by"):
        op.drop_column("missing_cases", name, schema="traxis")
