"""Add drivers, trips, and vehicle-driver assignments.

Revision ID: 0003_fleet_drivers_trips
Revises: 0002_user_accounts
"""
from alembic import op
import sqlalchemy as sa


revision = "0003_fleet_drivers_trips"
down_revision = "0002_user_accounts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "drivers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=True),
        sa.Column("phone", sa.String(length=40), nullable=True),
        sa.Column("license_number", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("id", "company_id", name="uq_driver_id_company"),
        sa.UniqueConstraint("company_id", "email", name="uq_driver_company_email"),
    )
    op.create_index("ix_drivers_company_id", "drivers", ["company_id"])
    with op.batch_alter_table("vehicles") as batch_op:
        batch_op.add_column(sa.Column("assigned_driver_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_vehicles_assigned_driver_id_drivers",
            "drivers",
            ["assigned_driver_id"],
            ["id"],
            ondelete="SET NULL",
        )
    with op.batch_alter_table("fuel_purchases") as batch_op:
        batch_op.add_column(sa.Column("driver_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_fuel_purchases_driver_id_drivers",
            "drivers",
            ["driver_id"],
            ["id"],
            ondelete="SET NULL",
        )
    op.create_index("ix_fuel_purchases_driver_id", "fuel_purchases", ["driver_id"])
    op.create_table(
        "trips",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("vehicle_id", sa.Integer(), nullable=False),
        sa.Column("driver_id", sa.Integer(), nullable=True),
        sa.Column("driver_name", sa.String(length=120), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("origin", sa.String(length=160), nullable=False),
        sa.Column("destination", sa.String(length=160), nullable=False),
        sa.Column("distance_km", sa.Numeric(14, 2), nullable=False),
        sa.Column("purpose", sa.String(length=240), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("distance_km > 0", name="ck_trip_positive_distance"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["vehicle_id", "company_id"],
            ["vehicles.id", "vehicles.company_id"],
            name="fk_trip_vehicle_company",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["driver_id"], ["drivers.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_trips_company_id", "trips", ["company_id"])
    op.create_index("ix_trips_vehicle_id", "trips", ["vehicle_id"])
    op.create_index("ix_trips_driver_id", "trips", ["driver_id"])
    op.create_index("ix_trips_started_at", "trips", ["started_at"])


def downgrade() -> None:
    op.drop_index("ix_trips_started_at", table_name="trips")
    op.drop_index("ix_trips_driver_id", table_name="trips")
    op.drop_index("ix_trips_vehicle_id", table_name="trips")
    op.drop_index("ix_trips_company_id", table_name="trips")
    op.drop_table("trips")
    op.drop_index("ix_fuel_purchases_driver_id", table_name="fuel_purchases")
    with op.batch_alter_table("fuel_purchases") as batch_op:
        batch_op.drop_constraint("fk_fuel_purchases_driver_id_drivers", type_="foreignkey")
        batch_op.drop_column("driver_id")
    with op.batch_alter_table("vehicles") as batch_op:
        batch_op.drop_constraint("fk_vehicles_assigned_driver_id_drivers", type_="foreignkey")
        batch_op.drop_column("assigned_driver_id")
    op.drop_index("ix_drivers_company_id", table_name="drivers")
    op.drop_table("drivers")
