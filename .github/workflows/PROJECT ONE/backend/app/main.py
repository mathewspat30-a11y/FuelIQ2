from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.db import build_engine, build_session_factory, get_db
from backend.app.auth import (
    SESSION_COOKIE,
    SESSION_MAX_AGE,
    hash_password,
    issue_session,
    require_session_user_id,
    session_user_id,
    verify_google_credential,
    verify_password,
)
from backend.app.models import Base, Company, Driver, FuelPurchase, Trip, User, Vehicle, utc_now
from backend.app.schemas import (
    AuthUserRead,
    CompanyRead,
    ConsumptionAlert,
    DashboardMetrics,
    DashboardRead,
    DriverCreate,
    DriverRead,
    FuelForecast,
    FuelPurchaseCreate,
    FuelPurchaseRead,
    GoogleLoginRequest,
    LoginRequest,
    MonthlySummary,
    MonthlyTripSummary,
    ReviewItem,
    SignUpRequest,
    TripCreate,
    TripRead,
    VehicleCreate,
    VehiclePerformance,
    VehicleRead,
)
from backend.app.services import as_utc, company_local_month, purchase_read, quantize


PROJECT_ROOT = Path(__file__).resolve().parents[2]
ASSETS_ROOT = PROJECT_ROOT / "assets"


