const state = {
    company: null,
    vehicles: [],
    drivers: [],
    user: null,
    currencyFormat: null,
    compactCurrencyFormat: null,
    refreshTimer: null,
    editingVehicleId: null,
    editingDriverId: null,
};

const numberFormat = new Intl.NumberFormat("en-UG", { maximumFractionDigits: 1 });
const wholeNumberFormat = new Intl.NumberFormat("en-UG", { maximumFractionDigits: 0 });
let dateFormat = new Intl.DateTimeFormat("en-UG", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "Africa/Kampala",
});
const localNumberFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });

function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (character) => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
    })[character]);
}

function displayNumber(value, formatter = numberFormat) {
    return value === null || value === undefined ? "—" : formatter.format(Number(value));
}

function formatCurrency(value, compact = false) {
    if (value === null || value === undefined) {
        return "—";
    }
    const formatter = compact ? state.compactCurrencyFormat : state.currencyFormat;
    return formatter ? formatter.format(Number(value)) : displayNumber(value);
}

function formatDate(value) {
    if (!value) {
        return "—";
    }
    return dateFormat.format(new Date(value));
}

async function apiRequest(path, options = {}) {
    const response = await fetch(path, {
        ...options,
        headers: {
            ...(options.body ? { "Content-Type": "application/json" } : {}),
            ...options.headers,
        },
    });
    const payload = response.status === 204 ? null : await response.json();

    if (!response.ok) {
        const detail = Array.isArray(payload.detail)
            ? payload.detail.map((item) => item.msg).join("; ")
            : payload.detail;
        const error = new Error(detail || `Request failed with status ${response.status}.`);
        error.status = response.status;
        throw error;
    }
    return payload;
}

function setApiStatus(message, status) {
    const element = document.querySelector("#api-status");
    element.textContent = message;
    element.dataset.state = status;
}

function setMessage(elementId, message) {
    const element = document.querySelector(elementId);
    element.textContent = message;
    element.hidden = !message;
}

function renderEmptyTable(tableId, colspan, message) {
    document.querySelector(tableId).innerHTML =
        `<tr><td class="empty-cell" colspan="${colspan}">${escapeHtml(message)}</td></tr>`;
}

function renderBarChart(containerId, monthRows, key, kind) {
    const container = document.querySelector(containerId);
    const values = monthRows.map((row) => Number(row[key] || 0));
    const maximum = Math.max(...values, 1);
    const isSpend = kind === "spend";
    const isDistance = kind === "distance";

    if (!monthRows.length || values.every((value) => value === 0)) {
        container.setAttribute("aria-label", "No purchase records for this period");
        container.innerHTML = '<div class="empty-chart">No saved purchases in this period.</div>';
        return;
    }

    const labels = monthRows.map((row) => {
        const date = new Date(`${row.month}-01T12:00:00Z`);
        return new Intl.DateTimeFormat("en-UG", { month: "short", timeZone: "UTC" }).format(date);
    });
    container.setAttribute(
        "aria-label",
        `${isSpend ? "Monthly fuel expenditure" : isDistance ? "Monthly trip distance" : "Monthly fuel volume"}: ` +
        monthRows.map((row, index) => {
            const value = Number(row[key] || 0);
            const unit = isDistance ? "km" : "litres";
            return `${row.month}, ${isSpend ? formatCurrency(value) : `${displayNumber(value)} ${unit}`}`;
        }).join("; ")
    );

    container.innerHTML = monthRows.map((row, index) => {
        const value = Number(row[key] || 0);
        const height = value > 0 ? Math.max(2, (value / maximum) * 100) : 0;
        const displayValue = isSpend
            ? formatCurrency(value, true)
            : `${displayNumber(value, wholeNumberFormat)}${isDistance ? " km" : ""}`;
        return `
            <div class="bar-column">
                <span class="bar-value">${escapeHtml(displayValue)}</span>
                <div class="bar-track" aria-hidden="true">
                    <div class="bar-fill ${isSpend ? "" : isDistance ? "distance" : "volume"}" style="height: ${height}%"></div>
                </div>
                <span class="bar-month">${escapeHtml(labels[index])}</span>
            </div>
        `;
    }).join("");
}

function renderEfficiency(rows) {
    const tableBody = document.querySelector("#efficiency-list");
    if (!rows.length) {
        renderEmptyTable("#efficiency-list", 4, "Register vehicles to see their measured efficiency.");
        return;
    }

    tableBody.innerHTML = rows.map((row) => {
        const difference = row.difference_from_fleet_percent === null
            ? null
            : Number(row.difference_from_fleet_percent);
        const comparison = difference === null
            ? "Need full-tank data"
            : difference === 0
                ? "At company average"
                : `${Math.abs(Math.round(difference))}% ${difference > 0 ? "above" : "below"}`;
        const direction = difference !== null && difference >= 0 ? "above" : "below";
        const vehicleName = `${row.make} ${row.model}`;
        return `
            <tr>
                <td>
                    <span class="table-primary">${escapeHtml(row.registration)}</span>
                    <span class="table-secondary">${escapeHtml(vehicleName)}</span>
                </td>
                <td>${escapeHtml(row.assigned_driver || "Unassigned")}</td>
                <td class="numeric">${row.average_km_per_litre === null
                    ? "—"
                    : `${displayNumber(row.average_km_per_litre)} km/L`}</td>
                <td><span class="variance ${difference === null ? "" : direction}">${escapeHtml(comparison)}</span></td>
            </tr>
        `;
    }).join("");
}

