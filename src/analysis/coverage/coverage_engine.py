"""Core mathematical coverage evaluation engine (no double-counting, honest status handling)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math
from typing import Any, Mapping, Sequence

import geopandas as gpd
import numpy as np
import pandas as pd

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.coverage.coverage_distance_service import (
    PAIR_AVAILABLE,
    PAIR_UNAVAILABLE,
    PAIR_UNREACHABLE,
    CoverageDistanceMatrix,
)
from src.analysis.coverage.coverage_preprocessing import DemandWeightStatus, validate_demand_weights

STATUS_COVERED = "COVERED"
STATUS_UNCOVERED = "UNCOVERED"
STATUS_UNREACHABLE = "UNREACHABLE"
STATUS_UNAVAILABLE = "UNAVAILABLE"


@dataclass
class CoverageEvaluationResult:
    """Per-cell coverage classification and nearest-station assignment result."""

    cell_results_df: pd.DataFrame
    cell_results_gdf: gpd.GeoDataFrame
    threshold_km: float
    threshold_m: float
    distance_method: str
    distance_method_label: str
    crs_used: str
    weight_status: DemandWeightStatus
    station_ids: list[str]
    station_count: int
    evaluated_pairs: int
    unavailable_pairs: int
    unreachable_pairs: int
    is_complete_evaluation: bool
    timestamp_utc: str


def validate_threshold_km(threshold_km: float) -> float:
    """Validate that a coverage distance threshold in km is finite and strictly positive."""
    if threshold_km is None:
        raise AnalysisValidationError("Coverage threshold cannot be None.")
    val = float(threshold_km)
    if not math.isfinite(val) or val <= 0.0:
        raise AnalysisValidationError(
            f"Coverage threshold must be a finite positive number (km), got {threshold_km}."
        )
    return val


def evaluate_coverage(
    demand_gdf: gpd.GeoDataFrame,
    stations_df: pd.DataFrame | gpd.GeoDataFrame,
    distance_matrix: CoverageDistanceMatrix,
    threshold_km: float = 2.0,
    weight_field: str | None = "demand_score",
    station_id_col: str = "station_id",
    selected_station_ids: Sequence[str] | None = None,
    station_labels: Mapping[str, str] | None = None,
) -> CoverageEvaluationResult:
    """
    Evaluate binary and nearest-station coverage for every demand cell without double counting.

    Mathematical definition:
      D_i = min_j d_{ij} over evaluated AVAILABLE pairs for cell i
      c_i(R) = 1 if D_i <= R else 0 (union over all active stations: a cell counts at most once)

    Distinguishes COVERED, UNCOVERED, UNREACHABLE (valid network disconnection), and
    UNAVAILABLE (service failure/timeout prevented definitive evaluation).
    """
    r_km = validate_threshold_km(threshold_km)
    if demand_gdf is None or len(demand_gdf) == 0:
        raise AnalysisValidationError("Cannot evaluate coverage on an empty demand dataset.")

    weight_status = validate_demand_weights(demand_gdf, weight_field)
    weights_arr = (
        pd.to_numeric(demand_gdf[weight_field], errors="coerce").to_numpy(dtype=float)
        if weight_status.available and weight_field
        else np.full(len(demand_gdf), np.nan, dtype=float)
    )

    # Resolve active stations (handles empty station set cleanly)
    if stations_df is None or len(stations_df) == 0:
        active_s_ids: list[str] = []
    else:
        all_s_ids = stations_df[station_id_col].astype(str).tolist()
        if selected_station_ids is not None:
            wanted = {str(s) for s in selected_station_ids}
            active_s_ids = [s for s in all_s_ids if s in wanted]
        else:
            active_s_ids = all_s_ids

    # Deduplicate station list while preserving order
    active_s_ids = list(dict.fromkeys(active_s_ids))
    # Filter to columns present in distance_matrix
    valid_cols = [s for s in active_s_ids if s in distance_matrix.matrix_km.columns]

    cell_ids = demand_gdf["cell_id"].astype(str).tolist()
    if len(valid_cols) == 0:
        # Zero active stations: every cell is definitively UNCOVERED (distance undefined / inf)
        rows = []
        for idx, (_, row) in enumerate(demand_gdf.iterrows()):
            w_val = float(weights_arr[idx]) if np.isfinite(weights_arr[idx]) else np.nan
            rows.append(
                {
                    "cell_id": str(row["cell_id"]),
                    "latitude": float(row["latitude"]),
                    "longitude": float(row["longitude"]),
                    "proj_x_m": float(row["proj_x_m"]) if "proj_x_m" in row else np.nan,
                    "proj_y_m": float(row["proj_y_m"]) if "proj_y_m" in row else np.nan,
                    "rep_point_method": str(row.get("rep_point_method", "centroid")),
                    "zone_type": str(row.get("zone_type", "N/A")),
                    "ev_demand_proxy": float(row["ev_demand_proxy"]) if "ev_demand_proxy" in row and pd.notna(row["ev_demand_proxy"]) else np.nan,
                    "demand_score": float(row["demand_score"]) if "demand_score" in row and pd.notna(row["demand_score"]) else np.nan,
                    "demand_category": str(row.get("demand_category", "N/A")),
                    "demand_weight": w_val,
                    "weight_field": weight_field or "NONE",
                    "nearest_station_id": "NONE",
                    "nearest_station_label": "No active stations",
                    "nearest_distance_km": np.nan,
                    "second_nearest_station_id": "NONE",
                    "second_nearest_distance_km": np.nan,
                    "first_second_diff_km": np.nan,
                    "covering_station_count": 0,
                    "coverage_indicator": 0,
                    "is_covered": False,
                    "coverage_status": STATUS_UNCOVERED,
                    "threshold_km": r_km,
                    "distance_method": distance_matrix.method,
                    "data_provenance": str(row.get("provenance_label", "REAL_GIS_GRID + SYNTHETIC_EV_DEMAND")),
                }
            )
        res_df = pd.DataFrame(rows)
        res_gdf = demand_gdf[["cell_id", "geometry"]].merge(res_df, on="cell_id", how="inner")
        res_gdf = gpd.GeoDataFrame(res_gdf, geometry="geometry", crs=demand_gdf.crs)
        return CoverageEvaluationResult(
            cell_results_df=res_df,
            cell_results_gdf=res_gdf,
            threshold_km=r_km,
            threshold_m=r_km * 1000.0,
            distance_method=distance_matrix.method,
            distance_method_label=distance_matrix.method_label,
            crs_used=distance_matrix.crs_used,
            weight_status=weight_status,
            station_ids=[],
            station_count=0,
            evaluated_pairs=0,
            unavailable_pairs=0,
            unreachable_pairs=0,
            is_complete_evaluation=True,
            timestamp_utc=datetime.now(timezone.utc).isoformat(),
        )

    sub_dist = distance_matrix.matrix_km.reindex(index=cell_ids, columns=valid_cols)
    sub_stat = distance_matrix.status_matrix.reindex(index=cell_ids, columns=valid_cols)

    dist_arr = sub_dist.to_numpy(dtype=float)
    stat_arr = sub_stat.to_numpy(dtype=object)

    avail_mask = (stat_arr == PAIR_AVAILABLE) & np.isfinite(dist_arr)
    unavail_mask = stat_arr == PAIR_UNAVAILABLE
    unreach_mask = stat_arr == PAIR_UNREACHABLE

    evaluated_pairs = int(np.sum(avail_mask) + np.sum(unreach_mask))
    unavailable_pairs = int(np.sum(unavail_mask))
    unreachable_pairs = int(np.sum(unreach_mask))

    rows_out: list[dict[str, Any]] = []
    for i, (_, row) in enumerate(demand_gdf.iterrows()):
        row_dists = dist_arr[i]
        row_avail = avail_mask[i]
        row_has_unavail = bool(np.any(unavail_mask[i]))
        w_val = float(weights_arr[i]) if np.isfinite(weights_arr[i]) else np.nan

        avail_indices = np.where(row_avail)[0]
        if len(avail_indices) > 0:
            avail_vals = row_dists[avail_indices]
            order = np.argsort(avail_vals, kind="mergesort")
            best_pos = int(avail_indices[order[0]])
            nearest_id = valid_cols[best_pos]
            nearest_dist = float(row_dists[best_pos])
            covering_cnt = int(np.sum(avail_vals <= r_km))

            if len(order) >= 2:
                sec_pos = int(avail_indices[order[1]])
                sec_id = valid_cols[sec_pos]
                sec_dist = float(row_dists[sec_pos])
                diff_dist = round(sec_dist - nearest_dist, 4)
            else:
                sec_id = "N/A"
                sec_dist = np.nan
                diff_dist = np.nan

            # If at least one available station is within R, cell is definitively covered (union semantics)
            if nearest_dist <= r_km:
                status = STATUS_COVERED
                indicator: int | None = 1
                is_cov = True
            elif row_has_unavail:
                # Some pairs timed out/unavailable and none of the known pairs are <= R
                status = STATUS_UNAVAILABLE
                indicator = None
                is_cov = False
            else:
                status = STATUS_UNCOVERED
                indicator = 0
                is_cov = False
        else:
            nearest_id = "UNAVAILABLE" if row_has_unavail else "UNREACHABLE"
            nearest_dist = np.nan
            sec_id = "UNAVAILABLE" if row_has_unavail else "UNREACHABLE"
            sec_dist = np.nan
            diff_dist = np.nan
            covering_cnt = 0
            if row_has_unavail:
                status = STATUS_UNAVAILABLE
                indicator = None
                is_cov = False
            else:
                status = STATUS_UNREACHABLE
                indicator = 0
                is_cov = False

        lbl = station_labels.get(nearest_id, nearest_id) if station_labels and nearest_id in station_labels else nearest_id
        rows_out.append(
            {
                "cell_id": str(row["cell_id"]),
                "latitude": float(row["latitude"]),
                "longitude": float(row["longitude"]),
                "proj_x_m": float(row["proj_x_m"]) if "proj_x_m" in row else np.nan,
                "proj_y_m": float(row["proj_y_m"]) if "proj_y_m" in row else np.nan,
                "rep_point_method": str(row.get("rep_point_method", "centroid")),
                "zone_type": str(row.get("zone_type", "N/A")),
                "ev_demand_proxy": float(row["ev_demand_proxy"]) if "ev_demand_proxy" in row and pd.notna(row["ev_demand_proxy"]) else np.nan,
                "demand_score": float(row["demand_score"]) if "demand_score" in row and pd.notna(row["demand_score"]) else np.nan,
                "demand_category": str(row.get("demand_category", "N/A")),
                "demand_weight": round(w_val, 4) if np.isfinite(w_val) else np.nan,
                "weight_field": weight_field or "NONE",
                "nearest_station_id": nearest_id,
                "nearest_station_label": lbl,
                "nearest_distance_km": round(nearest_dist, 4) if np.isfinite(nearest_dist) else np.nan,
                "second_nearest_station_id": sec_id,
                "second_nearest_distance_km": round(sec_dist, 4) if np.isfinite(sec_dist) else np.nan,
                "first_second_diff_km": diff_dist,
                "covering_station_count": covering_cnt,
                "coverage_indicator": indicator,
                "is_covered": is_cov,
                "coverage_status": status,
                "threshold_km": r_km,
                "distance_method": distance_matrix.method,
                "data_provenance": str(row.get("provenance_label", "REAL_GIS_GRID + SYNTHETIC_EV_DEMAND")),
            }
        )

    res_df = pd.DataFrame(rows_out)
    res_gdf = demand_gdf[["cell_id", "geometry"]].merge(res_df, on="cell_id", how="inner")
    res_gdf = gpd.GeoDataFrame(res_gdf, geometry="geometry", crs=demand_gdf.crs)

    return CoverageEvaluationResult(
        cell_results_df=res_df,
        cell_results_gdf=res_gdf,
        threshold_km=r_km,
        threshold_m=r_km * 1000.0,
        distance_method=distance_matrix.method,
        distance_method_label=distance_matrix.method_label,
        crs_used=distance_matrix.crs_used,
        weight_status=weight_status,
        station_ids=valid_cols,
        station_count=len(valid_cols),
        evaluated_pairs=evaluated_pairs,
        unavailable_pairs=unavailable_pairs,
        unreachable_pairs=unreachable_pairs,
        is_complete_evaluation=(unavailable_pairs == 0),
        timestamp_utc=datetime.now(timezone.utc).isoformat(),
    )
