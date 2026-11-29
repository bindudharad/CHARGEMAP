"""Existing vs. proposed scenario comparison and coverage sensitivity analysis."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import geopandas as gpd
import numpy as np
import pandas as pd

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.coverage.coverage_distance_service import (
    CoverageDistanceMatrix,
    LocalRoadGraph,
    compute_coverage_distance_matrix,
)
from src.analysis.coverage.coverage_engine import (
    STATUS_COVERED,
    STATUS_UNAVAILABLE,
    STATUS_UNCOVERED,
    STATUS_UNREACHABLE,
    CoverageEvaluationResult,
    evaluate_coverage,
    validate_threshold_km,
)
from src.analysis.coverage.coverage_metrics import (
    CoverageMetricsReport,
    compute_coverage_metrics,
)
from src.utils.constants import CRS_PROJECTED


@dataclass
class ScenarioComparisonResult:
    """Side-by-side comparison between existing infrastructure and a proposed union scenario."""

    existing_eval: CoverageEvaluationResult
    proposed_eval: CoverageEvaluationResult
    existing_metrics: CoverageMetricsReport
    proposed_metrics: CoverageMetricsReport
    selected_candidate_ids: list[str]
    proposed_station_count: int
    newly_covered_cell_ids: list[str]
    persisted_covered_cell_ids: list[str]
    still_uncovered_cell_ids: list[str]
    cell_transition_df: pd.DataFrame
    cell_transition_gdf: gpd.GeoDataFrame
    comparison_table_df: pd.DataFrame
    count_coverage_gain_pp: float | None
    weighted_coverage_gain_pp: float | None
    uncovered_weight_reduction: float | None
    proposed_stations_df: pd.DataFrame


@dataclass
class SensitivityCurveResult:
    """Count-based and demand-weighted coverage evaluated across multiple distance thresholds."""

    curve_df: pd.DataFrame
    thresholds_km: list[float]
    has_proposed: bool
    distance_method: str
    weight_field: str | None
    weighted_available: bool


def _build_combined_station_table(
    existing_stations_df: pd.DataFrame | gpd.GeoDataFrame,
    candidates_df: pd.DataFrame | gpd.GeoDataFrame | None,
    selected_candidate_ids: Sequence[str],
    max_budget: int | None = None,
) -> tuple[pd.DataFrame, list[str]]:
    """
    Combine existing stations with validated selected candidates without mutating inputs
    or duplicating station IDs.
    """
    clean_selected = list(dict.fromkeys(str(cid) for cid in selected_candidate_ids if str(cid).strip()))
    if max_budget is not None:
        if max_budget < 0:
            raise AnalysisValidationError("Candidate budget must be >= 0.")
        if len(clean_selected) > max_budget:
            raise AnalysisValidationError(
                f"Selected {len(clean_selected)} candidate(s), exceeding configured budget of {max_budget}."
            )

    base = pd.DataFrame(existing_stations_df.drop(columns=["geometry"], errors="ignore")).copy()
    base["station_id"] = base["station_id"].astype(str)
    base["scenario_role"] = "EXISTING_SYNTHETIC"
    existing_ids = set(base["station_id"].tolist())

    if len(clean_selected) == 0:
        return base, []

    if candidates_df is None or len(candidates_df) == 0:
        raise AnalysisValidationError("Candidate location dataset is empty or missing.")

    cand_src = pd.DataFrame(candidates_df.drop(columns=["geometry"], errors="ignore")).copy()
    cand_src["candidate_id"] = cand_src["candidate_id"].astype(str)
    available_cand_ids = set(cand_src["candidate_id"].tolist())
    missing = [cid for cid in clean_selected if cid not in available_cand_ids]
    if missing:
        raise AnalysisValidationError(f"Selected candidate ID(s) not found: {missing}.")

    overlap = [cid for cid in clean_selected if cid in existing_ids]
    if overlap:
        raise AnalysisValidationError(
            f"Candidate ID(s) already exist in station dataset (overlap prevented): {overlap}."
        )

    sel_cands = cand_src[cand_src["candidate_id"].isin(clean_selected)].copy()
    # Preserve user selection order
    order_map = {cid: idx for idx, cid in enumerate(clean_selected)}
    sel_cands["_ord"] = sel_cands["candidate_id"].map(order_map)
    sel_cands = sel_cands.sort_values("_ord").drop(columns=["_ord"])

    cand_rows = pd.DataFrame(
        {
            "station_id": sel_cands["candidate_id"].astype(str),
            "station_name": [
                f"[PROPOSED CANDIDATE] {cid} ({st})"
                for cid, st in zip(sel_cands["candidate_id"], sel_cands.get("site_type", "Candidate"))
            ],
            "latitude": sel_cands["latitude"].astype(float),
            "longitude": sel_cands["longitude"].astype(float),
            "charger_type": "PROPOSED_CANDIDATE",
            "data_origin": sel_cands["data_origin"].astype(str) if "data_origin" in sel_cands.columns else "SYNTHETIC",
            "scenario_role": "PROPOSED_CANDIDATE_SYNTHETIC",
        }
    )

    combined = pd.concat([base, cand_rows], ignore_index=True)
    return combined, clean_selected


def _safe_diff(new_v: float | None, old_v: float | None, decimals: int = 2) -> float | None:
    if new_v is None or old_v is None or not (np.isfinite(new_v) and np.isfinite(old_v)):
        return None
    return round(float(new_v - old_v), decimals)


def _safe_rel_pct(new_v: float | None, old_v: float | None) -> float | None:
    if new_v is None or old_v is None or not (np.isfinite(new_v) and np.isfinite(old_v)):
        return None
    if abs(old_v) < 1e-12:
        return None
    return round(100.0 * (new_v - old_v) / abs(old_v), 2)


def compare_existing_vs_proposed(
    demand_gdf: gpd.GeoDataFrame,
    existing_stations_df: pd.DataFrame | gpd.GeoDataFrame,
    candidates_df: pd.DataFrame | gpd.GeoDataFrame | None,
    selected_candidate_ids: Sequence[str],
    distance_method: str = "haversine",
    threshold_km: float = 2.0,
    weight_field: str | None = "demand_score",
    projected_crs: str = CRS_PROJECTED,
    dataset_fingerprint: str = "",
    existing_distance_matrix: CoverageDistanceMatrix | None = None,
    proposed_distance_matrix: CoverageDistanceMatrix | None = None,
    road_graph: LocalRoadGraph | None = None,
    allow_osrm_network: bool = False,
    max_candidate_budget: int | None = None,
) -> ScenarioComparisonResult:
    """
    Compare Existing Synthetic Stations against S_proposed = S_existing U S_selected_candidates.

    Uses identical demand records, demand weights, distance method, threshold, and CRS across
    both scenarios, preventing double counting of demand cells or weights.
    """
    r_km = validate_threshold_km(threshold_km)
    combined_stations_df, clean_selected = _build_combined_station_table(
        existing_stations_df=existing_stations_df,
        candidates_df=candidates_df,
        selected_candidate_ids=selected_candidate_ids,
        max_budget=max_candidate_budget,
    )

    ex_mat = existing_distance_matrix
    if ex_mat is None:
        ex_mat = compute_coverage_distance_matrix(
            origins_df=demand_gdf,
            stations_df=existing_stations_df,
            method=distance_method,
            origin_id_col="cell_id",
            station_id_col="station_id",
            projected_crs=projected_crs,
            dataset_fingerprint=dataset_fingerprint,
            road_graph=road_graph,
            allow_osrm_network=allow_osrm_network,
        )

    if len(clean_selected) == 0:
        prop_mat = ex_mat
    elif proposed_distance_matrix is not None:
        prop_mat = proposed_distance_matrix
    else:
        prop_mat = compute_coverage_distance_matrix(
            origins_df=demand_gdf,
            stations_df=combined_stations_df,
            method=distance_method,
            origin_id_col="cell_id",
            station_id_col="station_id",
            projected_crs=projected_crs,
            dataset_fingerprint=f"{dataset_fingerprint}_{','.join(clean_selected)}",
            road_graph=road_graph,
            allow_osrm_network=allow_osrm_network,
        )

    ex_labels = (
        dict(zip(existing_stations_df["station_id"].astype(str), existing_stations_df["station_name"].astype(str)))
        if "station_name" in existing_stations_df.columns
        else None
    )
    prop_labels = dict(
        zip(combined_stations_df["station_id"].astype(str), combined_stations_df["station_name"].astype(str))
    )

    ex_eval = evaluate_coverage(
        demand_gdf=demand_gdf,
        stations_df=existing_stations_df,
        distance_matrix=ex_mat,
        threshold_km=r_km,
        weight_field=weight_field,
        station_labels=ex_labels,
    )
    prop_eval = evaluate_coverage(
        demand_gdf=demand_gdf,
        stations_df=combined_stations_df,
        distance_matrix=prop_mat,
        threshold_km=r_km,
        weight_field=weight_field,
        station_labels=prop_labels,
    )

    ex_metrics = compute_coverage_metrics(ex_eval)
    prop_metrics = compute_coverage_metrics(prop_eval)

    ex_df = ex_eval.cell_results_df.set_index("cell_id")
    pr_df = prop_eval.cell_results_df.set_index("cell_id")

    transitions: list[str] = []
    newly_covered: list[str] = []
    persisted_covered: list[str] = []
    still_uncovered: list[str] = []
    trans_rows: list[dict[str, Any]] = []

    for cid in ex_df.index:
        st_ex = str(ex_df.loc[cid, "coverage_status"])
        st_pr = str(pr_df.loc[cid, "coverage_status"])
        d_ex = ex_df.loc[cid, "nearest_distance_km"]
        d_pr = pr_df.loc[cid, "nearest_distance_km"]

        if st_pr == STATUS_UNAVAILABLE or st_ex == STATUS_UNAVAILABLE:
            t_label = "Routing Unavailable"
        elif st_ex != STATUS_COVERED and st_pr == STATUS_COVERED:
            t_label = "Newly Covered"
            newly_covered.append(str(cid))
        elif st_ex == STATUS_COVERED and st_pr == STATUS_COVERED:
            t_label = "Already Covered"
            persisted_covered.append(str(cid))
        elif st_pr == STATUS_UNREACHABLE:
            t_label = "Remains Unreachable"
            still_uncovered.append(str(cid))
        else:
            t_label = "Remains Uncovered"
            still_uncovered.append(str(cid))

        transitions.append(t_label)
        dist_imp = (
            round(float(d_ex - d_pr), 4)
            if pd.notna(d_ex) and pd.notna(d_pr)
            else np.nan
        )
        trans_rows.append(
            {
                "cell_id": str(cid),
                "latitude": float(pr_df.loc[cid, "latitude"]),
                "longitude": float(pr_df.loc[cid, "longitude"]),
                "zone_type": str(pr_df.loc[cid, "zone_type"]),
                "demand_weight": pr_df.loc[cid, "demand_weight"],
                "existing_status": st_ex,
                "proposed_status": st_pr,
                "scenario_transition": t_label,
                "existing_nearest_station": str(ex_df.loc[cid, "nearest_station_id"]),
                "proposed_nearest_station": str(pr_df.loc[cid, "nearest_station_id"]),
                "existing_distance_km": d_ex,
                "proposed_distance_km": d_pr,
                "distance_reduction_km": dist_imp,
            }
        )

    trans_df = pd.DataFrame(trans_rows)
    trans_gdf = demand_gdf[["cell_id", "geometry"]].merge(trans_df, on="cell_id", how="inner")
    trans_gdf = gpd.GeoDataFrame(trans_gdf, geometry="geometry", crs=demand_gdf.crs)

    count_gain_pp = _safe_diff(prop_metrics.count_coverage_pct, ex_metrics.count_coverage_pct, 2)
    weighted_gain_pp = _safe_diff(prop_metrics.demand_weighted_coverage_pct, ex_metrics.demand_weighted_coverage_pct, 2)
    uncov_reduction = _safe_diff(ex_metrics.uncovered_demand_weight, prop_metrics.uncovered_demand_weight, 2)

    comp_rows = [
        {
            "metric": "Active Stations (SYNTHETIC)",
            "existing": ex_eval.station_count,
            "proposed": prop_eval.station_count,
            "change": prop_eval.station_count - ex_eval.station_count,
            "change_type": "Absolute count (+candidates)",
            "relative_change_pct": _safe_rel_pct(float(prop_eval.station_count), float(ex_eval.station_count)),
        },
        {
            "metric": "Covered Demand Cells",
            "existing": ex_metrics.covered_cells,
            "proposed": prop_metrics.covered_cells,
            "change": prop_metrics.covered_cells - ex_metrics.covered_cells,
            "change_type": "Absolute cell count",
            "relative_change_pct": _safe_rel_pct(float(prop_metrics.covered_cells), float(ex_metrics.covered_cells)),
        },
        {
            "metric": "Uncovered Demand Cells",
            "existing": ex_metrics.uncovered_cells,
            "proposed": prop_metrics.uncovered_cells,
            "change": prop_metrics.uncovered_cells - ex_metrics.uncovered_cells,
            "change_type": "Absolute cell count",
            "relative_change_pct": _safe_rel_pct(float(prop_metrics.uncovered_cells), float(ex_metrics.uncovered_cells)),
        },
        {
            "metric": "Count-Based Coverage (%)",
            "existing": ex_metrics.count_coverage_pct,
            "proposed": prop_metrics.count_coverage_pct,
            "change": count_gain_pp,
            "change_type": "Percentage points (pp)",
            "relative_change_pct": _safe_rel_pct(prop_metrics.count_coverage_pct, ex_metrics.count_coverage_pct),
        },
        {
            "metric": "Demand-Weighted Coverage (% SYNTHETIC)",
            "existing": ex_metrics.demand_weighted_coverage_pct,
            "proposed": prop_metrics.demand_weighted_coverage_pct,
            "change": weighted_gain_pp,
            "change_type": "Percentage points (pp)",
            "relative_change_pct": _safe_rel_pct(
                prop_metrics.demand_weighted_coverage_pct, ex_metrics.demand_weighted_coverage_pct
            ),
        },
        {
            "metric": "Uncovered Demand Weight (SYNTHETIC)",
            "existing": ex_metrics.uncovered_demand_weight,
            "proposed": prop_metrics.uncovered_demand_weight,
            "change": _safe_diff(prop_metrics.uncovered_demand_weight, ex_metrics.uncovered_demand_weight, 2),
            "change_type": "Absolute weight change",
            "relative_change_pct": _safe_rel_pct(
                prop_metrics.uncovered_demand_weight, ex_metrics.uncovered_demand_weight
            ),
        },
        {
            "metric": "Mean Nearest Distance (km)",
            "existing": ex_metrics.mean_nearest_km,
            "proposed": prop_metrics.mean_nearest_km,
            "change": _safe_diff(prop_metrics.mean_nearest_km, ex_metrics.mean_nearest_km, 3),
            "change_type": "Absolute (km)",
            "relative_change_pct": _safe_rel_pct(prop_metrics.mean_nearest_km, ex_metrics.mean_nearest_km),
        },
        {
            "metric": "Median Nearest Distance (km)",
            "existing": ex_metrics.median_nearest_km,
            "proposed": prop_metrics.median_nearest_km,
            "change": _safe_diff(prop_metrics.median_nearest_km, ex_metrics.median_nearest_km, 3),
            "change_type": "Absolute (km)",
            "relative_change_pct": _safe_rel_pct(prop_metrics.median_nearest_km, ex_metrics.median_nearest_km),
        },
        {
            "metric": "P90 Nearest Distance (km)",
            "existing": ex_metrics.p90_nearest_km,
            "proposed": prop_metrics.p90_nearest_km,
            "change": _safe_diff(prop_metrics.p90_nearest_km, ex_metrics.p90_nearest_km, 3),
            "change_type": "Absolute (km)",
            "relative_change_pct": _safe_rel_pct(prop_metrics.p90_nearest_km, ex_metrics.p90_nearest_km),
        },
    ]

    return ScenarioComparisonResult(
        existing_eval=ex_eval,
        proposed_eval=prop_eval,
        existing_metrics=ex_metrics,
        proposed_metrics=prop_metrics,
        selected_candidate_ids=clean_selected,
        proposed_station_count=prop_eval.station_count,
        newly_covered_cell_ids=newly_covered,
        persisted_covered_cell_ids=persisted_covered,
        still_uncovered_cell_ids=still_uncovered,
        cell_transition_df=trans_df,
        cell_transition_gdf=trans_gdf,
        comparison_table_df=pd.DataFrame(comp_rows),
        count_coverage_gain_pp=count_gain_pp,
        weighted_coverage_gain_pp=weighted_gain_pp,
        uncovered_weight_reduction=uncov_reduction,
        proposed_stations_df=combined_stations_df,
    )


def compute_coverage_sensitivity(
    demand_gdf: gpd.GeoDataFrame,
    existing_stations_df: pd.DataFrame | gpd.GeoDataFrame,
    existing_distance_matrix: CoverageDistanceMatrix,
    thresholds_km: Sequence[float] = (0.5, 1.0, 2.0, 3.0, 5.0),
    weight_field: str | None = "demand_score",
    proposed_stations_df: pd.DataFrame | gpd.GeoDataFrame | None = None,
    proposed_distance_matrix: CoverageDistanceMatrix | None = None,
) -> SensitivityCurveResult:
    """
    Compute count-based and demand-weighted coverage across multiple thresholds C(R).

    Uses a fixed distance matrix per scenario so C(R) is monotonically non-decreasing in R
    when all pairs are evaluated.
    """
    if not thresholds_km or len(thresholds_km) == 0:
        raise AnalysisValidationError("Provide at least one positive threshold for sensitivity analysis.")
    clean_radii = sorted(set(validate_threshold_km(r) for r in thresholds_km))

    has_prop = proposed_stations_df is not None and proposed_distance_matrix is not None
    rows: list[dict[str, Any]] = []
    weighted_avail = False

    for r_km in clean_radii:
        ex_ev = evaluate_coverage(
            demand_gdf=demand_gdf,
            stations_df=existing_stations_df,
            distance_matrix=existing_distance_matrix,
            threshold_km=r_km,
            weight_field=weight_field,
        )
        ex_met = compute_coverage_metrics(ex_ev)
        weighted_avail = weighted_avail or ex_met.weighted_coverage_available
        rows.append(
            {
                "scenario": "Existing Stations (SYNTHETIC)",
                "threshold_km": r_km,
                "covered_cells": ex_met.covered_cells,
                "uncovered_cells": ex_met.uncovered_cells,
                "count_coverage_pct": ex_met.count_coverage_pct,
                "demand_weighted_coverage_pct": ex_met.demand_weighted_coverage_pct,
                "uncovered_demand_weight": ex_met.uncovered_demand_weight,
            }
        )

        if has_prop and proposed_stations_df is not None and proposed_distance_matrix is not None:
            pr_ev = evaluate_coverage(
                demand_gdf=demand_gdf,
                stations_df=proposed_stations_df,
                distance_matrix=proposed_distance_matrix,
                threshold_km=r_km,
                weight_field=weight_field,
            )
            pr_met = compute_coverage_metrics(pr_ev)
            rows.append(
                {
                    "scenario": "Proposed Union (SYNTHETIC)",
                    "threshold_km": r_km,
                    "covered_cells": pr_met.covered_cells,
                    "uncovered_cells": pr_met.uncovered_cells,
                    "count_coverage_pct": pr_met.count_coverage_pct,
                    "demand_weighted_coverage_pct": pr_met.demand_weighted_coverage_pct,
                    "uncovered_demand_weight": pr_met.uncovered_demand_weight,
                }
            )

    return SensitivityCurveResult(
        curve_df=pd.DataFrame(rows),
        thresholds_km=clean_radii,
        has_proposed=has_prop,
        distance_method=existing_distance_matrix.method,
        weight_field=weight_field,
        weighted_available=weighted_avail,
    )
