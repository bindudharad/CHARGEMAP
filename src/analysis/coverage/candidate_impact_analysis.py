"""Single-candidate marginal impact analysis against the existing baseline."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.coverage.coverage_distance_service import (
    PAIR_AVAILABLE,
    CoverageDistanceMatrix,
    LocalRoadGraph,
    compute_coverage_distance_matrix,
)
from src.analysis.coverage.coverage_engine import (
    STATUS_COVERED,
    STATUS_UNAVAILABLE,
    CoverageEvaluationResult,
    evaluate_coverage,
    validate_threshold_km,
)
from src.analysis.coverage.coverage_metrics import compute_coverage_metrics
from src.utils.constants import CRS_PROJECTED


@dataclass
class CandidateImpactResult:
    """Ranked single-candidate marginal coverage contributions over the existing baseline."""

    impact_df: pd.DataFrame
    baseline_covered_cells: int
    baseline_count_coverage_pct: float | None
    baseline_weighted_coverage_pct: float | None
    threshold_km: float
    distance_method: str
    ranking_basis: str
    limitation_note: str


def compute_candidate_marginal_impacts(
    demand_gdf,
    existing_stations_df: pd.DataFrame,
    candidates_df: pd.DataFrame,
    existing_eval: CoverageEvaluationResult,
    threshold_km: float | None = None,
    distance_method: str | None = None,
    weight_field: str | None = "demand_score",
    projected_crs: str = CRS_PROJECTED,
    dataset_fingerprint: str = "",
    candidate_distance_matrix: CoverageDistanceMatrix | None = None,
    existing_to_candidate_matrix: CoverageDistanceMatrix | None = None,
    road_graph: LocalRoadGraph | None = None,
    allow_osrm_network: bool = False,
    sort_by: str = "additional_covered_weight",
) -> CandidateImpactResult:
    """
    Estimate each candidate site's individual marginal impact when added to the existing baseline.

    Important limitation: single-candidate impacts are evaluated independently against the
    same baseline and MUST NOT be summed directly when selecting multiple candidates because
    two candidates may cover overlapping demand cells.
    """
    if candidates_df is None or len(candidates_df) == 0:
        raise AnalysisValidationError("Candidate location dataset is empty or missing.")

    r_km = validate_threshold_km(threshold_km if threshold_km is not None else existing_eval.threshold_km)
    method = distance_method or existing_eval.distance_method

    cand_mat = candidate_distance_matrix
    if cand_mat is None:
        cand_mat = compute_coverage_distance_matrix(
            origins_df=demand_gdf,
            stations_df=candidates_df,
            method=method,
            origin_id_col="cell_id",
            station_id_col="candidate_id",
            projected_crs=projected_crs,
            dataset_fingerprint=f"{dataset_fingerprint}_CANDS",
            road_graph=road_graph,
            allow_osrm_network=allow_osrm_network,
        )

    # Distance from each candidate to nearest existing station (using selected method when available)
    if existing_to_candidate_matrix is not None:
        stn_cand_mat = existing_to_candidate_matrix
    elif existing_stations_df is not None and len(existing_stations_df) > 0:
        stn_cand_mat = compute_coverage_distance_matrix(
            origins_df=candidates_df,
            stations_df=existing_stations_df,
            method=method if method in ("haversine", "euclidean", "road_network_local") else "haversine",
            origin_id_col="candidate_id",
            station_id_col="station_id",
            projected_crs=projected_crs,
            dataset_fingerprint=f"{dataset_fingerprint}_CAND_TO_STN",
            road_graph=road_graph,
            allow_osrm_network=False,
        )
    else:
        stn_cand_mat = None

    base_metrics = compute_coverage_metrics(existing_eval)
    base_df = existing_eval.cell_results_df
    cell_ids = base_df["cell_id"].astype(str).tolist()
    base_status = base_df["coverage_status"].to_numpy(dtype=object)
    base_covered = base_status == STATUS_COVERED
    base_uncovered_eval = (base_status != STATUS_COVERED) & (base_status != STATUS_UNAVAILABLE)

    has_weights = existing_eval.weight_status.available
    weights_arr = (
        pd.to_numeric(base_df["demand_weight"], errors="coerce").to_numpy(dtype=float)
        if has_weights
        else np.zeros(len(base_df), dtype=float)
    )
    total_w = float(np.sum(weights_arr[base_status != STATUS_UNAVAILABLE])) if has_weights else 0.0
    n_eval = int(np.sum(base_status != STATUS_UNAVAILABLE))

    # Determine relative high-demand cutoff on baseline demand weights (67th percentile)
    if has_weights and len(weights_arr) > 0:
        high_cut = float(np.percentile(weights_arr, 66.67))
        high_mask = weights_arr >= high_cut
    else:
        high_mask = np.zeros(len(base_df), dtype=bool)

    dist_mat = cand_mat.matrix_km.reindex(index=cell_ids)
    stat_mat = cand_mat.status_matrix.reindex(index=cell_ids)

    rows: list[dict[str, Any]] = []
    for _, c_row in candidates_df.iterrows():
        cid = str(c_row["candidate_id"])
        if cid not in dist_mat.columns:
            continue

        c_dists = dist_mat[cid].to_numpy(dtype=float)
        c_stats = stat_mat[cid].to_numpy(dtype=object)
        c_covers = (c_stats == PAIR_AVAILABLE) & np.isfinite(c_dists) & (c_dists <= r_km)

        # Only cells NOT already covered in baseline can be newly covered
        newly_cov_mask = base_uncovered_eval & c_covers
        new_cell_count = int(np.sum(newly_cov_mask))
        new_high_count = int(np.sum(newly_cov_mask & high_mask)) if has_weights else 0

        if has_weights and total_w > 0.0:
            add_weight = round(float(np.sum(weights_arr[newly_cov_mask])), 2)
            w_gain_pp = round(100.0 * add_weight / total_w, 2)
        else:
            add_weight = np.nan
            w_gain_pp = np.nan

        count_gain_pp = round(100.0 * new_cell_count / n_eval, 2) if n_eval > 0 else np.nan

        nearest_ex_km = np.nan
        if stn_cand_mat is not None and cid in stn_cand_mat.matrix_km.index:
            s_vals = stn_cand_mat.matrix_km.loc[cid].dropna().to_numpy(dtype=float)
            s_vals = s_vals[np.isfinite(s_vals)]
            if s_vals.size > 0:
                nearest_ex_km = round(float(np.min(s_vals)), 3)

        rows.append(
            {
                "candidate_id": cid,
                "latitude": float(c_row["latitude"]),
                "longitude": float(c_row["longitude"]),
                "associated_cell_id": str(c_row.get("associated_cell_id", "N/A")),
                "site_type": str(c_row.get("site_type", "SYNTHETIC Candidate")),
                "distance_to_nearest_existing_km": nearest_ex_km,
                "newly_covered_cells": new_cell_count,
                "count_coverage_gain_pp": count_gain_pp,
                "additional_covered_weight": add_weight,
                "weighted_coverage_gain_pp": w_gain_pp,
                "newly_covered_high_demand_cells": new_high_count,
                "baseline_covered_cells": int(np.sum(base_covered)),
                "combined_covered_cells": int(np.sum(base_covered | c_covers)),
                "data_provenance": str(c_row.get("data_origin", "SYNTHETIC")),
            }
        )

    out_df = pd.DataFrame(rows)
    sort_cols_map = {
        "additional_covered_weight": (["additional_covered_weight", "newly_covered_cells", "distance_to_nearest_existing_km"], [False, False, False]),
        "newly_covered_cells": (["newly_covered_cells", "additional_covered_weight", "distance_to_nearest_existing_km"], [False, False, False]),
        "distance_to_nearest_existing_km": (["distance_to_nearest_existing_km", "additional_covered_weight"], [False, False]),
    }
    s_cols, s_asc = sort_cols_map.get(
        sort_by,
        (["additional_covered_weight", "newly_covered_cells"], [False, False]),
    )
    valid_s_cols = [c for c in s_cols if c in out_df.columns and not out_df[c].isna().all()]
    if len(out_df) > 0 and valid_s_cols:
        out_df = out_df.sort_values(
            by=valid_s_cols, ascending=s_asc[: len(valid_s_cols)], na_position="last"
        ).reset_index(drop=True)
        out_df.insert(0, "impact_rank", np.arange(1, len(out_df) + 1))

    limitation = (
        "Single-candidate marginal impact against the existing baseline. Because nearby candidates "
        "may serve overlapping grid cells, individual gains CANNOT be added together — use the "
        "Existing vs. Proposed union scenario to evaluate combinations accurately. "
        "This ranking is exploratory and NOT a global location-allocation optimization solution."
    )

    return CandidateImpactResult(
        impact_df=out_df,
        baseline_covered_cells=base_metrics.covered_cells,
        baseline_count_coverage_pct=base_metrics.count_coverage_pct,
        baseline_weighted_coverage_pct=base_metrics.demand_weighted_coverage_pct,
        threshold_km=r_km,
        distance_method=method,
        ranking_basis=sort_by,
        limitation_note=limitation,
    )