function renderReviewItems(items) {
    const list = document.querySelector("#attention-list");
    if (!items.length) {
        list.innerHTML = '<li class="review-row"><span class="review-reason">No status or efficiency review items for this period.</span></li>';
        return;
    }

    list.innerHTML = items.map((item) => {
        const inService = item.status !== "Active";
        return `
            <li class="review-row">
                <span>
                    <span class="review-vehicle">${escapeHtml(item.registration)} · ${escapeHtml(`${item.make} ${item.model}`)}</span>
                    <span class="review-reason">${escapeHtml(item.reason)}</span>
                </span>
                <span class="review-status ${inService ? "service" : ""}">${inService ? "Status" : "Efficiency"}</span>
            </li>
        `;
    }).join("");
}

function renderActivity(rows) {
    if (!rows.length) {
        renderEmptyTable("#activity-list", 5, "No saved fuel purchases in this period.");
        return;
    }

    const vehicleById = new Map(state.vehicles.map((vehicle) => [vehicle.id, vehicle]));
    document.querySelector("#activity-list").innerHTML = rows.map((row) => {
        const vehicle = vehicleById.get(row.vehicle_id);
        return `
            <tr>
                <td>${escapeHtml(formatDate(row.purchased_at))}</td>
                <td>${escapeHtml(vehicle ? vehicle.registration : "Vehicle unavailable")}</td>
                <td>${escapeHtml(row.driver_name || vehicle?.assigned_driver || "Unassigned")}</td>
                <td class="numeric">${displayNumber(row.litres)} L</td>
                <td class="numeric">${escapeHtml(formatCurrency(row.total_amount))}</td>
            </tr>
        `;
    }).join("");
}

function renderDashboard(dashboard) {
    const metrics = dashboard.metrics;
    document.querySelector("#vehicles-total").textContent =
        wholeNumberFormat.format(metrics.registered_vehicles);
    document.querySelector("#vehicles-active").textContent =
        wholeNumberFormat.format(metrics.active_vehicles);
    document.querySelector("#fuel-total").textContent =
        `${wholeNumberFormat.format(metrics.fuel_litres)} L`;
    document.querySelector("#spend-total").textContent =
        formatCurrency(metrics.fuel_expenditure);
    document.querySelector("#spend-foot").textContent =
        `${dashboard.currency_code} · selected period`;
    document.querySelector("#spend-currency").textContent = dashboard.currency_code;
    document.querySelector("#activity-currency").textContent = dashboard.currency_code;
    document.querySelector("#efficiency-total").textContent =
        metrics.average_km_per_litre === null
            ? "—"
            : `${displayNumber(metrics.average_km_per_litre)} km/L`;
    document.querySelector("#drivers-total").textContent =
        wholeNumberFormat.format(metrics.registered_drivers);
    document.querySelector("#trips-total").textContent =
        wholeNumberFormat.format(metrics.trips);
    document.querySelector("#trip-distance-foot").textContent =
        `${displayNumber(metrics.trip_distance_km, wholeNumberFormat)} km · selected period`;
    document.querySelector("#filter-note").textContent =
        `${metrics.fuel_purchases} saved purchase${metrics.fuel_purchases === 1 ? "" : "s"} · ${dashboard.period_days} days`;

    renderBarChart("#spend-chart", dashboard.monthly, "expenditure", "spend");
    renderBarChart("#volume-chart", dashboard.monthly, "litres", "volume");
    renderEfficiency(dashboard.vehicle_performance);
    renderReviewItems(dashboard.review_items);
    renderBarChart("#analytics-trips-chart", dashboard.monthly_trip_distance, "distance_km", "distance");
    renderForecast(dashboard.forecast);
    renderConsumptionAlerts(dashboard.consumption_alerts);
    renderActivity(dashboard.recent_purchases);
}

function renderForecast(forecast) {
    document.querySelector("#forecast-litres").textContent =
        forecast.projected_fuel_litres === null
            ? "Not enough data"
            : `${displayNumber(forecast.projected_fuel_litres)} L`;
    document.querySelector("#forecast-spend").textContent =
        forecast.projected_expenditure === null
            ? "—"
            : formatCurrency(forecast.projected_expenditure);
    document.querySelector("#forecast-note").textContent = forecast.note;
}

function renderConsumptionAlerts(alerts) {
    const list = document.querySelector("#consumption-alert-list");
    if (!alerts.length) {
        list.innerHTML = '<li class="review-row"><span class="review-reason">No unusual consumption alerts. Alerts need at least three measured full-tank intervals.</span></li>';
        return;
    }
    list.innerHTML = alerts.map((alert) => `
        <li class="review-row">
            <span>
                <span class="review-vehicle">${escapeHtml(alert.registration)} · ${displayNumber(alert.current_litres_per_100km)} L/100 km</span>
                <span class="review-reason">${escapeHtml(alert.message)} Baseline: ${displayNumber(alert.baseline_litres_per_100km)} L/100 km.</span>
            </span>
            <span class="review-status service">+${displayNumber(alert.increase_percent)}%</span>
        </li>
    `).join("");
}

