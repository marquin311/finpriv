"""add investment_snapshots and goal_investment_links tables

Revision ID: 0004_snapshots_and_goal_links
Revises: 0003_investor_profile
Create Date: 2026-12-30 14:30:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_snapshots_and_goal_links"
down_revision: Union[str, None] = "0003_investor_profile"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    existing_tables = set(sa.inspect(bind).get_table_names())

    if "investment_snapshots" not in existing_tables:
        op.create_table(
            "investment_snapshots",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("date", sa.Date(), nullable=False),
            sa.Column("total_balance", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
            sa.Column("total_invested", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
            sa.Column("total_profit", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
            sa.Column("liquid_balance", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("user_id", "date", name="uq_inv_snapshot_user_date"),
        )
        op.create_index("ix_investment_snapshots_id", "investment_snapshots", ["id"])
        op.create_index("ix_investment_snapshots_user_id", "investment_snapshots", ["user_id"])
        op.create_index("ix_investment_snapshots_date", "investment_snapshots", ["date"])

    if "goal_investment_links" not in existing_tables:
        op.create_table(
            "goal_investment_links",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("goal_id", sa.Integer(), sa.ForeignKey("goals.id", ondelete="CASCADE"), nullable=False),
            sa.Column("investment_id", sa.Integer(), sa.ForeignKey("investments.id", ondelete="CASCADE"), nullable=False),
            sa.Column("allocated_amount", sa.Numeric(14, 2), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("goal_id", "investment_id", name="uq_goal_investment_link"),
        )
        op.create_index("ix_goal_investment_links_id", "goal_investment_links", ["id"])
        op.create_index("ix_goal_investment_links_user_id", "goal_investment_links", ["user_id"])
        op.create_index("ix_goal_investment_links_goal_id", "goal_investment_links", ["goal_id"])
        op.create_index("ix_goal_investment_links_investment_id", "goal_investment_links", ["investment_id"])


def downgrade() -> None:
    bind = op.get_bind()
    existing_tables = set(sa.inspect(bind).get_table_names())
    if "goal_investment_links" in existing_tables:
        op.drop_table("goal_investment_links")
    if "investment_snapshots" in existing_tables:
        op.drop_table("investment_snapshots")
