"""Reusable dataset schema, coordinate, containment, and provenance validators."""

from __future__ import annotations

from dataclasses import dataclass, field

import geopandas as gpd
import pandas as pd
from shapely.geometry import Point

from src.demand.demand_generator import FEATURE_COLUMNS
from src.geospatial.spatial_helpers import ensure_crs
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED, SYNTHETIC_DATA_ORIGIN

REQUIRED_DEMAND_COLUMNS = (
    "cell_id",
    "latitude",
    "longitude",
    "zone_type",
    *FEATURE_COLUMNS,
    "demand_score",
    "demand_category",
    "data_origin",
    "scenario_id",
    "random_seed",
)

REQUIRED_STATION_COLUMNS = (
    "station_id",
    "station_name",
    "latitude",
    "longitude",
    "charger_type",
    "power_kw",
    "operator",
    "operational_status",
    "associated_cell_id",
    "record_type",
    "data_origin",
    "scenario_id",
    "random_seed",
)

REQUIRED_CANDIDATE_COLUMNS = (
    "candidate_id",
    "latitude",
    "longitude",
    "associated_cell_id",
    "site_type",
    "nearby_demand_score",
    "nearest_station_distance",
    "nearest_road_distance_m",
    "land_feasibility",
    "grid_feasibility",
    "candidate_generation_method",
    "data_origin",
    "scenario_id",
    "random_seed",
)


class DataValidationError(ValueError):
    """Raised when generated or uploaded tabular/spatial datasets fail validation."""


@dataclass
class ValidationReport:
    """Structured report of all dataset validation checks."""

    is_valid: bool
    checks_passed: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _check_coords_and_containment(
    df: pd.DataFrame,
    id_col: str,
    boundary_proj: gpd.GeoDataFrame,
    dataset_name: str,
    errors: list[str],
) -> None:
    lats = pd.to_numeric(df["latitude"], errors="coerce")
    lons = pd.to_numeric(df["longitude"], errors="coerce")
    if lats.isna().any() or lons.isna().any():
        errors.append(f"{dataset_name}: non-numeric or missing latitude/longitude detected.")
        return
    if not (lats.between(-90.0, 90.0).all() and lons.between(-180.0, 180.0).all()):
        errors.append(f"{dataset_name}: coordinates out of valid WGS84 lat/lon range.")
        return

    pts_proj = gpd.GeoSeries(
        [Point(lon, lat) for lon, lat in zip(lons, lats)],
        crs=CRS_GEOGRAPHIC,
    ).to_crs(CRS_PROJECTED)
    study_poly = boundary_proj.geometry.union_all().buffer(0.5)
    outside = [
        str(df.iloc[i][id_col]) for i, pt in enumerate(pts_proj) if not study_poly.covers(pt)
    ]
    if outside:
        errors.append(
            f"{dataset_name}: {len(outside)} point(s) fall outside the study boundary "
            f"(e.g., {outside[:5]})."
        )


