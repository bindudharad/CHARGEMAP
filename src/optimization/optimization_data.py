"""Optimization input validation, candidate eligibility audit, and weight configuration."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.ops import unary_union

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.coverage.coverage_data import CoverageWorkspace, load_coverage_workspace
from src.analysis.coverage.coverage_distance_service import compute_coverage_distance_matrix
from src.analysis.coverage.coverage_preprocessing import DemandWeightStatus, validate_demand_weights
from src.geospatial.spatial_helpers import ensure_crs
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


ELIGIBLE_STATUS = "Eligible"
EXCLUDED_BY_USER = "Excluded by user"
DUPLICATE_OF_EXISTING = "Near/duplicate of existing station"
INVALID_GEOMETRY = "Invalid geometry"
OUTSIDE_BOUNDARY = "Outside study boundary"


@dataclass
class OptimizationWorkspace:
    """Validated demand cells, existing stations, audited candidates, and study boundary."""

    base_workspace: CoverageWorkspace
    demand_gdf: gpd.GeoDataFrame
    stations_gdf: gpd.GeoDataFrame
    candidates_gdf: gpd.GeoDataFrame
    candidate_eligibility_df: pd.DataFrame
    eligible_candidate_ids: list[str]
    boundary_gdf: gpd.GeoDataFrame | None
    roads_gdf: gpd.GeoDataFrame | None
    weight_field: str | None
    equal_weights: bool
    demand_weights: np.ndarray
    weight_status: DemandWeightStatus
    weight_description: str
    cost_field: str | None
    candidate_costs: dict[str, float] | None
    candidate_zones: dict[str, str] | None
    zone_source_label: str
    projected_crs: str
    geographic_crs: str
    dataset_fingerprint: str
    validation_notes: list[str] = field(default_factory=list)


def _attach_candidate_conceptual_zones(
    candidates_gdf: gpd.GeoDataFrame,
    demand_gdf: gpd.GeoDataFrame,
) -> tuple[dict[str, str] | None, str]:
    """
    Map each candidate to the grid cell's conceptual zone_type via associated_cell_id or spatial join.

    Returns (mapping, source_label). Always explicitly labeled conceptual if from synthetic grid zone_type.
    """
    if "zone_type" not in demand_gdf.columns:
        return None, "Unavailable"

    cell_zone_map = dict(
        zip(demand_gdf["cell_id"].astype(str), demand_gdf["zone_type"].astype(str))
    )
    out: dict[str, str] = {}
    has_assoc = "associated_cell_id" in candidates_gdf.columns
    for _, row in candidates_gdf.iterrows():
        cid = str(row["candidate_id"])
        assoc = str(row.get("associated_cell_id", "")) if has_assoc else ""
        if assoc in cell_zone_map and cell_zone_map[assoc].strip():
            out[cid] = cell_zone_map[assoc]
            continue
        geom = row.geometry
        matched = "Unassigned Zone"
        if geom is not None and not geom.is_empty:
            hits = demand_gdf[demand_gdf.geometry.covers(geom)]
            if len(hits) > 0:
                matched = str(hits.iloc[0]["zone_type"])
        out[cid] = matched
    return out, "Conceptual Grid zone_type (SYNTHETIC prototype zones, not municipal wards)"


def audit_candidate_eligibility(
    candidates_gdf: gpd.GeoDataFrame,
    stations_gdf: gpd.GeoDataFrame,
    boundary_gdf: gpd.GeoDataFrame | None = None,
    required_ids: Sequence[str] = (),
    excluded_ids: Sequence[str] = (),
    exclude_near_existing: bool = False,
    near_existing_threshold_m: float = 150.0,
    projected_crs: str = CRS_PROJECTED,
) -> pd.DataFrame:
    """
    Validate every candidate site transparently without fabricating feasibility.

    Candidate land/grid feasibility fields stay explicitly marked UNKNOWN unless authoritative
    external validation columns indicate otherwise.
    """
    if candidates_gdf is None or len(candidates_gdf) == 0:
        raise AnalysisValidationError("Candidate location dataset is empty or missing.")

    cand_wgs = ensure_crs(candidates_gdf.copy(), CRS_GEOGRAPHIC)
    cand_wgs["candidate_id"] = cand_wgs["candidate_id"].astype(str)

    boundary_poly = None
    if boundary_gdf is not None and len(boundary_gdf) > 0:
        b_wgs = ensure_crs(boundary_gdf, CRS_GEOGRAPHIC)
        boundary_poly = unary_union(b_wgs.geometry.values)

    # Nearest existing station distance in projected UTM metres (or Haversine)
    nearest_stn_m = np.full(len(cand_wgs), np.nan, dtype=float)
    nearest_stn_id: list[str] = ["N/A"] * len(cand_wgs)
    if stations_gdf is not None and len(stations_gdf) > 0:
        stn_mat = compute_coverage_distance_matrix(
            origins_df=cand_wgs,
            stations_df=stations_gdf,
            method="euclidean",
            origin_id_col="candidate_id",
            station_id_col="station_id",
            projected_crs=projected_crs,
            dataset_fingerprint="ELIG_STN_CHECK",
        )
        mat_vals = stn_mat.matrix_km.to_numpy(dtype=float) * 1000.0
        s_cols = stn_mat.matrix_km.columns.tolist()
        for idx in range(len(cand_wgs)):
            row_vals = mat_vals[idx]
            if np.any(np.isfinite(row_vals)):
                min_pos = int(np.nanargmin(row_vals))
                nearest_stn_m[idx] = round(float(row_vals[min_pos]), 1)
                nearest_stn_id[idx] = str(s_cols[min_pos])

    req_set = {str(x) for x in required_ids}
    exc_set = {str(x) for x in excluded_ids}

    conflict_ids = sorted(req_set & exc_set)
    if conflict_ids:
        raise AnalysisValidationError(
            f"Candidate(s) {conflict_ids} cannot be both required and excluded."
        )

    rows: list[dict[str, Any]] = []
    for idx, row in cand_wgs.iterrows():
        cid = str(row["candidate_id"])
        geom = row.geometry
        lat = float(row["latitude"])
        lon = float(row["longitude"])
        coords_ok = np.isfinite(lat) and np.isfinite(lon) and -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0
        geom_ok = geom is not None and (not geom.is_empty) and bool(geom.is_valid) and coords_ok

        inside_bnd = True
        if geom_ok and boundary_poly is not None:
            inside_bnd = bool(boundary_poly.buffer(1e-7).covers(geom))

        dist_stn = float(nearest_stn_m[idx]) if np.isfinite(nearest_stn_m[idx]) else np.nan
        is_dup_stn = bool(
            exclude_near_existing
            and np.isfinite(dist_stn)
            and dist_stn <= float(near_existing_threshold_m)
        )

        if not geom_ok:
            status = INVALID_GEOMETRY
        elif not inside_bnd:
            status = OUTSIDE_BOUNDARY
        elif cid in exc_set:
            status = EXCLUDED_BY_USER
        elif is_dup_stn:
            status = DUPLICATE_OF_EXISTING
        else:
            status = ELIGIBLE_STATUS

        if cid in req_set and status != ELIGIBLE_STATUS:
            raise AnalysisValidationError(
                f"Required candidate '{cid}' is not eligible ({status})."
            )

        land_feas = str(row.get("land_feasibility", "UNKNOWN"))
        grid_feas = str(row.get("grid_feasibility", "UNKNOWN"))
        rows.append(
            {
                "candidate_id": cid,
                "latitude": round(lat, 6),
                "longitude": round(lon, 6),
                "proj_x_m": round(float(row["proj_x_m"]), 2),
                "proj_y_m": round(float(row["proj_y_m"]), 2),
                "site_type": str(row.get("site_type", "SYNTHETIC Candidate")),
                "associated_cell_id": str(row.get("associated_cell_id", "N/A")),
                "nearest_existing_station_id": nearest_stn_id[idx],
                "nearest_existing_station_m": dist_stn if np.isfinite(dist_stn) else None,
                "inside_study_boundary": inside_bnd,
                "land_feasibility": land_feas,
                "grid_feasibility": grid_feas,
                "forced_selection": cid in req_set,
                "eligibility_status": status,
                "is_eligible": status == ELIGIBLE_STATUS,
            }
        )

    return pd.DataFrame(rows)


def prepare_optimization_workspace(
    workspace: CoverageWorkspace | None = None,
    weight_field: str | None = "demand_score",
    equal_weights: bool = False,
    required_candidate_ids: Sequence[str] = (),
    excluded_candidate_ids: Sequence[str] = (),
    exclude_near_existing: bool = False,
    near_existing_threshold_m: float = 150.0,
    cost_field: str | None = None,
    custom_costs: Mapping[str, float] | None = None,
) -> OptimizationWorkspace:
    """
    Prepare a validated OptimizationWorkspace from ChargeMap's CoverageWorkspace.

    Raises AnalysisValidationError when demand records, stations, candidates, or weights are invalid.
    """
    ws = workspace if workspace is not None else load_coverage_workspace(weight_field=weight_field)
    if ws.demand_gdf is None or len(ws.demand_gdf) == 0:
        raise AnalysisValidationError("Demand dataset is empty; optimization cannot run.")
    if ws.stations_gdf is None or len(ws.stations_gdf) == 0:
        raise AnalysisValidationError("Existing charging station dataset is missing or empty.")
    if ws.candidates_gdf is None or len(ws.candidates_gdf) == 0:
        raise AnalysisValidationError("Candidate location dataset is missing or empty.")

    demand_gdf = ensure_crs(ws.demand_gdf.copy(), CRS_GEOGRAPHIC)
    demand_gdf["cell_id"] = demand_gdf["cell_id"].astype(str)
    if demand_gdf["cell_id"].duplicated().any():
        raise AnalysisValidationError("Demand dataset contains duplicate cell_id entries.")

    candidates_gdf = ensure_crs(ws.candidates_gdf.copy(), CRS_GEOGRAPHIC)
    candidates_gdf["candidate_id"] = candidates_gdf["candidate_id"].astype(str)
    if candidates_gdf["candidate_id"].duplicated().any():
        raise AnalysisValidationError("Candidate dataset contains duplicate candidate_id entries.")

    stations_gdf = ensure_crs(ws.stations_gdf.copy(), CRS_GEOGRAPHIC)
    stations_gdf["station_id"] = stations_gdf["station_id"].astype(str)

    notes = list(ws.validation_notes)

    if equal_weights:
        w_status = DemandWeightStatus(
            weight_field="equal_weights",
            available=True,
            total_weight=float(len(demand_gdf)),
            min_weight=1.0,
            max_weight=1.0,
            missing_count=0,
            invalid_reason=None,
            is_synthetic_proxy=False,
            weight_unit_note="Equal weights (w_i = 1.0 per cell; objective maximizes covered grid cell count).",
        )
        weights_arr = np.ones(len(demand_gdf), dtype=float)
        weight_desc = "Equal weights (1.0 per demand cell — cell-count maximization)"
        active_w_field: str | None = None
    else:
        w_status = validate_demand_weights(demand_gdf, weight_field)
        if not w_status.available or not weight_field:
            raise AnalysisValidationError(
                w_status.invalid_reason
                or "Selected demand weight field is unavailable for weighted MCLP."
            )
        weights_arr = pd.to_numeric(demand_gdf[weight_field], errors="raise").to_numpy(dtype=float)
        active_w_field = weight_field
        weight_desc = f"{weight_field} (SYNTHETIC prototype proxy)"

    elig_df = audit_candidate_eligibility(
        candidates_gdf=candidates_gdf,
        stations_gdf=stations_gdf,
        boundary_gdf=ws.boundary_gdf,
        required_ids=required_candidate_ids,
        excluded_ids=excluded_candidate_ids,
        exclude_near_existing=exclude_near_existing,
        near_existing_threshold_m=near_existing_threshold_m,
        projected_crs=ws.projected_crs,
    )
    eligible_ids = elig_df.loc[elig_df["is_eligible"], "candidate_id"].astype(str).tolist()
    if len(eligible_ids) == 0:
        raise AnalysisValidationError("Zero eligible candidate sites remain after eligibility checks.")

    # Resolve optional documented cost column or explicit custom map (never fabricate costs)
    resolved_costs: dict[str, float] | None = None
    resolved_cost_field: str | None = None
    if custom_costs is not None:
        resolved_costs = {}
        for cid in eligible_ids:
            if cid not in custom_costs:
                raise AnalysisValidationError(f"Custom cost missing for eligible candidate '{cid}'.")
            val = float(custom_costs[cid])
            if not np.isfinite(val) or val < 0.0:
                raise AnalysisValidationError(f"Cost for candidate '{cid}' must be finite and >= 0.")
            resolved_costs[cid] = val
        resolved_cost_field = cost_field or "explicit_cost"
    elif cost_field is not None:
        if cost_field not in candidates_gdf.columns:
            raise AnalysisValidationError(
                f"Documented cost field '{cost_field}' is not present in the candidate dataset."
            )
        raw_costs = pd.to_numeric(candidates_gdf[cost_field], errors="coerce")
        if raw_costs.isna().any() or (raw_costs < 0.0).any():
            raise AnalysisValidationError(
                f"Cost field '{cost_field}' contains missing or negative values."
            )
        resolved_costs = dict(zip(candidates_gdf["candidate_id"].astype(str), raw_costs.astype(float)))
        resolved_cost_field = cost_field

    zone_map, zone_src = _attach_candidate_conceptual_zones(candidates_gdf, demand_gdf)
    # Also attach conceptual_zone onto eligibility table for clear UI display
    if zone_map is not None:
        elig_df["conceptual_zone"] = elig_df["candidate_id"].map(zone_map).fillna("Unassigned")
    else:
        elig_df["conceptual_zone"] = "Unavailable"

    return OptimizationWorkspace(
        base_workspace=ws,
        demand_gdf=demand_gdf,
        stations_gdf=stations_gdf,
        candidates_gdf=candidates_gdf,
        candidate_eligibility_df=elig_df,
        eligible_candidate_ids=eligible_ids,
        boundary_gdf=ws.boundary_gdf,
        roads_gdf=ws.roads_gdf,
        weight_field=active_w_field,
        equal_weights=equal_weights,
        demand_weights=weights_arr,
        weight_status=w_status,
        weight_description=weight_desc,
        cost_field=resolved_cost_field,
        candidate_costs=resolved_costs,
        candidate_zones=zone_map,
        zone_source_label=zone_src,
        projected_crs=ws.projected_crs,
        geographic_crs=ws.geographic_crs,
        dataset_fingerprint=ws.dataset_fingerprint,
        validation_notes=notes,
    )
