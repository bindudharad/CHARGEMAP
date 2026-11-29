"""BESCOM / operator public data helper and explicit public-utilization unavailability marker."""

from __future__ import annotations

from typing import Any


def get_public_utilization_status() -> dict[str, Any]:
    """
    Explicit Part 6.5 safeguard: NEVER fabricate charging sessions, kWh energy delivered,
    or charger utilization percentages when public operator telemetry is unavailable.
    """
    return {
        "availability_status": "NOT_AVAILABLE_PUBLICLY",
        "observed_energy_kwh": None,
        "observed_session_count": None,
        "charger_utilization_pct": None,
        "nodal_agency": "Bengaluru Electricity Supply Company Limited (BESCOM) — confirmed via BEE State Nodal Agency register & Karnataka Clean Mobility Policy 2025–2030",
        "reason": (
            "BESCOM EV Mitra live portal / app session logs and kWh energy aggregates are not openly published "
            "as public downloadable time series without operator/utility authorization. "
            "Use DATA_REQUEST_BESCOM.md to request anonymized monthly aggregates."
        ),
    }


def get_electricity_grid_feasibility_status() -> dict[str, Any]:
    """
    Explicit Part 10 safeguard: candidate feeder/transformer feasibility must remain UNKNOWN
    until authorized BESCOM distribution utility records are supplied.
    """
    return {
        "availability_status": "UNAVAILABLE",
        "grid_feasibility": "UNKNOWN",
        "local_discom": "BESCOM (Tumakuru O&M Division / Karnataka State EV Nodal Agency)",
        "reason": (
            "Authorized distribution transformer loading, 11 kV/33 kV feeder headroom, and substation capacity records "
            "for Tumakuru are not publicly published. Proximity to mapped roads or power features is never used to infer capacity."
        ),
    }
