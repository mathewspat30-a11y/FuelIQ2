import json
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app import auth as auth_module
from backend.app.db import build_engine
from backend.app.main import create_app
from backend.app.models import Base


@pytest.fixture
def client(tmp_path):
    database_url = f"sqlite:///{tmp_path / 'fueliq-test.db'}"
    engine = build_engine(database_url)
    Base.metadata.create_all(engine)
    engine.dispose()
    app = create_app(database_url)
    with TestClient(app) as test_client:
        response = test_client.post("/api/auth/signup", json={
            "full_name": "Test Fleet Owner",
            "company_name": "FuelIQ Test Fleet",
            "email": "owner@example.com",
            "password": "secure-test-password",
        })
        assert response.status_code == 201
        yield test_client


def add_vehicle(client: TestClient) -> int:
    response = client.post("/api/vehicles", json={
        "registration": " uax 123a ",
        "make": "Toyota",
        "model": "Hilux",
        "fuel_type": "Diesel",
        "assigned_driver": "Daniel Okello",
    })
    assert response.status_code == 201
    assert response.json()["registration"] == "UAX 123A"
    return response.json()["id"]


def add_purchase(
    client: TestClient,
    vehicle_id: int,
    odometer: int,
    day: int,
    litres: int = 50,
) -> dict:
    purchased_at = datetime.now(timezone.utc) - timedelta(days=day)
    response = client.post("/api/fuel-purchases", json={
        "vehicle_id": vehicle_id,
        "purchased_at": purchased_at.isoformat(),
        "litres": str(litres),
        "unit_price": "5500",
        "odometer_km": str(odometer),
        "station": "Kampala Fuel Station",
        "is_full_tank": True,
    })
    assert response.status_code == 201, response.text
    return response.json()


def test_health_and_company_use_uganda_defaults(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok", "database": "connected"}
    company = client.get("/api/company").json()
    assert company["country_code"] == "UG"
    assert company["currency_code"] == "UGX"
    assert company["timezone"] == "Africa/Kampala"


def test_fleet_endpoints_require_sign_in_but_health_is_public(client: TestClient) -> None:
    client.cookies.clear()

    assert client.get("/api/health").status_code == 200
    assert client.get("/api/vehicles").status_code == 401
    assert client.get("/api/company").status_code == 401


def test_accounts_have_isolated_fleets_and_existing_user_can_sign_back_in(
    client: TestClient,
) -> None:
    vehicle_id = add_vehicle(client)
    original_company = client.get("/api/company").json()

    response = client.post("/api/auth/signup", json={
        "full_name": "Second Owner",
        "company_name": "Separate Fleet",
        "email": "second@example.com",
        "password": "another-secure-password",
    })
    assert response.status_code == 201
    assert client.get("/api/company").json()["id"] != original_company["id"]
    assert client.get("/api/vehicles").json() == []

    client.post("/api/auth/logout")
    response = client.post("/api/auth/login", json={
        "email": "OWNER@example.com",
        "password": "secure-test-password",
    })
    assert response.status_code == 200
    assert client.get("/api/company").json()["id"] == original_company["id"]
    assert client.get("/api/vehicles").json()[0]["id"] == vehicle_id


def test_signup_duplicate_and_bad_password_are_rejected(client: TestClient) -> None:
    duplicate = client.post("/api/auth/signup", json={
        "full_name": "Duplicate Owner",
        "company_name": "Duplicate Fleet",
        "email": "OWNER@example.com",
        "password": "another-secure-password",
    })
    assert duplicate.status_code == 409

    client.post("/api/auth/logout")
    invalid_login = client.post("/api/auth/login", json={
        "email": "owner@example.com",
        "password": "incorrect-password",
    })
    assert invalid_login.status_code == 401


def test_google_identity_requires_verified_email_and_configured_audience(monkeypatch) -> None:
    claims = {
        "aud": "configured-client",
        "iss": "https://accounts.google.com",
        "exp": str(int(time.time()) + 60),
        "email_verified": "true",
        "sub": "google-user-id",
        "email": "google@example.com",
    }

    class GoogleResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self):
            return json.dumps(claims).encode()

    monkeypatch.setattr(auth_module, "urlopen", lambda *_args, **_kwargs: GoogleResponse())

    verified = auth_module.verify_google_credential("credential", "configured-client")
    assert verified["sub"] == "google-user-id"

    claims["aud"] = "another-client"
    with pytest.raises(HTTPException) as error:
        auth_module.verify_google_credential("credential", "configured-client")
    assert error.value.status_code == 401


