# FuelIQ

FuelIQ is a local-first fleet fuel tracking prototype. Its first backend slice stores company, vehicle, and fuel-purchase records, then calculates dashboard totals from those saved records. It does not generate AI predictions.

## What works in this stage

- FastAPI serves the existing browser frontend and JSON endpoints from one local origin.
- SQLite is the local default; SQLAlchemy and Alembic support a PostgreSQL deployment.
- The default development company is configured for Uganda (`UG`), Ugandan shillings (`UGX`), and `Africa/Kampala`.
- Fuel purchases retain the odometer reading, station, driver, unit price, amount, purchase time, and full-tank indicator.
- Accounts can manage private fleet workspaces with editable vehicles, driver profiles, trip logs, and fuel records.
- Efficiency metrics are only reported between full-tank records. The API validates vehicle registration, positive fuel amounts, and odometer order.
- The dashboard refreshes regularly, and analytics charts can be filtered by period. Totals and comparisons use saved records.
- Fuel outlooks are a clearly labeled local historical baseline (not AI); they need at least three purchases spanning 30 days. Consumption alerts trigger at 20% above a vehicle's prior full-tank average after enough measured intervals.
- Vehicles with fuel or trip history cannot be deleted, preserving historical records; they can be marked inactive instead.

FuelIQ now supports email/password accounts and optional Google sign-in. Each signup gets a private fleet workspace; the first account adopts the configured local company so existing local fleet data remains available. Google sign-in requires a Google OAuth client ID. Use a strong session secret and HTTPS before deploying to a shared network.

## Run locally

Install [uv](https://docs.astral.sh/uv/) if it is not already available, then:

```powershell
uv sync --extra dev
uv run alembic upgrade head
uv run uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`. The API documentation is at `http://127.0.0.1:8000/docs`.

The default database is `fueliq.db` in the project directory. To use PostgreSQL, install and start PostgreSQL, copy `.env.example` to `.env`, set `FUELIQ_DATABASE_URL` and a long random `FUELIQ_SESSION_SECRET`, then run the same migration and server commands. When no session secret is configured, FuelIQ generates one at startup; sessions will expire when the process restarts. To enable Google sign-in, set `FUELIQ_GOOGLE_CLIENT_ID` to a web OAuth client ID and add the app's origin (for example `http://127.0.0.1:8000`) to its authorized JavaScript origins. Set `FUELIQ_COOKIE_SECURE=true` when serving over HTTPS. The server reads environment variables; it does not load `.env` automatically, so set them in the shell or your process manager.

## API outline

- `GET /api/health` — API and database connectivity.
- `POST /api/auth/signup|login|google` — create an account or start a session.
- `GET /api/auth/me` — current signed-in account; `POST /api/auth/logout` clears the session.
- `GET /api/auth/config` — frontend Google sign-in configuration status.
- `GET /api/company` — signed-in account's company currency and timezone.
- `GET|POST /api/vehicles` — list and register vehicles; `PUT|DELETE /api/vehicles/{id}` update or remove vehicles without history.
- `GET|POST /api/drivers` — list and add drivers; `PUT|DELETE /api/drivers/{id}` edit or remove driver profiles.
- `GET|POST /api/trips` — list and record trips; `DELETE /api/trips/{id}` remove a trip.
- `GET|POST /api/fuel-purchases` — record and list purchases.
- `GET /api/dashboard?days=90&vehicle_id=...` — live summaries, trip analytics, historical fuel outlook, and consumption alerts.

All fleet and company endpoints require a signed-in account. Accounts cannot access another account's vehicle or purchase records.

For reliable consumption measurements, record full-tank purchases with accurate odometer readings. The first full-tank entry establishes a baseline; the next full-tank entry allows a full-to-full calculation.

## AI roadmap

Fuel forecasts and a chat assistant are intentionally not enabled yet. They need real historical purchase and odometer data, plus a configured model provider for the assistant. The first AI milestone should compare a documented baseline model against held-out fleet history and report forecast error; only then should forecasts or AI-generated recommendations appear in the interface.
