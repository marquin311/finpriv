"""add investor_profiles table

Revision ID: 0003_investor_profile
Revises: 0002_investments_and_pluggy_items
Create Date: 2026-12-30 11:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_investor_profile"
down_revision: Union[str, None] = "0002_investments_and_pluggy_items"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "investor_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("profile_type", sa.String(length=24), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("horizon_months", sa.Integer(), nullable=False, server_default="36"),
        sa.Column("answers_json", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_investor_profiles_id", "investor_profiles", ["id"])
    op.create_index("ix_investor_profiles_user_id", "investor_profiles", ["user_id"], unique=True)


def downgrade() -> None:
    op.drop_table("investor_profiles")