def test_full_tank_fuel_records_compute_efficiency_from_actual_entries(client: TestClient) -> None:
    vehicle_id = add_vehicle(client)
    first = add_purchase(client, vehicle_id, 10_000, 10)
    second = add_purchase(client, vehicle_id, 10_400, 2)

    assert first["km_per_litre"] is None
    assert Decimal(second["distance_since_previous_full_tank_km"]) == Decimal("400.0000")
    assert Decimal(second["fuel_since_previous_full_tank_litres"]) == Decimal("50.0000")
    assert Decimal(second["km_per_litre"]) == Decimal("8.0000")
    assert Decimal(second["litres_per_100km"]) == Decimal("12.5000")
    assert Decimal(second["cost_per_km"]) == Decimal("687.5000")


def test_odometer_must_increase_for_later_purchase(client: TestClient) -> None:
    vehicle_id = add_vehicle(client)
    add_purchase(client, vehicle_id, 10_400, 2)

    response = client.post("/api/fuel-purchases", json={
        "vehicle_id": vehicle_id,
        "purchased_at": datetime.now(timezone.utc).isoformat(),
        "litres": "35",
        "unit_price": "5500",
        "odometer_km": "10300",
    })
    assert response.status_code == 422
    assert "greater than the previous reading" in response.json()["detail"]


def test_duplicate_registration_is_rejected(client: TestClient) -> None:
    add_vehicle(client)
    response = client.post("/api/vehicles", json={
        "registration": "UAX 123A",
        "make": "Toyota",
        "model": "Hilux",
    })
    assert response.status_code == 409


def test_vehicle_can_be_updated_and_removed_without_saved_history(client: TestClient) -> None:
    vehicle_id = add_vehicle(client)
    updated = client.put(f"/api/vehicles/{vehicle_id}", json={
        "registration": "UAX 123B",
        "make": "Toyota",
        "model": "Hilux",
        "fuel_type": "Diesel",
        "status": "Inactive",
    })
    assert updated.status_code == 200
    assert updated.json()["registration"] == "UAX 123B"
    assert updated.json()["status"] == "Inactive"

    removed = client.delete(f"/api/vehicles/{vehicle_id}")
    assert removed.status_code == 204
    assert client.get("/api/vehicles").json() == []


def test_vehicle_with_history_cannot_be_removed(client: TestClient) -> None:
    vehicle_id = add_vehicle(client)
    add_purchase(client, vehicle_id, 10_000, 1)

    response = client.delete(f"/api/vehicles/{vehicle_id}")
    assert response.status_code == 409
    assert client.get("/api/vehicles").json()[0]["id"] == vehicle_id


def test_fuel_purchase_can_be_linked_to_a_managed_driver(client: TestClient) -> None:
    vehicle_id = add_vehicle(client)
    driver = client.post("/api/drivers", json={"full_name": "Amina Kato"}).json()
    purchase = client.post("/api/fuel-purchases", json={
        "vehicle_id": vehicle_id,
        "driver_id": driver["id"],
        "litres": "40",
        "unit_price": "5500",
        "odometer_km": "10000",
    })

    assert purchase.status_code == 201
    assert purchase.json()["driver_id"] == driver["id"]
    assert purchase.json()["driver_name"] == "Amina Kato"


