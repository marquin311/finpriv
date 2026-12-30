"""add push_subscriptions, notification_preferences, and alert_logs tables

Revision ID: 0005_push_and_notifications
Revises: 0004_snapshots_and_goal_links
Create Date: 2026-12-30 15:30:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_push_and_notifications"
down_revision: Union[str, None] = "0004_snapshots_and_goal_links"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    existing_tables = set(sa.inspect(bind).get_table_names())

    if "push_subscriptions" not in existing_tables:
        op.create_table(
            "push_subscriptions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("endpoint", sa.String(length=1000), nullable=False, unique=True),
            sa.Column("p256dh", sa.String(length=512), nullable=False),
            sa.Column("auth", sa.String(length=256), nullable=False),
            sa.Column("device_label", sa.String(length=160), nullable=False, server_default="Dispositivo"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_push_subscriptions_id", "push_subscriptions", ["id"])
        op.create_index("ix_push_subscriptions_user_id", "push_subscriptions", ["user_id"])

    if "notification_preferences" not in existing_tables:
        op.create_table(
            "notification_preferences",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("show_amounts", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("bill_due_days_before", sa.Integer(), nullable=False, server_default="3"),
            sa.Column("budget_warn_80", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("budget_over_100", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("pending_review_alert", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("daily_summary_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("daily_summary_hour", sa.Integer(), nullable=False, server_default="9"),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_notification_preferences_id", "notification_preferences", ["id"])
        op.create_index("ix_notification_preferences_user_id", "notification_preferences", ["user_id"], unique=True)

    if "alert_logs" not in existing_tables:
        op.create_table(
            "alert_logs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("alert_key", sa.String(length=180), nullable=False),
            sa.Column("category", sa.String(length=48), nullable=False),
            sa.Column("severity", sa.String(length=24), nullable=False, server_default="info"),
            sa.Column("title", sa.String(length=160), nullable=False),
            sa.Column("body", sa.String(length=500), nullable=False),
            sa.Column("target_page", sa.String(length=48), nullable=False, server_default="home"),
            sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("push_sent", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("user_id", "alert_key", name="uq_alert_user_key"),
        )
        op.create_index("ix_alert_logs_id", "alert_logs", ["id"])
        op.create_index("ix_alert_logs_user_id", "alert_logs", ["user_id"])
        op.create_index("ix_alert_logs_alert_key", "alert_logs", ["alert_key"])
        op.create_index("ix_alert_logs_category", "alert_logs", ["category"])
        op.create_index("ix_alert_logs_created_at", "alert_logs", ["created_at"])


def downgrade() -> None:
    bind = op.get_bind()
    existing_tables = set(sa.inspect(bind).get_table_names())
    for tbl in ("alert_logs", "notification_preferences", "push_subscriptions"):
        if tbl in existing_tables:
            op.drop_table(tbl)