function renderVehicleOptions() {
    const dashboardSelect = document.querySelector("#vehicle-filter");
    const purchaseSelect = document.querySelector("#purchase-vehicle");
    const purchaseDriverSelect = document.querySelector("#purchase-driver");
    const assignedDriverSelect = document.querySelector("#vehicle-driver");
    const tripVehicleSelect = document.querySelector("#trip-vehicle");
    const tripDriverSelect = document.querySelector("#trip-driver");
    const dashboardValue = dashboardSelect.value || "all";
    const purchaseValue = purchaseSelect.value;
    const purchaseDriverValue = purchaseDriverSelect.value;
    const assignedDriverValue = assignedDriverSelect.value;
    const tripVehicleValue = tripVehicleSelect.value;
    const tripDriverValue = tripDriverSelect.value;

    dashboardSelect.innerHTML = [
        '<option value="all">All vehicles</option>',
        ...state.vehicles.map((vehicle) =>
            `<option value="${vehicle.id}">${escapeHtml(vehicle.registration)} · ${escapeHtml(vehicle.make)} ${escapeHtml(vehicle.model)}</option>`
        ),
    ].join("");
    if (state.vehicles.some((vehicle) => String(vehicle.id) === dashboardValue)) {
        dashboardSelect.value = dashboardValue;
    }

    purchaseSelect.innerHTML = [
        '<option value="">Select a vehicle</option>',
        ...state.vehicles.map((vehicle) =>
            `<option value="${vehicle.id}">${escapeHtml(vehicle.registration)} · ${escapeHtml(vehicle.make)} ${escapeHtml(vehicle.model)}</option>`
        ),
    ].join("");
    if (state.vehicles.some((vehicle) => String(vehicle.id) === purchaseValue)) {
        purchaseSelect.value = purchaseValue;
    }
    purchaseDriverSelect.innerHTML = [
        '<option value="">Use the vehicle assigned driver</option>',
        ...state.drivers.filter((driver) => driver.status === "Active").map((driver) =>
            `<option value="${driver.id}">${escapeHtml(driver.full_name)}</option>`
        ),
    ].join("");
    if (state.drivers.some((driver) => String(driver.id) === purchaseDriverValue && driver.status === "Active")) {
        purchaseDriverSelect.value = purchaseDriverValue;
    }
    assignedDriverSelect.innerHTML = [
        '<option value="">No assigned driver</option>',
        ...state.drivers.map((driver) =>
            `<option value="${driver.id}">${escapeHtml(driver.full_name)}${driver.status === "Inactive" ? " · Inactive" : ""}</option>`
        ),
    ].join("");
    if (state.drivers.some((driver) => String(driver.id) === assignedDriverValue)) {
        assignedDriverSelect.value = assignedDriverValue;
    }
    tripVehicleSelect.innerHTML = [
        '<option value="">Select a vehicle</option>',
        ...state.vehicles.map((vehicle) =>
            `<option value="${vehicle.id}">${escapeHtml(vehicle.registration)} · ${escapeHtml(vehicle.make)} ${escapeHtml(vehicle.model)}</option>`
        ),
    ].join("");
    if (state.vehicles.some((vehicle) => String(vehicle.id) === tripVehicleValue)) {
        tripVehicleSelect.value = tripVehicleValue;
    }
    tripDriverSelect.innerHTML = [
        '<option value="">No driver assigned</option>',
        ...state.drivers.filter((driver) => driver.status === "Active").map((driver) =>
            `<option value="${driver.id}">${escapeHtml(driver.full_name)}</option>`
        ),
    ].join("");
    if (state.drivers.some((driver) => String(driver.id) === tripDriverValue && driver.status === "Active")) {
        tripDriverSelect.value = tripDriverValue;
    }
    document.querySelector("#save-purchase").disabled = state.vehicles.length === 0;
    document.querySelector("#save-trip").disabled = state.vehicles.length === 0;
}

function renderVehicles() {
    const tableBody = document.querySelector("#vehicle-list");
    if (!state.vehicles.length) {
        renderEmptyTable("#vehicle-list", 6, "No vehicles registered yet. Add one using the form.");
        return;
    }

    tableBody.innerHTML = state.vehicles.map((vehicle) => `
        <tr>
            <td><span class="table-primary">${escapeHtml(vehicle.registration)}</span></td>
            <td>${escapeHtml(`${vehicle.make} ${vehicle.model}`)}${vehicle.manufacturing_year
                ? `<span class="table-secondary">${vehicle.manufacturing_year}</span>`
                : ""}</td>
            <td>${escapeHtml(vehicle.fuel_type)}</td>
            <td>${escapeHtml(vehicle.assigned_driver || "Unassigned")}</td>
            <td>${escapeHtml(vehicle.status)}</td>
            <td class="row-actions">
                <button class="button button-secondary button-small" type="button" data-vehicle-edit="${vehicle.id}">Edit</button>
                <button class="button button-danger button-small" type="button" data-vehicle-delete="${vehicle.id}">Remove</button>
            </td>
        </tr>
    `).join("");
}

async function loadVehicles() {
    state.vehicles = await apiRequest("/api/vehicles");
    renderVehicleOptions();
    renderVehicles();
    renderDrivers();
}

function renderDrivers() {
    const tableBody = document.querySelector("#driver-list");
    if (!state.drivers.length) {
        renderEmptyTable("#driver-list", 5, "No drivers yet. Add a driver to assign them to vehicles and trips.");
        return;
    }
    const vehicleCounts = new Map();
    state.vehicles.forEach((vehicle) => {
        if (vehicle.assigned_driver_id) {
            vehicleCounts.set(
                vehicle.assigned_driver_id,
                (vehicleCounts.get(vehicle.assigned_driver_id) || 0) + 1
            );
        }
    });
    tableBody.innerHTML = state.drivers.map((driver) => `
        <tr>
            <td>
                <span class="table-primary">${escapeHtml(driver.full_name)}</span>
                <span class="table-secondary">${vehicleCounts.get(driver.id) || 0} assigned vehicle(s)</span>
            </td>
            <td>${escapeHtml([driver.email, driver.phone].filter(Boolean).join(" · ") || "—")}</td>
            <td>${escapeHtml(driver.license_number || "—")}</td>
            <td>${escapeHtml(driver.status)}</td>
            <td class="row-actions">
                <button class="button button-secondary button-small" type="button" data-driver-edit="${driver.id}">Edit</button>
                <button class="button button-danger button-small" type="button" data-driver-delete="${driver.id}">Remove</button>
            </td>
        </tr>
    `).join("");
}

