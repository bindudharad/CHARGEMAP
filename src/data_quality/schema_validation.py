"""Strict canonical schema validators for EV registrations, charging stations, and grid layers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

import numpy as np
import pandas as pd

from src.data_quality.source_validation import validate_no_pii

EV_REGISTRATION_REQUIRED_COLS: tuple[str, ...] = (
    "record_id",
    "source_id",
    "reporting_authority",
    "state",
    "rto_office",
    "administrative_level",
    "vehicle_category",
    "fuel_type",
    "ev_type",
    "year",
    "period_type",
    "registration_count",
    "count_definition",
    "source_published_date",
    "observation_as_of",
    "retrieved_at",
    "license",
    "provenance",
    "quality_status",
)

ALLOWED_COUNT_DEFINITIONS: tuple[str, ...] = (
    "registration_flow",
    "active_vehicle_stock",
    "all_vehicle_flow",
    "aggregate_state_snapshot",
)

STATION_INVENTORY_REQUIRED_COLS: tuple[str, ...] = (
    "station_id",
    "canonical_site_id",
    "station_name",
    "operator_name",
    "latitude",
    "longitude",
    "source_id",
    "station_access_type",
    "station_operational_status",
    "charger_type",
    "charger_power_kw",
    "charging_point_count",
    "source_updated_at",
    "last_verified_at",
    "coordinate_accuracy",
    "verification_method",
    "data_provenance",
    "license",
    "quality_status",
)

ALLOWED_ACCESS_TYPES: tuple[str, ...] = ("public", "semi_public", "private", "fleet_only", "unknown")

ALLOWED_OPERATIONAL_STATUSES: tuple[str, ...] = (
    "verified_operational",
    "listed_status_unknown",
    "reported_non_operational",
    "planned",
    "under_construction",
    "temporarily_unavailable",
    "permanently_closed",
    "duplicate",
    "excluded",
)


@dataclass
class SchemaValidationReport:
    """Result of strict canonical dataset schema validation."""

    dataset_name: str
    passed: bool
    row_count: int
    missing_columns: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def validate_ev_registration_schema(df: pd.DataFrame) -> SchemaValidationReport:
    """Validate canonical `ev_registration_observations` table."""
    if df is None:
        return SchemaValidationReport("ev_registration_observations", False, 0, errors=["DataFrame is None."])
    validate_no_pii(df, "ev_registration_observations")

    missing = [c for c in EV_REGISTRATION_REQUIRED_COLS if c not in df.columns]
    errors: list[str] = []
    warnings: list[str] = []
    if missing:
        errors.append(f"Missing required column(s): {missing}")

    if not missing and len(df) > 0:
        if df["record_id"].duplicated().any():
            errors.append("Duplicate record_id values found in ev_registration_observations.")
        counts = pd.to_numeric(df["registration_count"], errors="coerce")
        if counts.isna().any() or (counts < 0).any():
            errors.append("registration_count must be numeric and non-negative.")
        bad_defs = set(df["count_definition"].astype(str)) - set(ALLOWED_COUNT_DEFINITIONS)
        if bad_defs:
            errors.append(f"Unsupported count_definition value(s): {sorted(bad_defs)}.")
        # Distinguish BEV vs Hybrid check
        if ((df["fuel_type"].astype(str).str.contains("hybrid", case=False)) & (df["ev_type"].astype(str).str.upper() == "BEV")).any():
            errors.append("Hybrid vehicle rows incorrectly classified as pure BEV in ev_type.")

    return SchemaValidationReport(
        dataset_name="ev_registration_observations",
        passed=len(errors) == 0,
        row_count=int(len(df)),
        missing_columns=missing,
        errors=errors,
        warnings=warnings,
    )


def validate_station_inventory_schema(df: pd.DataFrame) -> SchemaValidationReport:
    """Validate canonical `charging_station_inventory` table without allowing invented fields."""
    if df is None:
        return SchemaValidationReport("charging_station_inventory", False, 0, errors=["DataFrame is None."])
    validate_no_pii(df, "charging_station_inventory")

    missing = [c for c in STATION_INVENTORY_REQUIRED_COLS if c not in df.columns]
    errors: list[str] = []
    warnings: list[str] = []
    if missing:
        errors.append(f"Missing required column(s): {missing}")

    if not missing and len(df) > 0:
        if df["station_id"].duplicated().any():
            errors.append("Duplicate station_id values found.")
        bad_acc = set(df["station_access_type"].astype(str)) - set(ALLOWED_ACCESS_TYPES)
        if bad_acc:
            errors.append(f"Invalid station_access_type value(s): {sorted(bad_acc)}.")
        bad_st = set(df["station_operational_status"].astype(str)) - set(ALLOWED_OPERATIONAL_STATUSES)
        if bad_st:
            errors.append(f"Invalid station_operational_status value(s): {sorted(bad_st)}.")

    return SchemaValidationReport(
        dataset_name="charging_station_inventory",
        passed=len(errors) == 0,
        row_count=int(len(df)),
        missing_columns=missing,
        errors=errors,
        warnings=warnings,
    )
