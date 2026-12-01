from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import Company, FuelPurchase
from backend.app.schemas import FuelPurchaseRead


FOUR_PLACES = Decimal("0.0001")


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def quantize(value: Decimal) -> Decimal:
    return value.quantize(FOUR_PLACES, rounding=ROUND_HALF_UP)


def purchase_read(
    session: Session,
    purchase: FuelPurchase,
    company: Company,
) -> FuelPurchaseRead:
    result = FuelPurchaseRead.model_validate(purchase).model_copy(
        update={"currency_code": company.currency_code}
    )

    if not purchase.is_full_tank:
        return result

    previous_full_tank = session.scalar(
        select(FuelPurchase)
        .where(
            FuelPurchase.company_id == company.id,
            FuelPurchase.vehicle_id == purchase.vehicle_id,
            FuelPurchase.is_full_tank.is_(True),
            FuelPurchase.purchased_at < purchase.purchased_at,
        )
        .order_by(FuelPurchase.purchased_at.desc(), FuelPurchase.id.desc())
        .limit(1)
    )
    if previous_full_tank is None:
        return result

    distance = purchase.odometer_km - previous_full_tank.odometer_km
    if distance <= 0:
        return result

    interval_purchases = session.scalars(
        select(FuelPurchase).where(
            FuelPurchase.company_id == company.id,
            FuelPurchase.vehicle_id == purchase.vehicle_id,
            FuelPurchase.purchased_at > previous_full_tank.purchased_at,
            FuelPurchase.purchased_at <= purchase.purchased_at,
        )
    ).all()
    interval_litres = sum((item.litres for item in interval_purchases), Decimal("0"))
    interval_cost = sum((item.total_amount for item in interval_purchases), Decimal("0"))
    if interval_litres <= 0:
        return result

    km_per_litre = distance / interval_litres
    litres_per_100km = interval_litres * Decimal("100") / distance
    cost_per_km = interval_cost / distance
    return result.model_copy(update={
        "distance_since_previous_full_tank_km": quantize(distance),
        "fuel_since_previous_full_tank_litres": quantize(interval_litres),
        "km_per_litre": quantize(km_per_litre),
        "litres_per_100km": quantize(litres_per_100km),
        "cost_per_km": quantize(cost_per_km),
    })


def company_local_month(value: datetime, timezone_name: str) -> str:
    return as_utc(value).astimezone(ZoneInfo(timezone_name)).strftime("%Y-%m")