function renderTrips() {
    const tableBody = document.querySelector("#trip-list");
    if (!state.trips.length) {
        renderEmptyTable("#trip-list", 6, "No trips recorded yet.");
        return;
    }
    const vehicleById = new Map(state.vehicles.map((vehicle) => [vehicle.id, vehicle]));
    tableBody.innerHTML = state.trips.map((trip) => {
        const vehicle = vehicleById.get(trip.vehicle_id);
        return `
            <tr>
                <td>${escapeHtml(formatDate(trip.started_at))}</td>
                <td>
                    <span class="table-primary">${escapeHtml(vehicle?.registration || "Vehicle unavailable")}</span>
                    <span class="table-secondary">${escapeHtml(trip.driver_name || "No driver assigned")}</span>
                </td>
                <td>${escapeHtml(trip.origin)} → ${escapeHtml(trip.destination)}</td>
                <td class="numeric">${displayNumber(trip.distance_km)} km</td>
                <td>${escapeHtml(trip.purpose || "—")}</td>
                <td class="row-actions">
                    <button class="button button-danger button-small" type="button" data-trip-delete="${trip.id}">Remove</button>
                </td>
            </tr>
        `;
    }).join("");
}

async function loadDrivers() {
    state.drivers = await apiRequest("/api/drivers");
    renderVehicleOptions();
    renderDrivers();
}

async function loadTrips() {
    state.trips = await apiRequest("/api/trips?days=365&limit=200");
    renderTrips();
}

async function loadAnalytics() {
    const errorElement = document.querySelector("#analytics-error");
    errorElement.hidden = true;
    const days = document.querySelector("#analytics-period-filter").value;
    try {
        const dashboard = await apiRequest(`/api/dashboard?days=${days}`);
        const metrics = dashboard.metrics;
        document.querySelector("#analytics-trip-total").textContent =
            wholeNumberFormat.format(metrics.trips);
        document.querySelector("#analytics-distance-total").textContent =
            `${displayNumber(metrics.trip_distance_km, wholeNumberFormat)} km travelled`;
        document.querySelector("#analytics-fuel-total").textContent =
            `${wholeNumberFormat.format(metrics.fuel_litres)} L`;
        document.querySelector("#analytics-spend-total").textContent =
            formatCurrency(metrics.fuel_expenditure);
        document.querySelector("#analytics-currency").textContent =
            `${dashboard.currency_code} · selected period`;
        document.querySelector("#analytics-summary").textContent =
            `Saved records · last ${dashboard.period_days} days`;
        renderBarChart("#analytics-fuel-chart", dashboard.monthly, "litres", "volume");
        renderBarChart(
            "#analytics-trips-chart",
            dashboard.monthly_trip_distance,
            "distance_km",
            "distance"
        );
    } catch (error) {
        errorElement.textContent = `Analytics could not be loaded: ${error.message}`;
        errorElement.hidden = false;
        document.querySelector("#analytics-summary").textContent = "Unable to load records";
    }
}

async function loadDashboard() {
    const errorElement = document.querySelector("#dashboard-error");
    errorElement.hidden = true;
    document.querySelector("#filter-note").textContent = "Loading saved records…";
    const query = new URLSearchParams({
        days: document.querySelector("#period-filter").value,
    });
    const vehicleId = document.querySelector("#vehicle-filter").value;
    if (vehicleId && vehicleId !== "all") {
        query.set("vehicle_id", vehicleId);
    }

    try {
        const dashboard = await apiRequest(`/api/dashboard?${query.toString()}`);
        renderDashboard(dashboard);
    } catch (error) {
        errorElement.textContent = `Dashboard could not be loaded: ${error.message}`;
        errorElement.hidden = false;
        document.querySelector("#filter-note").textContent = "Unable to load records";
    }
}

async function loadPurchaseHistory() {
    const tableBody = document.querySelector("#purchase-history");
    try {
        const [purchases, vehicles] = await Promise.all([
            apiRequest("/api/fuel-purchases?days=3650&limit=100"),
            apiRequest("/api/vehicles"),
        ]);
        const vehicleById = new Map(vehicles.map((vehicle) => [vehicle.id, vehicle]));
        if (!purchases.length) {
            renderEmptyTable("#purchase-history", 6, "No fuel purchases saved yet.");
            return;
        }

        tableBody.innerHTML = purchases.map((purchase) => {
            const vehicle = vehicleById.get(purchase.vehicle_id);
            const efficiency = purchase.km_per_litre === null
                ? "—"
                : `${displayNumber(purchase.km_per_litre)} km/L`;
            return `
                <tr>
                    <td>${escapeHtml(formatDate(purchase.purchased_at))}</td>
                    <td>${escapeHtml(vehicle ? vehicle.registration : "Vehicle unavailable")}</td>
                    <td class="numeric">${displayNumber(purchase.litres)}</td>
                    <td class="numeric">${escapeHtml(formatCurrency(purchase.total_amount))}</td>
                    <td class="numeric">${displayNumber(purchase.odometer_km, wholeNumberFormat)} km</td>
                    <td class="numeric">${escapeHtml(efficiency)}</td>
                </tr>
            `;
        }).join("");
    } catch (error) {
        tableBody.innerHTML =
            `<tr><td class="empty-cell" colspan="6">${escapeHtml(`Purchase history unavailable: ${error.message}`)}</td></tr>`;
    }
}

async function refreshAfterVehicleSave() {
    await loadVehicles();
    await loadDashboard();
}

function localDateTimeValue() {
    const date = new Date();
    date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
    return date.toISOString().slice(0, 16);
}

