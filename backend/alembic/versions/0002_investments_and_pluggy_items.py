"""add investments, investment_yields, and pluggy_items tables

Revision ID: 0002_investments_and_pluggy_items
Revises: 0001_initial_schema
Create Date: 2026-12-30 10:25:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_investments_and_pluggy_items"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "pluggy_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("item_id", sa.String(length=120), nullable=False),
        sa.Column("connector_name", sa.String(length=160), nullable=False, server_default="Instituição Open Finance"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_pluggy_items_id", "pluggy_items", ["id"])
    op.create_index("ix_pluggy_items_user_id", "pluggy_items", ["user_id"])
    op.create_index("ix_pluggy_items_item_id", "pluggy_items", ["item_id"], unique=True)

    op.create_table(
        "investments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("external_id", sa.String(length=180), nullable=True),
        sa.Column("pluggy_item_id", sa.String(length=120), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=True),
        sa.Column("institution_raw", sa.String(length=160), nullable=False, server_default="Carteira Pessoal"),
        sa.Column("clean_institution_alias", sa.String(length=64), nullable=False, server_default="Corretora_A"),
        sa.Column("asset_class", sa.String(length=32), nullable=False, server_default="fixed_income"),
        sa.Column("subtype", sa.String(length=48), nullable=True),
        sa.Column("amount_invested", sa.Numeric(precision=14, scale=2), nullable=False, server_default="0.00"),
        sa.Column("current_balance", sa.Numeric(precision=14, scale=2), nullable=False, server_default="0.00"),
        sa.Column("profit_amount", sa.Numeric(precision=14, scale=2), nullable=False, server_default="0.00"),
        sa.Column("annual_rate", sa.Numeric(precision=8, scale=4), nullable=True),
        sa.Column("rate_type", sa.String(length=32), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("is_liquid", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_investments_id", "investments", ["id"])
    op.create_index("ix_investments_user_id", "investments", ["user_id"])
    op.create_index("ix_investments_external_id", "investments", ["external_id"], unique=True)
    op.create_index("ix_investments_pluggy_item_id", "investments", ["pluggy_item_id"])
    op.create_index("ix_investments_asset_class", "investments", ["asset_class"])

    op.create_table(
        "investment_yields",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("investment_id", sa.Integer(), sa.ForeignKey("investments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("yield_type", sa.String(length=32), nullable=False, server_default="dividend"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_investment_yields_id", "investment_yields", ["id"])
    op.create_index("ix_investment_yields_investment_id", "investment_yields", ["investment_id"])
    op.create_index("ix_investment_yields_user_id", "investment_yields", ["user_id"])
    op.create_index("ix_investment_yields_date", "investment_yields", ["date"])


def downgrade() -> None:
    op.drop_table("investment_yields")
    op.drop_table("investments")
    op.drop_table("pluggy_items")