def test_driver_and_trip_management_updates_analytics_and_preserves_history(
    client: TestClient,
) -> None:
    vehicle_id = add_vehicle(client)
    driver_response = client.post("/api/drivers", json={
        "full_name": "Amina Kato",
        "email": "amina@example.com",
        "phone": "+256700000000",
        "license_number": "DL-100",
    })
    assert driver_response.status_code == 201
    driver_id = driver_response.json()["id"]
    updated_driver = client.put(f"/api/drivers/{driver_id}", json={
        "full_name": "Amina Kato",
        "email": "amina@example.com",
        "phone": "+256711111111",
        "license_number": "DL-100",
        "status": "Active",
    })
    assert updated_driver.status_code == 200
    assert updated_driver.json()["phone"] == "+256711111111"

    assignment = client.put(f"/api/vehicles/{vehicle_id}", json={
        "registration": "UAX 123A",
        "make": "Toyota",
        "model": "Hilux",
        "fuel_type": "Diesel",
        "assigned_driver_id": driver_id,
        "status": "Active",
    })
    assert assignment.status_code == 200
    assert assignment.json()["assigned_driver"] == "Amina Kato"

    trip = client.post("/api/trips", json={
        "vehicle_id": vehicle_id,
        "driver_id": driver_id,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "origin": "Kampala",
        "destination": "Jinja",
        "distance_km": "82.5",
        "purpose": "Delivery",
    })
    assert trip.status_code == 201
    trip_id = trip.json()["id"]

    dashboard = client.get("/api/dashboard?days=30").json()
    assert dashboard["metrics"]["registered_drivers"] == 1
    assert dashboard["metrics"]["trips"] == 1
    assert Decimal(dashboard["metrics"]["trip_distance_km"]) == Decimal("82.5000")
    assert dashboard["monthly_trip_distance"][0]["trips"] == 1

    removed_driver = client.delete(f"/api/drivers/{driver_id}")
    assert removed_driver.status_code == 204
    saved_trip = client.get("/api/trips").json()[0]
    assert saved_trip["driver_id"] is None
    assert saved_trip["driver_name"] == "Amina Kato"
    assert client.get("/api/vehicles").json()[0]["assigned_driver_id"] is None

    assert client.delete(f"/api/trips/{trip_id}").status_code == 204
    assert client.delete(f"/api/vehicles/{vehicle_id}").status_code == 204


def test_dashboard_projects_from_history_and_flags_high_consumption(client: TestClient) -> None:
    vehicle_id = add_vehicle(client)
    add_purchase(client, vehicle_id, 10_000, 80)
    add_purchase(client, vehicle_id, 10_500, 50)
    add_purchase(client, vehicle_id, 11_000, 20)
    add_purchase(client, vehicle_id, 11_600, 1, litres=72)

    dashboard = client.get("/api/dashboard?days=90").json()
    forecast = dashboard["forecast"]
    assert forecast["method"] == "Historical baseline (not AI)"
    assert forecast["projected_fuel_litres"] is not None
    assert len(dashboard["consumption_alerts"]) == 1
    alert = dashboard["consumption_alerts"][0]
    assert alert["registration"] == "UAX 123A"
    assert Decimal(alert["increase_percent"]) == Decimal("20.0000")


def test_dashboard_aggregates_persisted_records_and_handles_no_efficiency_history(
    client: TestClient,
) -> None:
    vehicle_id = add_vehicle(client)
    add_purchase(client, vehicle_id, 10_000, 10)
    add_purchase(client, vehicle_id, 10_400, 2)

    response = client.get("/api/dashboard?days=30")
    assert response.status_code == 200
    body = response.json()
    assert body["metrics"]["registered_vehicles"] == 1
    assert body["metrics"]["fuel_purchases"] == 2
    assert Decimal(body["metrics"]["fuel_litres"]) == Decimal("100.000")
    assert Decimal(body["metrics"]["fuel_expenditure"]) == Decimal("550000.00")
    assert Decimal(body["metrics"]["average_km_per_litre"]) == Decimal("8.0000")
    assert len(body["recent_purchases"]) == 2


def test_dashboard_returns_empty_metrics_when_no_real_records_exist(client: TestClient) -> None:
    response = client.get("/api/dashboard")
    assert response.status_code == 200
    body = response.json()
    assert body["metrics"]["registered_vehicles"] == 0
    assert body["metrics"]["fuel_purchases"] == 0
    assert body["metrics"]["average_km_per_litre"] is None
    assert body["monthly"] == []
    assert body["forecast"]["projected_fuel_litres"] is None
    assert body["consumption_alerts"] == []