function showView(name) {
    const views = ["dashboard", "vehicles", "drivers", "trips", "fuel", "analytics", "calculator"];
    const selected = views.includes(name) ? name : "dashboard";

    for (const view of views) {
        document.querySelector(`#${view}-view`).hidden = view !== selected;
    }

    const labels = {
        dashboard: "Overview",
        vehicles: "Vehicles",
        drivers: "Drivers",
        trips: "Trips",
        fuel: "Fuel records",
        analytics: "Analytics",
        calculator: "Fuel calculator",
    };
    document.querySelector("#breadcrumb").textContent = `Workspace / ${labels[selected]}`;
    document.title = `FuelIQ | ${labels[selected]}`;
    document.querySelectorAll("[data-view-link]").forEach((link) => {
        if (link.dataset.viewLink === selected) {
            link.setAttribute("aria-current", "page");
        } else {
            link.removeAttribute("aria-current");
        }
    });
}

document.querySelectorAll("[data-view-link]").forEach((link) => {
    link.addEventListener("click", (event) => {
        event.preventDefault();
        navigateToView(link.dataset.viewLink);
    });
});

window.addEventListener("popstate", () => {
    navigateToView(window.location.hash.slice(1), false);
});

function navigateToView(name, updateHistory = true) {
    showView(name);
    if (updateHistory) {
        window.history.pushState(null, "", `#${name}`);
    }
    const loaders = {
        dashboard: loadDashboard,
        vehicles: loadVehicles,
        drivers: loadDrivers,
        trips: loadTrips,
        analytics: loadAnalytics,
        fuel: loadPurchaseHistory,
    };
    const load = loaders[name];
    if (load) {
        load().catch((error) => {
            const errorElement = document.querySelector(`#${name}-error`);
            if (errorElement) {
                setMessage(`#${name}-error`, error.message);
            }
        });
    }
}

document.querySelector("#period-filter").addEventListener("change", loadDashboard);
document.querySelector("#vehicle-filter").addEventListener("change", loadDashboard);

function resetVehicleForm() {
    state.editingVehicleId = null;
    document.querySelector("#vehicle-form").reset();
    document.querySelector("#vehicle-form-heading").textContent = "Register vehicle";
    document.querySelector("#save-vehicle").textContent = "Save vehicle";
    document.querySelector("#cancel-vehicle-edit").hidden = true;
}

document.querySelector("#cancel-vehicle-edit").addEventListener("click", resetVehicleForm);

document.querySelector("#vehicle-list").addEventListener("click", async (event) => {
    const editButton = event.target.closest("[data-vehicle-edit]");
    if (editButton) {
        const vehicle = state.vehicles.find((item) => item.id === Number(editButton.dataset.vehicleEdit));
        if (!vehicle) {
            return;
        }
        state.editingVehicleId = vehicle.id;
        document.querySelector("#vehicle-registration").value = vehicle.registration;
        document.querySelector("#vehicle-make").value = vehicle.make;
        document.querySelector("#vehicle-model").value = vehicle.model;
        document.querySelector("#vehicle-year").value = vehicle.manufacturing_year || "";
        document.querySelector("#vehicle-fuel-type").value = vehicle.fuel_type;
        document.querySelector("#vehicle-driver").value = vehicle.assigned_driver_id || "";
        document.querySelector("#vehicle-status").value = vehicle.status;
        document.querySelector("#vehicle-form-heading").textContent = `Edit ${vehicle.registration}`;
        document.querySelector("#save-vehicle").textContent = "Update vehicle";
        document.querySelector("#cancel-vehicle-edit").hidden = false;
        document.querySelector("#vehicle-registration").focus();
        return;
    }

    const deleteButton = event.target.closest("[data-vehicle-delete]");
    if (!deleteButton) {
        return;
    }
    const vehicle = state.vehicles.find((item) => item.id === Number(deleteButton.dataset.vehicleDelete));
    if (!vehicle || !window.confirm(`Remove ${vehicle.registration}? Vehicles with saved fuel or trip history cannot be removed.`)) {
        return;
    }
    try {
        await apiRequest(`/api/vehicles/${vehicle.id}`, { method: "DELETE" });
        setMessage("#vehicles-error", "");
        await refreshAfterVehicleSave();
    } catch (error) {
        setMessage("#vehicles-error", error.message);
    }
});

document.querySelector("#vehicle-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const errorElement = document.querySelector("#vehicle-error-message");
    const successElement = document.querySelector("#vehicle-success");
    errorElement.textContent = "";
    successElement.textContent = "";
    const formData = new FormData(form);
    const year = formData.get("manufacturing_year");
    const payload = {
        registration: formData.get("registration"),
        make: formData.get("make"),
        model: formData.get("model"),
        manufacturing_year: year ? Number(year) : null,
        fuel_type: formData.get("fuel_type"),
        assigned_driver_id: formData.get("assigned_driver_id")
            ? Number(formData.get("assigned_driver_id"))
            : null,
        status: formData.get("status"),
    };
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;

    try {
        const editing = state.editingVehicleId !== null;
        const vehicle = await apiRequest(
            editing ? `/api/vehicles/${state.editingVehicleId}` : "/api/vehicles",
            {
            method: editing ? "PUT" : "POST",
            body: JSON.stringify(payload),
        });
        resetVehicleForm();
        successElement.textContent = `${vehicle.registration} ${editing ? "updated" : "saved"}.`;
        await refreshAfterVehicleSave();
    } catch (error) {
        errorElement.textContent = error.message;
    } finally {
        button.disabled = false;
    }
});

function resetDriverForm() {
    state.editingDriverId = null;
    document.querySelector("#driver-form").reset();
    document.querySelector("#driver-form-heading").textContent = "Add driver";
    document.querySelector("#save-driver").textContent = "Save driver";
    document.querySelector("#cancel-driver-edit").hidden = true;
}

document.querySelector("#cancel-driver-edit").addEventListener("click", resetDriverForm);

