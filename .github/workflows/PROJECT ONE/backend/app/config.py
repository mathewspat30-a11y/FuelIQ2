from dataclasses import dataclass
import os
import secrets
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


@dataclass(frozen=True)
class Settings:
    database_url: str
    session_secret: str
    cookie_secure: bool
    google_client_id: str | None
    company_id: int
    company_name: str
    country_code: str
    currency_code: str
    timezone: str


def get_settings() -> Settings:
    timezone = os.environ.get("FUELIQ_TIMEZONE", "Africa/Kampala")
    try:
        ZoneInfo(timezone)
    except ZoneInfoNotFoundError as error:
        raise ValueError(f"Unknown FUELIQ_TIMEZONE: {timezone}") from error

    currency_code = os.environ.get("FUELIQ_CURRENCY_CODE", "UGX").upper()
    country_code = os.environ.get("FUELIQ_COUNTRY_CODE", "UG").upper()
    if len(currency_code) != 3:
        raise ValueError("FUELIQ_CURRENCY_CODE must be a three-letter ISO 4217 code.")
    if len(country_code) != 2:
        raise ValueError("FUELIQ_COUNTRY_CODE must be a two-letter ISO 3166-1 code.")

    return Settings(
        database_url=os.environ.get("FUELIQ_DATABASE_URL", "sqlite:///./fueliq.db"),
        session_secret=os.environ.get("FUELIQ_SESSION_SECRET") or secrets.token_urlsafe(48),
        cookie_secure=os.environ.get("FUELIQ_COOKIE_SECURE", "false").lower() == "true",
        google_client_id=os.environ.get("FUELIQ_GOOGLE_CLIENT_ID") or None,
        company_id=int(os.environ.get("FUELIQ_COMPANY_ID", "1")),
        company_name=os.environ.get("FUELIQ_COMPANY_NAME", "FuelIQ Local Fleet"),
        country_code=country_code,
        currency_code=currency_code,
        timezone=timezone,
    )
