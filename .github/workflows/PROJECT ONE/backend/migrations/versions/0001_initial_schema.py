"""Create organization, vehicle, and fuel purchase tables.

Revision ID: 0001_initial
Revises:
"""
from alembic import op
import sqlalchemy as sa


revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "companies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("country_code", sa.String(length=2), nullable=False),
        sa.Column("currency_code", sa.String(length=3), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "vehicles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("registration", sa.String(length=24), nullable=False),
        sa.Column("make", sa.String(length=80), nullable=False),
        sa.Column("model", sa.String(length=80), nullable=False),
        sa.Column("manufacturing_year", sa.Integer(), nullable=True),
        sa.Column("category", sa.String(length=40), nullable=True),
        sa.Column("fuel_type", sa.String(length=20), nullable=False),
        sa.Column("assigned_driver", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("company_id", "registration", name="uq_vehicle_company_registration"),
        sa.UniqueConstraint("id", "company_id", name="uq_vehicle_id_company"),
    )
    op.create_index("ix_vehicles_company_id", "vehicles", ["company_id"])
    op.create_table(
        "fuel_purchases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("vehicle_id", sa.Integer(), nullable=False),
        sa.Column("purchased_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("litres", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit_price", sa.Numeric(16, 4), nullable=False),
        sa.Column("total_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("odometer_km", sa.Numeric(14, 2), nullable=False),
        sa.Column("station", sa.String(length=120), nullable=True),
        sa.Column("driver_name", sa.String(length=120), nullable=True),
        sa.Column("is_full_tank", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("litres > 0", name="ck_purchase_positive_litres"),
        sa.CheckConstraint("unit_price >= 0", name="ck_purchase_nonnegative_price"),
        sa.CheckConstraint("odometer_km >= 0", name="ck_purchase_nonnegative_odometer"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["vehicle_id", "company_id"],
            ["vehicles.id", "vehicles.company_id"],
            name="fk_purchase_vehicle_company",
            ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_fuel_purchases_company_id", "fuel_purchases", ["company_id"])
    op.create_index("ix_fuel_purchases_vehicle_id", "fuel_purchases", ["vehicle_id"])
    op.create_index("ix_fuel_purchases_purchased_at", "fuel_purchases", ["purchased_at"])


def downgrade() -> None:
    op.drop_index("ix_fuel_purchases_purchased_at", table_name="fuel_purchases")
    op.drop_index("ix_fuel_purchases_vehicle_id", table_name="fuel_purchases")
    op.drop_index("ix_fuel_purchases_company_id", table_name="fuel_purchases")
    op.drop_table("fuel_purchases")
    op.drop_index("ix_vehicles_company_id", table_name="vehicles")
    op.drop_table("vehicles")
    op.drop_table("companies")