document.querySelector("#driver-list").addEventListener("click", async (event) => {
    const editButton = event.target.closest("[data-driver-edit]");
    if (editButton) {
        const driver = state.drivers.find((item) => item.id === Number(editButton.dataset.driverEdit));
        if (!driver) {
            return;
        }
        state.editingDriverId = driver.id;
        document.querySelector("#driver-name").value = driver.full_name;
        document.querySelector("#driver-email").value = driver.email || "";
        document.querySelector("#driver-phone").value = driver.phone || "";
        document.querySelector("#driver-license").value = driver.license_number || "";
        document.querySelector("#driver-status").value = driver.status;
        document.querySelector("#driver-form-heading").textContent = `Edit ${driver.full_name}`;
        document.querySelector("#save-driver").textContent = "Update driver";
        document.querySelector("#cancel-driver-edit").hidden = false;
        document.querySelector("#driver-name").focus();
        return;
    }

    const deleteButton = event.target.closest("[data-driver-delete]");
    if (!deleteButton) {
        return;
    }
    const driver = state.drivers.find((item) => item.id === Number(deleteButton.dataset.driverDelete));
    if (!driver || !window.confirm(`Remove ${driver.full_name}? Saved trip and fuel records will remain.`)) {
        return;
    }
    try {
        await apiRequest(`/api/drivers/${driver.id}`, { method: "DELETE" });
        await loadDrivers();
        await loadVehicles();
        await loadDashboard();
        setMessage("#drivers-error", "");
    } catch (error) {
        setMessage("#drivers-error", error.message);
    }
});

document.querySelector("#driver-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const errorElement = document.querySelector("#driver-error-message");
    const successElement = document.querySelector("#driver-success");
    errorElement.textContent = "";
    successElement.textContent = "";
    const data = new FormData(form);
    const payload = {
        full_name: data.get("full_name"),
        email: data.get("email") || null,
        phone: data.get("phone") || null,
        license_number: data.get("license_number") || null,
        status: data.get("status"),
    };
    const button = document.querySelector("#save-driver");
    const editing = state.editingDriverId !== null;
    button.disabled = true;
    try {
        const driver = await apiRequest(
            editing ? `/api/drivers/${state.editingDriverId}` : "/api/drivers",
            { method: editing ? "PUT" : "POST", body: JSON.stringify(payload) }
        );
        resetDriverForm();
        successElement.textContent = `${driver.full_name} ${editing ? "updated" : "saved"}.`;
        await loadDrivers();
        await loadVehicles();
        await loadDashboard();
    } catch (error) {
        errorElement.textContent = error.message;
    } finally {
        button.disabled = false;
    }
});

document.querySelector("#trip-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const errorElement = document.querySelector("#trip-error-message");
    const successElement = document.querySelector("#trip-success");
    errorElement.textContent = "";
    successElement.textContent = "";
    const data = new FormData(form);
    const payload = {
        vehicle_id: Number(data.get("vehicle_id")),
        driver_id: data.get("driver_id") ? Number(data.get("driver_id")) : null,
        started_at: data.get("started_at"),
        origin: data.get("origin"),
        destination: data.get("destination"),
        distance_km: data.get("distance_km"),
        purpose: data.get("purpose") || null,
    };
    const button = document.querySelector("#save-trip");
    button.disabled = true;
    try {
        const trip = await apiRequest("/api/trips", {
            method: "POST",
            body: JSON.stringify(payload),
        });
        form.reset();
        document.querySelector("#trip-started-at").value = localDateTimeValue();
        successElement.textContent =
            `${displayNumber(trip.distance_km)} km trip from ${trip.origin} to ${trip.destination} saved.`;
        await Promise.all([loadTrips(), loadDashboard(), loadAnalytics()]);
    } catch (error) {
        errorElement.textContent = error.message;
    } finally {
        button.disabled = state.vehicles.length === 0;
    }
});

document.querySelector("#trip-list").addEventListener("click", async (event) => {
    const button = event.target.closest("[data-trip-delete]");
    if (!button) {
        return;
    }
    const trip = state.trips.find((item) => item.id === Number(button.dataset.tripDelete));
    if (!trip || !window.confirm("Remove this trip record?")) {
        return;
    }
    try {
        await apiRequest(`/api/trips/${trip.id}`, { method: "DELETE" });
        await Promise.all([loadTrips(), loadDashboard(), loadAnalytics()]);
    } catch (error) {
        setMessage("#trips-error", error.message);
    }
});

document.querySelector("#analytics-period-filter").addEventListener("change", loadAnalytics);

document.querySelector("#purchase-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const errorElement = document.querySelector("#purchase-error-message");
    const successElement = document.querySelector("#purchase-success");
    errorElement.textContent = "";
    successElement.textContent = "";
    const formData = new FormData(form);
    const payload = {
        vehicle_id: Number(formData.get("vehicle_id")),
        driver_id: formData.get("driver_id") ? Number(formData.get("driver_id")) : null,
        purchased_at: formData.get("purchased_at"),
        litres: formData.get("litres"),
        unit_price: formData.get("unit_price"),
        odometer_km: formData.get("odometer_km"),
        station: formData.get("station") || null,
        driver_name: formData.get("driver_name") || null,
        is_full_tank: formData.has("is_full_tank"),
    };
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;

    try {
        const purchase = await apiRequest("/api/fuel-purchases", {
            method: "POST",
            body: JSON.stringify(payload),
        });
        form.reset();
        document.querySelector("#purchase-date").value = localDateTimeValue();
        successElement.textContent = `Purchase saved. Total: ${formatCurrency(purchase.total_amount)}.`;
        await Promise.all([loadDashboard(), loadPurchaseHistory(), loadAnalytics()]);
    } catch (error) {
        errorElement.textContent = error.message;
    } finally {
        button.disabled = state.vehicles.length === 0;
    }
});

const calculatorForm = document.querySelector("#fuel-form");
const calculatorUnits = document.querySelector("#units");
const distanceInput = document.querySelector("#distance");
const fuelInput = document.querySelector("#fuel");
const priceInput = document.querySelector("#price");
const calculatorError = document.querySelector("#calculator-error");

