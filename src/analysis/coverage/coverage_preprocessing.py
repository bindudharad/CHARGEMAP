"""Data validation, CRS standardization, representative-point extraction, and weight checks."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import logging
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import Point

from src.analysis.analysis_validation import (
    AnalysisValidationError,
    validate_coordinate_pair,
    validate_required_columns,
    verify_projected_metric_crs,
)
from src.analysis.distance_engine import project_coords_to_utm
from src.geospatial.spatial_helpers import ensure_crs
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DemandWeightStatus:
    """Validation summary for a selected demand weighting column."""

    weight_field: str | None
    available: bool
    total_weight: float | None
    min_weight: float | None
    max_weight: float | None
    missing_count: int
    invalid_reason: str | None
    is_synthetic_proxy: bool
    weight_unit_note: str


@dataclass
class PreparedCoverageInputs:
    """Validated demand-cell GeoDataFrame and station/candidate DataFrames."""

    demand_gdf: gpd.GeoDataFrame
    stations_gdf: gpd.GeoDataFrame
    candidates_gdf: gpd.GeoDataFrame | None
    boundary_gdf: gpd.GeoDataFrame | None
    projected_crs: str
    geographic_crs: str
    weight_status: DemandWeightStatus
    dataset_fingerprint: str
    validation_notes: list[str] = field(default_factory=list)


def validate_demand_weights(
    df: pd.DataFrame,
    weight_field: str | None,
) -> DemandWeightStatus:
    """
    Validate a demand weight column without ever inventing replacement values.

    Requires numeric, finite, non-negative values with strictly positive total sum.
    If missing or invalid, returns available=False with an explicit diagnostic reason.
    """
    if not weight_field or weight_field not in df.columns:
        return DemandWeightStatus(
            weight_field=weight_field,
            available=False,
            total_weight=None,
            min_weight=None,
            max_weight=None,
            missing_count=len(df),
            invalid_reason=(
                f"Demand weight column '{weight_field}' is not present in the dataset."
                if weight_field
                else "No demand weight column selected or available."
            ),
            is_synthetic_proxy=True,
            weight_unit_note="Unavailable",
        )

    raw = df[weight_field]
    numeric = pd.to_numeric(raw, errors="coerce")
    non_numeric_mask = raw.notna() & numeric.isna()
    if bool(non_numeric_mask.any()):
        bad_n = int(non_numeric_mask.sum())
        return DemandWeightStatus(
            weight_field=weight_field,
            available=False,
            total_weight=None,
            min_weight=None,
            max_weight=None,
            missing_count=int(numeric.isna().sum()),
            invalid_reason=(
                f"Demand weight column '{weight_field}' contains {bad_n} non-numeric value(s)."
            ),
            is_synthetic_proxy=True,
            weight_unit_note="Invalid non-numeric weights",
        )

    missing_count = int(numeric.isna().sum())
    if missing_count > 0:
        return DemandWeightStatus(
            weight_field=weight_field,
            available=False,
            total_weight=None,
            min_weight=None,
            max_weight=None,
            missing_count=missing_count,
            invalid_reason=(
                f"Demand weight column '{weight_field}' has {missing_count} missing/NaN value(s); "
                "weights are never silently fabricated."
            ),
            is_synthetic_proxy=True,
            weight_unit_note="Incomplete weights",
        )

    arr = numeric.to_numpy(dtype=float)
    if not np.all(np.isfinite(arr)):
        return DemandWeightStatus(
            weight_field=weight_field,
            available=False,
            total_weight=None,
            min_weight=None,
            max_weight=None,
            missing_count=0,
            invalid_reason=f"Demand weight column '{weight_field}' contains non-finite (Inf) values.",
            is_synthetic_proxy=True,
            weight_unit_note="Non-finite weights",
        )

    if np.any(arr < 0.0):
        neg_n = int(np.sum(arr < 0.0))
        return DemandWeightStatus(
            weight_field=weight_field,
            available=False,
            total_weight=None,
            min_weight=None,
            max_weight=None,
            missing_count=0,
            invalid_reason=(
                f"Demand weight column '{weight_field}' contains {neg_n} negative value(s); "
                "demand weights must be non-negative."
            ),
            is_synthetic_proxy=True,
            weight_unit_note="Negative weights",
        )

    total = float(np.sum(arr))
    if total <= 0.0:
        return DemandWeightStatus(
            weight_field=weight_field,
            available=False,
            total_weight=0.0,
            min_weight=float(np.min(arr)) if arr.size > 0 else 0.0,
            max_weight=float(np.max(arr)) if arr.size > 0 else 0.0,
            missing_count=0,
            invalid_reason=(
                f"Total demand weight in '{weight_field}' is {total:.4f} (must be > 0 for weighted coverage)."
            ),
            is_synthetic_proxy=True,
            weight_unit_note="Zero total weight",
        )

    is_syn = True
    if "data_origin" in df.columns:
        origins = {str(v).upper() for v in df["data_origin"].dropna().unique()}
        is_syn = any("SYNTHETIC" in o for o in origins) or len(origins) == 0

    return DemandWeightStatus(
        weight_field=weight_field,
        available=True,
        total_weight=round(total, 4),
        min_weight=round(float(np.min(arr)), 4),
        max_weight=round(float(np.max(arr)), 4),
        missing_count=0,
        invalid_reason=None,
        is_synthetic_proxy=is_syn,
        weight_unit_note=(
            f"Relative synthetic proxy index ({weight_field}, 0–100 scale per cell; "
            "not measured kWh or charging session count)"
        ),
    )


def prepare_coverage_demand_cells(
    grid_gdf: gpd.GeoDataFrame,
    demand_df: pd.DataFrame,
    weight_field: str | None = "demand_score",
    projected_crs: str = CRS_PROJECTED,
) -> tuple[gpd.GeoDataFrame, DemandWeightStatus, list[str]]:
    """
    Validate and join spatial grid polygons with EV demand records (strict 1-to-1 by cell_id).

    Computes representative points in projected metric CRS:
    uses polygon centroid when strictly covered by the cell geometry, otherwise falls back
    to shapely representative_point() guaranteed inside the polygon, and records the method.
    """
    if grid_gdf is None or len(grid_gdf) == 0:
        raise AnalysisValidationError("Spatial grid dataset is empty or missing.")
    if demand_df is None or len(demand_df) == 0:
        raise AnalysisValidationError("EV demand dataset is empty or missing.")

    validate_required_columns(grid_gdf, "Spatial Grid", ["cell_id", "geometry"])
    validate_required_columns(demand_df, "EV Demand", ["cell_id"])
    verify_projected_metric_crs(projected_crs)

    if grid_gdf.crs is None:
        raise AnalysisValidationError("Spatial grid GeoDataFrame has no CRS defined.")

    notes: list[str] = []
    grid_work = ensure_crs(grid_gdf.copy(), CRS_GEOGRAPHIC)
    grid_work["cell_id"] = grid_work["cell_id"].astype(str)

    if grid_work["cell_id"].duplicated().any():
        dups = grid_work.loc[grid_work["cell_id"].duplicated(), "cell_id"].unique().tolist()[:5]
        raise AnalysisValidationError(
            f"Duplicate grid cell_id(s) detected (sample: {dups}). Grid IDs must be unique."
        )

    if grid_work.geometry.isna().any() or grid_work.geometry.is_empty.any():
        bad_n = int((grid_work.geometry.isna() | grid_work.geometry.is_empty).sum())
        raise AnalysisValidationError(
            f"Spatial grid contains {bad_n} missing or empty polygon geometry/geometries."
        )

    invalid_geom = ~grid_work.geometry.is_valid
    if invalid_geom.any():
        bad_ids = grid_work.loc[invalid_geom, "cell_id"].tolist()[:5]
        raise AnalysisValidationError(
            f"Spatial grid contains invalid polygon geometries (sample: {bad_ids})."
        )

    demand_work = demand_df.copy()
    demand_work["cell_id"] = demand_work["cell_id"].astype(str)
    if demand_work["cell_id"].duplicated().any():
        dups_d = demand_work.loc[demand_work["cell_id"].duplicated(), "cell_id"].unique().tolist()[:5]
        raise AnalysisValidationError(
            f"Duplicate cell_id(s) detected in EV demand dataset (sample: {dups_d})."
        )

    # Compute authoritative representative point inside each polygon in projected metric CRS
    grid_proj = ensure_crs(grid_work, projected_crs)
    rep_pts_proj: list[Point] = []
    rep_methods: list[str] = []
    fallback_count = 0
    for geom in grid_proj.geometry:
        c = geom.centroid
        if geom.covers(c):
            rep_pts_proj.append(c)
            rep_methods.append("centroid")
        else:
            rep_pts_proj.append(geom.representative_point())
            rep_methods.append("representative_point")
            fallback_count += 1

    if fallback_count > 0:
        notes.append(
            f"{fallback_count} clipped edge cell(s) had centroids outside the polygon and used "
            "guaranteed interior representative_point() instead."
        )

    rep_wgs = gpd.GeoSeries(rep_pts_proj, crs=projected_crs).to_crs(CRS_GEOGRAPHIC)
    grid_work["latitude"] = np.round([float(pt.y) for pt in rep_wgs], 6)
    grid_work["longitude"] = np.round([float(pt.x) for pt in rep_wgs], 6)
    grid_work["proj_x_m"] = np.round([float(pt.x) for pt in rep_pts_proj], 3)
    grid_work["proj_y_m"] = np.round([float(pt.y) for pt in rep_pts_proj], 3)
    grid_work["rep_point_method"] = rep_methods

    # Validate representative coordinates
    for lat_v, lon_v in zip(grid_work["latitude"], grid_work["longitude"]):
        validate_coordinate_pair(float(lat_v), float(lon_v))

    # Merge demand attributes cleanly while preserving grid geometries and authoritative rep points
    drop_from_demand = [c for c in ("latitude", "longitude", "geometry") if c in demand_work.columns]
    demand_attrs = demand_work.drop(columns=drop_from_demand)
    merged = grid_work.merge(demand_attrs, on="cell_id", how="inner")

    if len(merged) == 0:
        raise AnalysisValidationError(
            "No matching cell_id records exist between the spatial grid and EV demand dataset."
        )

    unmatched_grid = len(grid_work) - len(merged)
    unmatched_demand = len(demand_work) - len(merged)
    if unmatched_grid > 0:
        notes.append(f"{unmatched_grid} grid cell(s) lacked a matching demand record and were excluded.")
    if unmatched_demand > 0:
        notes.append(f"{unmatched_demand} demand record(s) lacked a matching grid polygon.")

    if "data_origin" not in merged.columns:
        merged["data_origin"] = "SYNTHETIC"
    merged["provenance_label"] = "REAL_GIS_GRID + SYNTHETIC_EV_DEMAND"

    merged_gdf = gpd.GeoDataFrame(merged, geometry="geometry", crs=CRS_GEOGRAPHIC)
    weight_status = validate_demand_weights(merged_gdf, weight_field)
    if not weight_status.available and weight_status.invalid_reason:
        notes.append(f"Demand weighting notice: {weight_status.invalid_reason}")

    return merged_gdf.reset_index(drop=True), weight_status, notes


def prepare_station_records(
    stations_df_or_gdf: pd.DataFrame | gpd.GeoDataFrame | None,
    id_col: str = "station_id",
    dataset_label: str = "Charging Stations",
    projected_crs: str = CRS_PROJECTED,
    default_provenance: str = "SYNTHETIC_PROTOTYPE",
) -> gpd.GeoDataFrame:
    """
    Validate station or candidate coordinates, unique IDs, and projected metric coordinates.

    Returns an EPSG:4326 GeoDataFrame without mutating the source dataset.
    """
    if stations_df_or_gdf is None or len(stations_df_or_gdf) == 0:
        raise AnalysisValidationError(f"{dataset_label} dataset is empty or missing.")

    verify_projected_metric_crs(projected_crs)
    df = stations_df_or_gdf.copy()
    validate_required_columns(df, dataset_label, [id_col])
    df[id_col] = df[id_col].astype(str)

    if df[id_col].duplicated().any():
        dups = df.loc[df[id_col].duplicated(), id_col].unique().tolist()[:5]
        raise AnalysisValidationError(
            f"Duplicate {id_col}(s) detected in {dataset_label} (sample: {dups})."
        )

    # Resolve coordinates either from latitude/longitude or geometry
    if "latitude" in df.columns and "longitude" in df.columns:
        lats = pd.to_numeric(df["latitude"], errors="coerce")
        lons = pd.to_numeric(df["longitude"], errors="coerce")
        if lats.isna().any() or lons.isna().any():
            raise AnalysisValidationError(
                f"{dataset_label} contains missing or non-numeric latitude/longitude coordinates."
            )
        clean_coords = [validate_coordinate_pair(float(la), float(lo)) for la, lo in zip(lats, lons)]
        df["latitude"] = [c[0] for c in clean_coords]
        df["longitude"] = [c[1] for c in clean_coords]
        geoms = [Point(lo, la) for la, lo in clean_coords]
        gdf = gpd.GeoDataFrame(df, geometry=geoms, crs=CRS_GEOGRAPHIC)
    elif isinstance(df, gpd.GeoDataFrame) and "geometry" in df.columns:
        if df.crs is None:
            raise AnalysisValidationError(f"{dataset_label} GeoDataFrame has no CRS defined.")
        if df.geometry.isna().any() or df.geometry.is_empty.any():
            raise AnalysisValidationError(f"{dataset_label} contains missing or empty geometries.")
        gdf = ensure_crs(df, CRS_GEOGRAPHIC)
        gdf["latitude"] = gdf.geometry.y.astype(float)
        gdf["longitude"] = gdf.geometry.x.astype(float)
        for la, lo in zip(gdf["latitude"], gdf["longitude"]):
            validate_coordinate_pair(float(la), float(lo))
    else:
        raise AnalysisValidationError(
            f"{dataset_label} must provide 'latitude'/'longitude' columns or a valid 'geometry' column."
        )

    xs, ys = project_coords_to_utm(
        gdf["latitude"].to_numpy(dtype=float),
        gdf["longitude"].to_numpy(dtype=float),
        projected_crs=projected_crs,
    )
    gdf["proj_x_m"] = np.round(xs, 3)
    gdf["proj_y_m"] = np.round(ys, 3)

    if "data_origin" not in gdf.columns:
        gdf["data_origin"] = default_provenance
    return gdf.reset_index(drop=True)


def compute_coverage_fingerprint(
    demand_gdf: gpd.GeoDataFrame,
    stations_gdf: gpd.GeoDataFrame | None,
    candidates_gdf: gpd.GeoDataFrame | None,
    weight_field: str | None,
) -> str:
    """Compute a deterministic fingerprint across demand, station, and candidate records."""
    parts: list[bytes] = []
    d_cols = [c for c in ("cell_id", "latitude", "longitude", weight_field) if c and c in demand_gdf.columns]
    parts.append(demand_gdf.sort_values("cell_id")[d_cols].to_csv(index=False).encode("utf-8"))
    if stations_gdf is not None and len(stations_gdf) > 0:
        s_cols = [c for c in ("station_id", "latitude", "longitude") if c in stations_gdf.columns]
        parts.append(stations_gdf.sort_values("station_id")[s_cols].to_csv(index=False).encode("utf-8"))
    if candidates_gdf is not None and len(candidates_gdf) > 0:
        c_cols = [c for c in ("candidate_id", "latitude", "longitude") if c in candidates_gdf.columns]
        parts.append(candidates_gdf.sort_values("candidate_id")[c_cols].to_csv(index=False).encode("utf-8"))
    hasher = hashlib.sha256()
    for p in parts:
        hasher.update(p)
    return hasher.hexdigest()[:14]