def validate_synthetic_scenario(
    demand_df: pd.DataFrame,
    stations_df: pd.DataFrame,
    candidates_df: pd.DataFrame,
    grid_gdf: gpd.GeoDataFrame,
    boundary_gdf: gpd.GeoDataFrame,
    expected_seed: int | None = None,
) -> ValidationReport:
    """Validate all Milestone 3 synthetic datasets against schema, ranges, containment, and grid refs."""
    errors: list[str] = []
    warnings: list[str] = []
    checks: list[str] = []

    if grid_gdf is None or len(grid_gdf) == 0:
        raise DataValidationError("Grid GeoDataFrame is required for dataset validation.")
    if boundary_gdf is None or len(boundary_gdf) == 0:
        raise DataValidationError("Study-area boundary GeoDataFrame is required for validation.")

    boundary_proj = ensure_crs(boundary_gdf, CRS_PROJECTED)
    valid_cell_ids = set(grid_gdf["cell_id"].astype(str))

    # 1. Demand table checks
    missing_d_cols = [c for c in REQUIRED_DEMAND_COLUMNS if c not in demand_df.columns]
    if missing_d_cols:
        errors.append(f"ev_demand: missing required columns {missing_d_cols}.")
    else:
        checks.append("ev_demand required columns present")
        if not demand_df["cell_id"].astype(str).is_unique:
            errors.append("ev_demand: duplicate cell_id values found.")
        if set(demand_df["cell_id"].astype(str)) != valid_cell_ids:
            errors.append("ev_demand: cell_id set does not match grid_gdf cell_id set.")
        else:
            checks.append("ev_demand 1:1 grid cell alignment verified")
        if demand_df.isna().any().any():
            errors.append("ev_demand: contains missing/NaN values.")
        for col in (*FEATURE_COLUMNS, "demand_score"):
            vals = pd.to_numeric(demand_df[col], errors="coerce")
            if vals.isna().any() or not vals.between(0.0, 100.0).all():
                errors.append(f"ev_demand: column '{col}' must be numeric in [0, 100].")
        if not (demand_df["data_origin"] == SYNTHETIC_DATA_ORIGIN).all():
            errors.append("ev_demand: data_origin must be 'SYNTHETIC' for every record.")
        if expected_seed is not None and not (demand_df["random_seed"].astype(int) == int(expected_seed)).all():
            errors.append("ev_demand: random_seed mismatch.")
        _check_coords_and_containment(demand_df, "cell_id", boundary_proj, "ev_demand", errors)
        checks.append("ev_demand feature ranges, provenance & containment checked")

    # 2. Charging stations checks
    missing_s_cols = [c for c in REQUIRED_STATION_COLUMNS if c not in stations_df.columns]
    if missing_s_cols:
        errors.append(f"charging_stations: missing required columns {missing_s_cols}.")
    else:
        checks.append("charging_stations required columns present")
        if len(stations_df) == 0:
            errors.append("charging_stations: dataset is empty.")
        if not stations_df["station_id"].astype(str).is_unique:
            errors.append("charging_stations: duplicate station_id values found.")
        if stations_df.isna().any().any():
            errors.append("charging_stations: contains missing/NaN values.")
        if not set(stations_df["associated_cell_id"].astype(str)).issubset(valid_cell_ids):
            errors.append("charging_stations: associated_cell_id references unknown grid cell(s).")
        pkw = pd.to_numeric(stations_df["power_kw"], errors="coerce")
        if pkw.isna().any() or not (pkw > 0.0).all():
            errors.append("charging_stations: power_kw must be strictly positive.")
        if not (stations_df["data_origin"] == SYNTHETIC_DATA_ORIGIN).all():
            errors.append("charging_stations: data_origin must be 'SYNTHETIC'.")
        if not stations_df["operator"].astype(str).str.contains("SYNTHETIC", case=False).all():
            errors.append("charging_stations: operator names must explicitly denote SYNTHETIC demo.")
        if expected_seed is not None and not (stations_df["random_seed"].astype(int) == int(expected_seed)).all():
            errors.append("charging_stations: random_seed mismatch.")
        _check_coords_and_containment(
            stations_df, "station_id", boundary_proj, "charging_stations", errors
        )
        checks.append("charging_stations schema, provenance & containment checked")

    # 3. Candidate sites checks
    missing_c_cols = [c for c in REQUIRED_CANDIDATE_COLUMNS if c not in candidates_df.columns]
    if missing_c_cols:
        errors.append(f"candidate_sites: missing required columns {missing_c_cols}.")
    else:
        checks.append("candidate_sites required columns present")
        if len(candidates_df) == 0:
            errors.append("candidate_sites: dataset is empty.")
        if not candidates_df["candidate_id"].astype(str).is_unique:
            errors.append("candidate_sites: duplicate candidate_id values found.")
        non_nullable = [c for c in REQUIRED_CANDIDATE_COLUMNS if c != "nearest_road_distance_m"]
        if candidates_df[non_nullable].isna().any().any():
            errors.append("candidate_sites: contains unexpected missing values.")
        if not set(candidates_df["associated_cell_id"].astype(str)).issubset(valid_cell_ids):
            errors.append("candidate_sites: associated_cell_id references unknown grid cell(s).")
        nd = pd.to_numeric(candidates_df["nearby_demand_score"], errors="coerce")
        if nd.isna().any() or not nd.between(0.0, 100.0).all():
            errors.append("candidate_sites: nearby_demand_score must be in [0, 100].")
        nsd = pd.to_numeric(candidates_df["nearest_station_distance"], errors="coerce")
        if nsd.isna().any() or not (nsd >= 0.0).all():
            errors.append("candidate_sites: nearest_station_distance must be >= 0.")
        if not (candidates_df["data_origin"] == SYNTHETIC_DATA_ORIGIN).all():
            errors.append("candidate_sites: data_origin must be 'SYNTHETIC'.")
        if expected_seed is not None and not (candidates_df["random_seed"].astype(int) == int(expected_seed)).all():
            errors.append("candidate_sites: random_seed mismatch.")
        _check_coords_and_containment(
            candidates_df, "candidate_id", boundary_proj, "candidate_sites", errors
        )
        checks.append("candidate_sites schema, provenance & containment checked")

    return ValidationReport(
        is_valid=len(errors) == 0,
        checks_passed=checks,
        errors=errors,
        warnings=warnings,
    )