function updateCalculatorUnits() {
    const isMetric = calculatorUnits.value === "metric";
    document.querySelector("#distance-unit").textContent = isMetric ? "km" : "mi";
    document.querySelector("#fuel-unit").textContent = isMetric ? "L" : "US gal";
    document.querySelector("#price-unit").textContent = isMetric ? "litre" : "US gallon";
    document.querySelector("#primary-label").textContent = isMetric ? "Fuel consumption" : "Fuel economy";
    document.querySelector("#secondary-label").textContent = isMetric ? "Fuel efficiency" : "Metric equivalent";
    document.querySelector("#primary-unit").textContent = isMetric ? "L/100 km" : "US mpg";
    document.querySelector("#secondary-unit").textContent = isMetric ? "km/L" : "L/100 km";
    document.querySelector("#calculator-note").textContent = isMetric
        ? "Consumption is shown in litres per 100 kilometres, with kilometres per litre as a reference."
        : "Economy is shown in US miles per gallon, with its equivalent in litres per 100 kilometres.";
    distanceInput.placeholder = isMetric ? "e.g. 420" : "e.g. 260";
    fuelInput.placeholder = isMetric ? "e.g. 35" : "e.g. 9";
}

function clearCalculatorResults() {
    document.querySelector("#primary-number").textContent = "—";
    document.querySelector("#secondary-number").textContent = "—";
    document.querySelector("#cost-result").textContent = "—";
}

calculatorUnits.addEventListener("change", () => {
    distanceInput.value = "";
    fuelInput.value = "";
    priceInput.value = "";
    calculatorError.textContent = "";
    clearCalculatorResults();
    updateCalculatorUnits();
});

calculatorForm.addEventListener("input", () => {
    calculatorError.textContent = "";
});

calculatorForm.addEventListener("submit", (event) => {
    event.preventDefault();
    calculatorError.textContent = "";
    if (!calculatorForm.reportValidity()) {
        return;
    }

    const distance = Number(distanceInput.value);
    const fuel = Number(fuelInput.value);
    const priceValue = priceInput.value.trim();
    const price = priceValue === "" ? null : Number(priceValue);
    if (!Number.isFinite(distance) || distance <= 0 ||
        !Number.isFinite(fuel) || fuel <= 0 ||
        (price !== null && (!Number.isFinite(price) || price < 0))) {
        calculatorError.textContent = "Enter a positive distance and fuel amount, and a valid non-negative price.";
        return;
    }

    const isMetric = calculatorUnits.value === "metric";
    const primary = isMetric ? (fuel / distance) * 100 : distance / fuel;
    const secondary = isMetric
        ? distance / fuel
        : (fuel * 3.785411784 / (distance * 1.609344)) * 100;
    document.querySelector("#primary-number").textContent = localNumberFormat.format(primary);
    document.querySelector("#secondary-number").textContent = localNumberFormat.format(secondary);
    document.querySelector("#cost-result").textContent = price === null
        ? "Enter a price to estimate cost"
        : localNumberFormat.format(fuel * price);
});

calculatorForm.addEventListener("reset", () => {
    calculatorError.textContent = "";
    clearCalculatorResults();
    window.setTimeout(updateCalculatorUnits, 0);
});

const authScreen = document.querySelector("#auth-screen");
const appShell = document.querySelector("#app-shell");
const signupForm = document.querySelector("#signup-form");
const loginForm = document.querySelector("#login-form");
const authError = document.querySelector("#auth-error");
let googleClientId = null;
let googleScriptPromise = null;

function setAuthMode(mode) {
    const signingUp = mode === "signup";
    signupForm.hidden = !signingUp;
    loginForm.hidden = signingUp;
    document.querySelector("#auth-kicker").textContent = signingUp ? "GET STARTED" : "WELCOME BACK";
    document.querySelector("#auth-title").textContent =
        signingUp ? "Create your workspace" : "Sign in to FuelIQ";
    document.querySelector("#auth-description").textContent = signingUp
        ? "Start with a clearer picture of your fleet."
        : "Pick up where your fleet left off.";
    document.querySelector("#auth-switch-copy").textContent =
        signingUp ? "Already have an account?" : "New to FuelIQ?";
    document.querySelector("#auth-switch").textContent = signingUp ? "Sign in" : "Create an account";
    authError.textContent = "";
    signupForm.reset();
    loginForm.reset();
}

document.querySelector("#auth-switch").addEventListener("click", () => {
    setAuthMode(signupForm.hidden ? "signup" : "login");
});

async function openWorkspace(user) {
    state.user = user;
    authScreen.hidden = true;
    appShell.hidden = false;
    document.querySelector("#sidebar-user-name").textContent = user.company_name;
    showView(window.location.hash.slice(1));
    if (state.refreshTimer !== null) {
        window.clearInterval(state.refreshTimer);
    }
    state.refreshTimer = window.setInterval(() => {
        if (!appShell.hidden) {
            loadDashboard();
            if (!document.querySelector("#analytics-view").hidden) {
                loadAnalytics();
            }
        }
    }, 30000);
    try {
        await initializeWorkspace();
    } catch (error) {
        setApiStatus("Workspace unavailable", "offline");
        setMessage("#dashboard-error", `FuelIQ could not connect to its backend: ${error.message}`);
    }
}