def create_app(database_url: str | None = None) -> FastAPI:
    settings = get_settings()
    engine = build_engine(database_url or settings.database_url)
    session_factory = build_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.settings = settings
        with session_factory() as session:
            company = session.get(Company, settings.company_id)
            if company is None:
                session.add(Company(
                    id=settings.company_id,
                    name=settings.company_name,
                    country_code=settings.country_code,
                    currency_code=settings.currency_code,
                    timezone=settings.timezone,
                ))
                session.commit()
        yield
        engine.dispose()

    app = FastAPI(
        title="FuelIQ API",
        version="0.1.0",
        description="Fleet fuel tracking API with account-based fleet isolation.",
        lifespan=lifespan,
    )
    app.mount("/assets", StaticFiles(directory=ASSETS_ROOT), name="assets")

    @app.get("/", include_in_schema=False)
    def frontend() -> FileResponse:
        return FileResponse(PROJECT_ROOT / "index.html")

    def get_current_user(
        request: Request,
        session: Session = Depends(get_db),
    ) -> User:
        user_id = require_session_user_id(request, request.app.state.settings)
        user = session.get(User, user_id)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="This account is no longer available. Please sign in again.",
            )
        return user

    def auth_user_read(session: Session, user: User) -> AuthUserRead:
        company = session.get(Company, user.company_id)
        if company is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The account's fleet workspace could not be found.",
            )
        return AuthUserRead(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            company_name=company.name,
        )

    def create_account(
        session: Session,
        *,
        email: str,
        full_name: str,
        company_name: str,
        password_hash_value: str | None,
        google_subject: str | None = None,
    ) -> User:
        if session.scalar(select(User.id).where(User.email == email)) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists. Please sign in instead.",
            )

        user_count = session.scalar(select(func.count(User.id))) or 0
        if user_count == 0:
            company = session.get(Company, settings.company_id)
            if company is None:
                company = Company(
                    id=settings.company_id,
                    name=company_name,
                    country_code=settings.country_code,
                    currency_code=settings.currency_code,
                    timezone=settings.timezone,
                )
                session.add(company)
            else:
                company.name = company_name
        else:
            company = Company(
                name=company_name,
                country_code=settings.country_code,
                currency_code=settings.currency_code,
                timezone=settings.timezone,
            )
            session.add(company)
            session.flush()

        user = User(
            company_id=company.id,
            email=email,
            full_name=full_name,
            password_hash=password_hash_value,
            google_subject=google_subject,
        )
        session.add(user)
        try:
            session.commit()
        except IntegrityError as error:
            session.rollback()
            if session.scalar(select(User.id).where(User.email == email)) is not None:
                detail = "An account with this email already exists. Please sign in instead."
            else:
                detail = "Another signup is creating a workspace. Please try again."
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=detail,
            ) from error
        session.refresh(user)
        return user

    def set_session_cookie(response: Response, user: User, request: Request) -> None:
        response.set_cookie(
            key=SESSION_COOKIE,
            value=issue_session(user.id, request.app.state.settings),
            max_age=SESSION_MAX_AGE,
            httponly=True,
            secure=request.app.state.settings.cookie_secure,
            samesite="lax",
            path="/",
        )

    @app.get("/api/auth/config")
    def auth_config(request: Request) -> dict[str, str | bool | None]:
        client_id = request.app.state.settings.google_client_id
        return {"google_enabled": bool(client_id), "google_client_id": client_id}

    @app.post("/api/auth/signup", response_model=AuthUserRead, status_code=status.HTTP_201_CREATED)
    def signup(
        payload: SignUpRequest,
        request: Request,
        response: Response,
        session: Session = Depends(get_db),
    ) -> AuthUserRead:
        user = create_account(
            session,
            email=payload.email,
            full_name=payload.full_name,
            company_name=payload.company_name,
            password_hash_value=hash_password(payload.password),
        )
        set_session_cookie(response, user, request)
        return auth_user_read(session, user)

    @app.post("/api/auth/login", response_model=AuthUserRead)
    def login(
        payload: LoginRequest,
        request: Request,
        response: Response,
        session: Session = Depends(get_db),
    ) -> AuthUserRead:
        user = session.scalar(select(User).where(User.email == payload.email))
        if user is None or not verify_password(payload.password, user.password_hash):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Email or password is incorrect.",
            )
        set_session_cookie(response, user, request)
        return auth_user_read(session, user)

    @app.post("/api/auth/google", response_model=AuthUserRead)
    def google_login(
        payload: GoogleLoginRequest,
        request: Request,
        response: Response,
        session: Session = Depends(get_db),
    ) -> AuthUserRead:
        client_id = request.app.state.settings.google_client_id
        if not client_id:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Google sign-in is not configured for this application.",
            )
        claims = verify_google_credential(payload.credential, client_id)
        google_subject = str(claims["sub"])
        user = session.scalar(select(User).where(User.google_subject == google_subject))
        if user is None:
            email = str(claims["email"]).strip().casefold()
            if session.scalar(select(User.id).where(User.email == email)) is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This email already has a password account. Sign in with your password first.",
                )
            full_name = str(claims.get("name") or email.split("@", 1)[0])[:120]
            user = create_account(
                session,
                email=email,
                full_name=full_name,
                company_name=f"{full_name}'s Fleet"[:160],
                password_hash_value=None,
                google_subject=google_subject,
            )
        set_session_cookie(response, user, request)
        return auth_user_read(session, user)

    @app.get("/api/auth/me", response_model=AuthUserRead | None)
    def read_current_user(
        request: Request,
        session: Session = Depends(get_db),
    ) -> AuthUserRead | None:
        user_id = session_user_id(
            request.cookies.get(SESSION_COOKIE), request.app.state.settings
        )
        user = session.get(User, user_id) if user_id is not None else None
        return auth_user_read(session, user) if user is not None else None

    @app.post("/api/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
    def logout(request: Request) -> Response:
        response = Response(status_code=status.HTTP_204_NO_CONTENT)
        response.delete_cookie(
            key=SESSION_COOKIE,
            path="/",
            httponly=True,
            secure=request.app.state.settings.cookie_secure,
            samesite="lax",
        )
        return response

    @app.get("/api/health")
    def health(session: Session = Depends(get_db)) -> dict[str, str]:
        session.execute(text("SELECT 1"))
        return {"status": "ok", "database": "connected"}

    def get_company(session: Session, user: User) -> Company:
        company = session.get(Company, user.company_id)
        if company is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Company setup has not completed. Apply database migrations and restart.",
            )
        return company

    def get_driver(session: Session, company: Company, driver_id: int) -> Driver:
        driver = session.scalar(select(Driver).where(
            Driver.id == driver_id,
            Driver.company_id == company.id,
        ))
        if driver is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Driver not found.")
        return driver

    @app.get("/api/drivers", response_model=list[DriverRead])
    def list_drivers(
        current_user: User = Depends(get_current_user),
        session: Session = Depends(get_db),
    ) -> list[Driver]:
        company = get_company(session, current_user)
        return list(session.scalars(
            select(Driver)
            .where(Driver.company_id == company.id)
            .order_by(Driver.full_name)
        ).all())

    @app.post("/api/drivers", response_model=DriverRead, status_code=status.HTTP_201_CREATED)
    def create_driver(
        payload: DriverCreate,
        current_user: User = Depends(get_current_user),
        session: Session = Depends(get_db),
    ) -> Driver:
        company = get_company(session, current_user)
        driver = Driver(company_id=company.id, **payload.model_dump())
        session.add(driver)
        try:
            session.commit()
        except IntegrityError as error:
            session.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A driver with this email already exists in this fleet.",
            ) from error
        session.refresh(driver)
        return driver

    @app.put("/api/drivers/{driver_id}", response_model=DriverRead)
    def update_driver(
        driver_id: int,
        payload: DriverCreate,
        current_user: User = Depends(get_current_user),
        session: Session = Depends(get_db),
    ) -> Driver:
        company = get_company(session, current_user)
        driver = get_driver(session, company, driver_id)
        for field, value in payload.model_dump().items():
            setattr(driver, field, value)
        try:
            session.commit()
        except IntegrityError as error:
            session.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A driver with this email already exists in this fleet.",
            ) from error
        session.refresh(driver)
        return driver

    @app.delete("/api/drivers/{driver_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_driver(
        driver_id: int,
        current_user: User = Depends(get_current_user),
        session: Session = Depends(get_db),
    ) -> Response:
        company = get_company(session, current_user)
        driver = get_driver(session, company, driver_id)
        assigned_vehicles = session.scalars(select(Vehicle).where(
            Vehicle.company_id == company.id,
            Vehicle.assigned_driver_id == driver.id,
        )).all()
        for vehicle in assigned_vehicles:
            vehicle.assigned_driver_id = None
            vehicle.assigned_driver = None
        session.delete(driver)
        session.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get("/api/company", response_model=CompanyRead)
    def read_company(
        request: Request,
        current_user: User = Depends(get_current_user),
        session: Session = Depends(get_db),
    ) -> Company:
        return get_company(session, current_user)

    @app.get("/api/vehicles", response_model=list[VehicleRead])
    def list_vehicles(
        request: Request,
        current_user: User = Depends(get_current_user),
        session: Session = Depends(get_db),
    ) -> list[Vehicle]:
        company = get_company(session, current_user)
        return list(session.scalars(
            select(Vehicle)
            .where(Vehicle.company_id == company.id)
            .order_by(Vehicle.registration)
        ).all())

    @app.post("/api/vehicles", response_model=VehicleRead, status_code=status.HTTP_201_CREATED)
    def create_vehicle(
        payload: VehicleCreate,
        request: Request,
        current_user: User = Depends(get_current_user),
        session: Session = Depends(get_db),
    ) -> Vehicle:
        company = get_company(session, current_user)
        driver = get_driver(session, company, payload.assigned_driver_id) if payload.assigned_driver_id else None
        values = payload.model_dump(exclude={"assigned_driver_id"})
        values["assigned_driver"] = driver.full_name if driver else payload.assigned_driver
        vehicle = Vehicle(
            company_id=company.id,
            assigned_driver_id=driver.id if driver else None,
            **values,
        )
        session.add(vehicle)
        try:
            session.commit()
        except IntegrityError as error:
            session.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A vehicle with this registration already exists in this company.",
            ) from error
        session.refresh(vehicle)
        return vehicle

    @app.put("/api/vehicles/{vehicle_id}", response_model=VehicleRead)
    def update_vehicle(
        vehicle_id: int,
        payload: VehicleCreate,
        request: Request,
        current_user: User = Depends(get_current_user),
        session: Session = Depends(get_db),
    ) -> Vehicle:
        company = get_company(session, current_user)
        vehicle = session.scalar(select(Vehicle).where(
            Vehicle.id == vehicle_id,
            Vehicle.company_id == company.id,
        ))
        if vehicle is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found.")
        driver = get_driver(session, company, payload.assigned_driver_id) if payload.assigned_driver_id else None
        values = payload.model_dump(exclude={"assigned_driver_id"})
        values["assigned_driver"] = driver.full_name if driver else payload.assigned_driver
        for field, value in values.items():
            setattr(vehicle, field, value)
        vehicle.assigned_driver_id = driver.id if driver else None
        try:
            session.commit()
        except IntegrityError as error:
            session.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A vehicle with this registration already exists in this company.",
            ) from error
        session.refresh(vehicle)
        return vehicle

    @app.delete("/api/vehicles/{vehicle_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_vehicle(
        vehicle_id: int,
        current_user: User = Depends(get_current_user),
        session: Session = Depends(get_db),
    ) -> Response:
        company = get_company(session, current_user)
        vehicle = session.scalar(select(Vehicle).where(
            Vehicle.id == vehicle_id,
            Vehicle.company_id == company.id,
        ))
        if vehicle is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found.")
        has_purchases = session.scalar(select(FuelPurchase.id).where(
            FuelPurchase.company_id == company.id,
            FuelPurchase.vehicle_id == vehicle.id,
        ))
        has_trips = session.scalar(select(Trip.id).where(
            Trip.company_id == company.id,
            Trip.vehicle_id == vehicle.id,
        ))
        if has_purchases is not None or has_trips is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This vehicle has saved history and cannot be removed. Set its status to Inactive instead.",
            )
        session.delete(vehicle)
        session.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get("/api/trips", response_model=list[TripRead])
    def list_trips(
        days: int = Query(default=365, ge=1, le=3650),
        limit: int = Query(default=200, ge=1, le=500),
        current_user: User = Depends(get_current_user),
        session: Session = Depends(get_db),
    ) -> list[Trip]:
        company = get_company(session, current_user)
        return list(session.scalars(
            select(Trip)
            .where(
                Trip.company_id == company.id,
                Trip.started_at >= datetime.now(timezone.utc) - timedelta(days=days),
            )
            .order_by(Trip.started_at.desc(), Trip.id.desc())
            .limit(limit)
        ).all())

    @app.post("/api/trips", response_model=TripRead, status_code=status.HTTP_201_CREATED)
    def create_trip(
        payload: TripCreate,
        current_user: User = Depends(get_current_user),
        session: Session = Depends(get_db),
    ) -> Trip:
        company = get_company(session, current_user)
        vehicle = session.scalar(select(Vehicle).where(
            Vehicle.id == payload.vehicle_id,
            Vehicle.company_id == company.id,
        ))
        if vehicle is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found.")
        driver = get_driver(session, company, payload.driver_id) if payload.driver_id else None
        if driver is not None and driver.status != "Active":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Trips can only be assigned to active drivers.",
            )
        started_at = payload.started_at
        if started_at.tzinfo is None:
            started_at = started_at.replace(tzinfo=ZoneInfo(company.timezone))
        trip = Trip(
            company_id=company.id,
            vehicle_id=vehicle.id,
            driver_id=driver.id if driver else None,
            driver_name=driver.full_name if driver else None,
            started_at=started_at.astimezone(timezone.utc),
            origin=payload.origin,
            destination=payload.destination,
            distance_km=payload.distance_km,
            purpose=payload.purpose,
        )
        session.add(trip)
        session.commit()
        session.refresh(trip)
        return trip

    @app.delete("/api/trips/{trip_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_trip(
        trip_id: int,
        current_user: User = Depends(get_current_user),
        session: Session = Depends(get_db),
    ) -> Response:
        company = get_company(session, current_user)
        trip = session.scalar(select(Trip).where(
            Trip.id == trip_id,
            Trip.company_id == company.id,
        ))
        if trip is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found.")
        session.delete(trip)
        session.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get("/api/fuel-purchases", response_model=list[FuelPurchaseRead])
    def list_fuel_purchases(
        request: Request,
        days: int = Query(default=90, ge=1, le=3650),
        vehicle_id: int | None = Query(default=None, gt=0),
        limit: int = Query(default=100, ge=1, le=500),
        current_user: User = Depends(get_current_user),
        session: Session = Depends(get_db),
    ) -> list[FuelPurchaseRead]:
        company = get_company(session, current_user)
        statement = select(FuelPurchase).where(
            FuelPurchase.company_id == company.id,
            FuelPurchase.purchased_at >= datetime.now(timezone.utc) - timedelta(days=days),
        )
        if vehicle_id is not None:
            statement = statement.where(FuelPurchase.vehicle_id == vehicle_id)
        purchases = session.scalars(
            statement.order_by(FuelPurchase.purchased_at.desc(), FuelPurchase.id.desc()).limit(limit)
        ).all()
        return [purchase_read(session, purchase, company) for purchase in purchases]

    @app.post(
        "/api/fuel-purchases",
        response_model=FuelPurchaseRead,
        status_code=status.HTTP_201_CREATED,
    )
    def create_fuel_purchase(
        payload: FuelPurchaseCreate,
        request: Request,
        current_user: User = Depends(get_current_user),
        session: Session = Depends(get_db),
    ) -> FuelPurchaseRead:
        company = get_company(session, current_user)
        vehicle = session.scalar(select(Vehicle).where(
            Vehicle.id == payload.vehicle_id,
            Vehicle.company_id == company.id,
        ))
        if vehicle is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found.")
        driver = get_driver(session, company, payload.driver_id) if payload.driver_id else None
        if driver is not None and driver.status != "Active":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Fuel purchases can only be assigned to active drivers.",
            )

        purchased_at = payload.purchased_at or utc_now()
        if purchased_at.tzinfo is None:
            purchased_at = purchased_at.replace(tzinfo=ZoneInfo(company.timezone))
        purchased_at = purchased_at.astimezone(timezone.utc)

        same_time = session.scalar(select(FuelPurchase.id).where(
            FuelPurchase.company_id == company.id,
            FuelPurchase.vehicle_id == vehicle.id,
            FuelPurchase.purchased_at == purchased_at,
        ))
        if same_time is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This vehicle already has a purchase at that date and time.",
            )

        previous = session.scalar(
            select(FuelPurchase)
            .where(
                FuelPurchase.company_id == company.id,
                FuelPurchase.vehicle_id == vehicle.id,
                FuelPurchase.purchased_at < purchased_at,
            )
            .order_by(FuelPurchase.purchased_at.desc(), FuelPurchase.id.desc())
            .limit(1)
        )
        following = session.scalar(
            select(FuelPurchase)
            .where(
                FuelPurchase.company_id == company.id,
                FuelPurchase.vehicle_id == vehicle.id,
                FuelPurchase.purchased_at > purchased_at,
            )
            .order_by(FuelPurchase.purchased_at, FuelPurchase.id)
            .limit(1)
        )
        if previous is not None and payload.odometer_km <= previous.odometer_km:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Odometer must be greater than the previous reading ({previous.odometer_km} km).",
            )
        if following is not None and payload.odometer_km >= following.odometer_km:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Odometer must be less than the next reading ({following.odometer_km} km).",
            )

        purchase = FuelPurchase(
            company_id=company.id,
            vehicle_id=vehicle.id,
            driver_id=driver.id if driver else None,
            purchased_at=purchased_at,
            litres=payload.litres,
            unit_price=payload.unit_price,
            total_amount=(payload.litres * payload.unit_price).quantize(Decimal("0.01")),
            odometer_km=payload.odometer_km,
            station=payload.station,
            driver_name=driver.full_name if driver else payload.driver_name or vehicle.assigned_driver,
            is_full_tank=payload.is_full_tank,
        )
        session.add(purchase)
        try:
            session.commit()
        except IntegrityError as error:
            session.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The fuel purchase conflicts with an existing record.",
            ) from error
        session.refresh(purchase)
        return purchase_read(session, purchase, company)

    @app.get("/api/dashboard", response_model=DashboardRead)
    def dashboard(
        request: Request,
        days: int = Query(default=90, ge=1, le=3650),
        vehicle_id: int | None = Query(default=None, gt=0),
        current_user: User = Depends(get_current_user),
        session: Session = Depends(get_db),
    ) -> DashboardRead:
        company = get_company(session, current_user)
        vehicle_statement = select(Vehicle).where(Vehicle.company_id == company.id)
        if vehicle_id is not None:
            vehicle_statement = vehicle_statement.where(Vehicle.id == vehicle_id)
        vehicles = list(session.scalars(vehicle_statement.order_by(Vehicle.registration)).all())
        if vehicle_id is not None and not vehicles:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found.")

        vehicle_ids = [vehicle.id for vehicle in vehicles]
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        purchases = []
        if vehicle_ids:
            purchases = list(session.scalars(
                select(FuelPurchase)
                .where(
                    FuelPurchase.company_id == company.id,
                    FuelPurchase.vehicle_id.in_(vehicle_ids),
                    FuelPurchase.purchased_at >= cutoff,
                )
                .order_by(FuelPurchase.purchased_at, FuelPurchase.id)
            ).all())
        purchase_rows = [purchase_read(session, purchase, company) for purchase in purchases]

        total_litres = sum((purchase.litres for purchase in purchases), Decimal("0"))
        total_spend = sum((purchase.total_amount for purchase in purchases), Decimal("0"))
        measured_rows = [
            purchase for purchase in purchase_rows
            if purchase.distance_since_previous_full_tank_km is not None
            and purchase.fuel_since_previous_full_tank_litres is not None
        ]
        measured_distance = sum(
            (row.distance_since_previous_full_tank_km for row in measured_rows),
            Decimal("0"),
        )
        measured_litres = sum(
            (row.fuel_since_previous_full_tank_litres for row in measured_rows),
            Decimal("0"),
        )
        average_km_per_litre = (
            quantize(measured_distance / measured_litres) if measured_litres else None
        )
        average_litres_per_100km = (
            quantize(measured_litres * Decimal("100") / measured_distance)
            if measured_distance
            else None
        )

        local_timezone = ZoneInfo(company.timezone)
        monthly_totals: dict[str, tuple[Decimal, Decimal]] = {}
        for purchase in purchases:
            month = as_utc(purchase.purchased_at).astimezone(local_timezone).strftime("%Y-%m")
            monthly_litres, monthly_spend = monthly_totals.get(
                month, (Decimal("0"), Decimal("0"))
            )
            monthly_totals[month] = (
                monthly_litres + purchase.litres,
                monthly_spend + purchase.total_amount,
            )
        monthly = [
            MonthlySummary(month=month, litres=values[0], expenditure=values[1])
            for month, values in sorted(monthly_totals.items())
        ]

        trips_statement = select(Trip).where(
            Trip.company_id == company.id,
            Trip.started_at >= cutoff,
        )
        if vehicle_id is not None:
            trips_statement = trips_statement.where(Trip.vehicle_id == vehicle_id)
        trips = list(session.scalars(
            trips_statement.order_by(Trip.started_at, Trip.id)
        ).all())
        trip_monthly_totals: dict[str, tuple[int, Decimal]] = {}
        for trip in trips:
            month = as_utc(trip.started_at).astimezone(local_timezone).strftime("%Y-%m")
            month_trips, month_distance = trip_monthly_totals.get(
                month, (0, Decimal("0"))
            )
            trip_monthly_totals[month] = (
                month_trips + 1,
                month_distance + trip.distance_km,
            )
        monthly_trip_distance = [
            MonthlyTripSummary(
                month=month,
                trips=values[0],
                distance_km=quantize(values[1]),
            )
            for month, values in sorted(trip_monthly_totals.items())
        ]

        purchase_dates = sorted({as_utc(purchase.purchased_at).date() for purchase in purchases})
        history_days = (
            max(1, (purchase_dates[-1] - purchase_dates[0]).days)
            if purchase_dates else 0
        )
        enough_forecast_data = len(purchase_dates) >= 3 and history_days >= 30
        forecast = FuelForecast(
            method="Historical baseline (not AI)",
            horizon_days=30,
            history_days=history_days,
            purchase_count=len(purchases),
            projected_fuel_litres=(
                quantize(total_litres * Decimal("30") / Decimal(history_days))
                if enough_forecast_data else None
            ),
            projected_expenditure=(
                quantize(total_spend * Decimal("30") / Decimal(history_days))
                if enough_forecast_data else None
            ),
            note=(
                f"Based on {history_days} days of saved purchases; this is a simple historical "
                "projection, not an AI prediction."
                if enough_forecast_data else
                "Add at least three purchases spanning 30 days to produce a historical projection."
            ),
        )

        consumption_alerts: list[ConsumptionAlert] = []
        for vehicle in vehicles:
            full_tank_records = session.scalars(
                select(FuelPurchase)
                .where(
                    FuelPurchase.company_id == company.id,
                    FuelPurchase.vehicle_id == vehicle.id,
                    FuelPurchase.is_full_tank.is_(True),
                )
                .order_by(FuelPurchase.purchased_at, FuelPurchase.id)
            ).all()
            measured_intervals = [
                purchase_read(session, record, company).litres_per_100km
                for record in full_tank_records
            ]
            measured_intervals = [
                value for value in measured_intervals if value is not None and value > 0
            ]
            if len(measured_intervals) < 3:
                continue
            baseline_consumption = sum(
                measured_intervals[:-1], Decimal("0")
            ) / Decimal(len(measured_intervals) - 1)
            current_consumption = measured_intervals[-1]
            if current_consumption < baseline_consumption * Decimal("1.2"):
                continue
            increase = quantize(
                (current_consumption - baseline_consumption)
                * Decimal("100")
                / baseline_consumption
            )
            consumption_alerts.append(ConsumptionAlert(
                vehicle_id=vehicle.id,
                registration=vehicle.registration,
                current_litres_per_100km=quantize(current_consumption),
                baseline_litres_per_100km=quantize(baseline_consumption),
                increase_percent=increase,
                message=(
                    f"Fuel use is {increase}% above this vehicle's prior full-tank average "
                    "(20% alert threshold)."
                ),
            ))

        vehicle_rows: list[VehiclePerformance] = []
        review_items: list[ReviewItem] = []
        for vehicle in vehicles:
            vehicle_purchases = [
                purchase for purchase in purchase_rows if purchase.vehicle_id == vehicle.id
            ]
            vehicle_measured = [
                purchase for purchase in vehicle_purchases
                if purchase.distance_since_previous_full_tank_km is not None
                and purchase.fuel_since_previous_full_tank_litres is not None
            ]
            vehicle_distance = sum(
                (purchase.distance_since_previous_full_tank_km for purchase in vehicle_measured),
                Decimal("0"),
            )
            vehicle_litres = sum(
                (purchase.fuel_since_previous_full_tank_litres for purchase in vehicle_measured),
                Decimal("0"),
            )
            efficiency = (
                quantize(vehicle_distance / vehicle_litres) if vehicle_litres else None
            )
            difference = None
            if efficiency is not None and average_km_per_litre:
                difference = quantize(
                    (efficiency - average_km_per_litre)
                    / average_km_per_litre
                    * Decimal("100")
                )

            vehicle_rows.append(VehiclePerformance(
                vehicle_id=vehicle.id,
                registration=vehicle.registration,
                make=vehicle.make,
                model=vehicle.model,
                assigned_driver=vehicle.assigned_driver,
                status=vehicle.status,
                average_km_per_litre=efficiency,
                difference_from_fleet_percent=difference,
            ))

            reason = None
            if vehicle.status != "Active":
                reason = f"Vehicle status is {vehicle.status.lower()}."
            elif difference is not None and difference <= Decimal("-10"):
                reason = (
                    f"Measured efficiency is {abs(difference)}% below the fleet average. "
                    "This is a rule-based comparison, not an AI finding."
                )
            if reason:
                review_items.append(ReviewItem(
                    vehicle_id=vehicle.id,
                    registration=vehicle.registration,
                    make=vehicle.make,
                    model=vehicle.model,
                    status=vehicle.status,
                    reason=reason,
                    average_km_per_litre=efficiency,
                ))

        recent_purchases = sorted(
            purchase_rows,
            key=lambda item: (item.purchased_at, item.id),
            reverse=True,
        )[:5]
        trip_distance = sum((trip.distance_km for trip in trips), Decimal("0"))
        registered_drivers = session.scalar(
            select(func.count(Driver.id)).where(Driver.company_id == company.id)
        ) or 0
        metrics = DashboardMetrics(
            registered_vehicles=len(vehicles),
            active_vehicles=sum(vehicle.status == "Active" for vehicle in vehicles),
            registered_drivers=registered_drivers,
            fuel_purchases=len(purchases),
            trips=len(trips),
            trip_distance_km=quantize(trip_distance),
            fuel_litres=total_litres,
            fuel_expenditure=total_spend,
            average_km_per_litre=average_km_per_litre,
            average_litres_per_100km=average_litres_per_100km,
        )
        return DashboardRead(
            period_days=days,
            currency_code=company.currency_code,
            timezone=company.timezone,
            metrics=metrics,
            monthly=monthly,
            monthly_trip_distance=monthly_trip_distance,
            forecast=forecast,
            consumption_alerts=consumption_alerts,
            vehicle_performance=vehicle_rows,
            review_items=review_items,
            recent_purchases=recent_purchases,
        )

    return app


app = create_app()
