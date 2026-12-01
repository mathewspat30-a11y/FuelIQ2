from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


FuelType = Literal["Petrol", "Diesel", "Hybrid", "Electric", "Other"]
VehicleStatus = Literal["Active", "In service", "Inactive"]
DriverStatus = Literal["Active", "Inactive"]


class CompanyRead(BaseModel):
    id: int
    name: str
    country_code: str
    currency_code: str
    timezone: str

    model_config = ConfigDict(from_attributes=True)


class SignUpRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    company_name: str = Field(min_length=1, max_length=160)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("full_name", "company_name")
    @classmethod
    def trim_required_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("This field is required.")
        return normalized

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().casefold()
        if normalized.count("@") != 1 or "." not in normalized.rsplit("@", 1)[1]:
            raise ValueError("Enter a valid email address.")
        return normalized


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().casefold()
        if normalized.count("@") != 1 or "." not in normalized.rsplit("@", 1)[1]:
            raise ValueError("Enter a valid email address.")
        return normalized


class GoogleLoginRequest(BaseModel):
    credential: str = Field(min_length=1, max_length=8192)


class AuthUserRead(BaseModel):
    id: int
    email: str
    full_name: str
    company_name: str


class VehicleCreate(BaseModel):
    registration: str = Field(min_length=2, max_length=24)
    make: str = Field(min_length=1, max_length=80)
    model: str = Field(min_length=1, max_length=80)
    manufacturing_year: int | None = Field(default=None, ge=1950, le=2100)
    category: str | None = Field(default=None, max_length=40)
    fuel_type: FuelType = "Diesel"
    assigned_driver: str | None = Field(default=None, max_length=120)
    assigned_driver_id: int | None = Field(default=None, gt=0)
    status: VehicleStatus = "Active"

    @field_validator("registration")
    @classmethod
    def normalize_registration(cls, value: str) -> str:
        normalized = " ".join(value.strip().upper().split())
        if not normalized:
            raise ValueError("Registration is required.")
        return normalized

    @field_validator("make", "model", "category", "assigned_driver")
    @classmethod
    def trim_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class VehicleRead(BaseModel):
    id: int
    registration: str
    make: str
    model: str
    manufacturing_year: int | None
    category: str | None
    fuel_type: str
    assigned_driver: str | None
    assigned_driver_id: int | None
    status: str

    model_config = ConfigDict(from_attributes=True)


class DriverCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=40)
    license_number: str | None = Field(default=None, max_length=64)
    status: DriverStatus = "Active"

    @field_validator("full_name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Driver name is required.")
        return normalized

    @field_validator("email")
    @classmethod
    def normalize_driver_email(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = value.strip().casefold()
        if normalized.count("@") != 1 or "." not in normalized.rsplit("@", 1)[1]:
            raise ValueError("Enter a valid driver email address.")
        return normalized

    @field_validator("phone", "license_number")
    @classmethod
    def normalize_driver_text(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class DriverRead(BaseModel):
    id: int
    full_name: str
    email: str | None
    phone: str | None
    license_number: str | None
    status: str

    model_config = ConfigDict(from_attributes=True)


class TripCreate(BaseModel):
    vehicle_id: int = Field(gt=0)
    driver_id: int | None = Field(default=None, gt=0)
    started_at: datetime
    origin: str = Field(min_length=1, max_length=160)
    destination: str = Field(min_length=1, max_length=160)
    distance_km: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    purpose: str | None = Field(default=None, max_length=240)

    @field_validator("origin", "destination")
    @classmethod
    def normalize_location(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Trip locations are required.")
        return normalized

    @field_validator("purpose")
    @classmethod
    def normalize_purpose(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class TripRead(BaseModel):
    id: int
    vehicle_id: int
    driver_id: int | None
    driver_name: str | None
    started_at: datetime
    origin: str
    destination: str
    distance_km: Decimal
    purpose: str | None

    model_config = ConfigDict(from_attributes=True)

    @field_validator("started_at", mode="before")
    @classmethod
    def serialize_as_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class FuelPurchaseCreate(BaseModel):
    vehicle_id: int = Field(gt=0)
    driver_id: int | None = Field(default=None, gt=0)
    purchased_at: datetime | None = None
    litres: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    unit_price: Decimal = Field(ge=0, max_digits=16, decimal_places=4)
    odometer_km: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    station: str | None = Field(default=None, max_length=120)
    driver_name: str | None = Field(default=None, max_length=120)
    is_full_tank: bool = False

    @field_validator("station", "driver_name")
    @classmethod
    def trim_optional_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class FuelPurchaseRead(BaseModel):
    id: int
    vehicle_id: int
    driver_id: int | None = None
    purchased_at: datetime
    litres: Decimal
    unit_price: Decimal
    total_amount: Decimal
    currency_code: str = "UGX"
    odometer_km: Decimal
    station: str | None
    driver_name: str | None
    is_full_tank: bool
    distance_since_previous_full_tank_km: Decimal | None = None
    fuel_since_previous_full_tank_litres: Decimal | None = None
    km_per_litre: Decimal | None = None
    litres_per_100km: Decimal | None = None
    cost_per_km: Decimal | None = None

    model_config = ConfigDict(from_attributes=True)

    @field_validator("purchased_at", mode="before")
    @classmethod
    def serialize_as_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class DashboardMetrics(BaseModel):
    registered_vehicles: int
    active_vehicles: int
    registered_drivers: int
    fuel_purchases: int
    trips: int
    trip_distance_km: Decimal
    fuel_litres: Decimal
    fuel_expenditure: Decimal
    average_km_per_litre: Decimal | None
    average_litres_per_100km: Decimal | None


class MonthlySummary(BaseModel):
    month: str
    litres: Decimal
    expenditure: Decimal


class MonthlyTripSummary(BaseModel):
    month: str
    trips: int
    distance_km: Decimal


class FuelForecast(BaseModel):
    method: str
    horizon_days: int
    history_days: int
    purchase_count: int
    projected_fuel_litres: Decimal | None
    projected_expenditure: Decimal | None
    note: str


class ConsumptionAlert(BaseModel):
    vehicle_id: int
    registration: str
    current_litres_per_100km: Decimal
    baseline_litres_per_100km: Decimal
    increase_percent: Decimal
    message: str


class VehiclePerformance(BaseModel):
    vehicle_id: int
    registration: str
    make: str
    model: str
    assigned_driver: str | None
    status: str
    average_km_per_litre: Decimal | None
    difference_from_fleet_percent: Decimal | None


class ReviewItem(BaseModel):
    vehicle_id: int
    registration: str
    make: str
    model: str
    status: str
    reason: str
    average_km_per_litre: Decimal | None


class DashboardRead(BaseModel):
    period_days: int
    currency_code: str
    timezone: str
    metrics: DashboardMetrics
    monthly: list[MonthlySummary]
    monthly_trip_distance: list[MonthlyTripSummary]
    forecast: FuelForecast
    consumption_alerts: list[ConsumptionAlert]
    vehicle_performance: list[VehiclePerformance]
    review_items: list[ReviewItem]
    recent_purchases: list[FuelPurchaseRead]