async function submitAuthForm(event, mode) {
    event.preventDefault();
    authError.textContent = "";
    const form = event.currentTarget;
    const button = form.querySelector('button[type="submit"]');
    const label = button.textContent;
    button.disabled = true;
    button.textContent = mode === "signup" ? "Creating workspace…" : "Signing in…";

    try {
        const values = Object.fromEntries(new FormData(form));
        const payload = mode === "signup"
            ? {
                full_name: values.full_name,
                company_name: values.company_name,
                email: values.email,
                password: values.password,
            }
            : { email: values.email, password: values.password };
        const user = await apiRequest(`/api/auth/${mode}`, {
            method: "POST",
            body: JSON.stringify(payload),
        });
        await openWorkspace(user);
    } catch (error) {
        authError.textContent = error.message;
    } finally {
        button.disabled = false;
        button.textContent = label;
    }
}

signupForm.addEventListener("submit", (event) => submitAuthForm(event, "signup"));
loginForm.addEventListener("submit", (event) => submitAuthForm(event, "login"));

async function loadGoogleIdentityScript() {
    if (window.google?.accounts?.id) {
        return;
    }
    if (!googleScriptPromise) {
        googleScriptPromise = new Promise((resolve, reject) => {
            const script = document.createElement("script");
            script.src = "https://accounts.google.com/gsi/client";
            script.async = true;
            script.onload = resolve;
            script.onerror = () => reject(new Error("Google sign-in could not be loaded."));
            document.head.append(script);
        });
    }
    await googleScriptPromise;
}

async function configureGoogleSignIn(config) {
    googleClientId = config.google_client_id;
    const fallback = document.querySelector("#google-unavailable");
    if (!config.google_enabled || !googleClientId) {
        fallback.querySelector("span:last-child").textContent = "Google sign-in setup required";
        fallback.hidden = false;
        return;
    }

    try {
        await loadGoogleIdentityScript();
        fallback.hidden = true;
        window.google.accounts.id.initialize({
            client_id: googleClientId,
            callback: async ({ credential }) => {
                authError.textContent = "";
                try {
                    const user = await apiRequest("/api/auth/google", {
                        method: "POST",
                        body: JSON.stringify({ credential }),
                    });
                    await openWorkspace(user);
                } catch (error) {
                    authError.textContent = error.message;
                }
            },
        });
        window.google.accounts.id.renderButton(document.querySelector("#google-button"), {
            type: "standard",
            theme: "outline",
            size: "large",
            shape: "rectangular",
            text: "continue_with",
            logo_alignment: "left",
            width: Math.min(390, document.querySelector("#google-button").clientWidth),
        });
    } catch (error) {
        fallback.querySelector("span:last-child").textContent = error.message;
        fallback.hidden = false;
    }
}

document.querySelector("#signout-button").addEventListener("click", async () => {
    try {
        await apiRequest("/api/auth/logout", { method: "POST" });
        if (state.refreshTimer !== null) {
            window.clearInterval(state.refreshTimer);
            state.refreshTimer = null;
        }
        state.user = null;
        state.vehicles = [];
        state.drivers = [];
        appShell.hidden = true;
        authScreen.hidden = false;
        setAuthMode("login");
    } catch (error) {
        setMessage("#dashboard-error", `Sign out failed: ${error.message}`);
    }
});

async function initializeWorkspace() {
    updateCalculatorUnits();
    document.querySelector("#purchase-date").value = localDateTimeValue();
    document.querySelector("#trip-started-at").value = localDateTimeValue();
    setApiStatus("Connecting to local database…", "connecting");

    try {
        const [health, company] = await Promise.all([
            apiRequest("/api/health"),
            apiRequest("/api/company"),
        ]);
        state.company = company;
        state.currencyFormat = new Intl.NumberFormat("en-UG", {
            style: "currency",
            currency: company.currency_code,
            maximumFractionDigits: 0,
        });
        state.compactCurrencyFormat = new Intl.NumberFormat("en-UG", {
            style: "currency",
            currency: company.currency_code,
            notation: "compact",
            maximumFractionDigits: 1,
        });
        dateFormat = new Intl.DateTimeFormat("en-UG", {
            dateStyle: "medium",
            timeStyle: "short",
            timeZone: company.timezone,
        });
        document.querySelector("#purchase-currency").textContent = company.currency_code;
        document.querySelector("#fuel-currency-note").textContent =
            `Prices are recorded in ${company.currency_code}. Company timezone: ${company.timezone}.`;
        document.querySelector("#activity-currency").textContent = company.currency_code;
        setApiStatus(`${company.country_code} · ${company.currency_code} · database connected`, "online");

        await loadDrivers();
        await loadVehicles();
        await Promise.all([loadDashboard(), loadPurchaseHistory()]);
        const selectedView = window.location.hash.slice(1);
        if (selectedView === "trips") {
            await loadTrips();
        } else if (selectedView === "analytics") {
            await loadAnalytics();
        }
        if (health.database !== "connected") {
            setApiStatus("Database status requires attention", "offline");
        }
    } catch (error) {
        setApiStatus("Local API unavailable", "offline");
        setMessage("#dashboard-error", `FuelIQ could not connect to its backend: ${error.message}`);
        document.querySelector("#filter-note").textContent = "No database connection";
        renderEmptyTable("#vehicle-list", 5, "Could not load vehicles. Check the API connection.");
        renderEmptyTable("#purchase-history", 6, "Could not load purchases. Check the API connection.");
        throw error;
    }
}

async function initialize() {
    updateCalculatorUnits();
    try {
        const [health, config] = await Promise.all([
            apiRequest("/api/health"),
            apiRequest("/api/auth/config"),
        ]);
        await configureGoogleSignIn(config);
        const user = await apiRequest("/api/auth/me");
        if (!user) {
            authScreen.hidden = false;
            appShell.hidden = true;
            return;
        }
        await openWorkspace(user);
        if (health.database !== "connected") {
            setApiStatus("Database status requires attention", "offline");
        }
    } catch (error) {
        authScreen.hidden = false;
        appShell.hidden = true;
        authError.textContent = `FuelIQ could not connect to its backend: ${error.message}`;
    }
}

initialize();
