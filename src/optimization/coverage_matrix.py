"""Existing coverage baseline & candidate-demand binary coverage matrix builder."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.coverage.area_coverage_service import compute_geographical_area_coverage
from src.analysis.coverage.coverage_distance_service import (
    PAIR_AVAILABLE,
    PAIR_UNAVAILABLE,
    PAIR_UNREACHABLE,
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
from src.analysis.coverage.coverage_metrics import CoverageMetricsReport, compute_coverage_metrics
from src.optimization.optimization_data import OptimizationWorkspace


_OPT_MATRIX_CACHE: dict[tuple[Any, ...], "OptimizationCoverageInputs"] = {}


def clear_optimization_cache() -> None:
    """Clear cached optimization baseline and candidate coverage matrices."""
    _OPT_MATRIX_CACHE.clear()


@dataclass
class OptimizationCoverageInputs:
    """Verified baseline existing coverage and pairwise candidate-demand coverage matrix a_{ij}."""

    distance_method: str
    distance_method_label: str
    threshold_km: float
    demand_ids: list[str]
    eligible_candidate_ids: list[str]
    all_candidate_ids: list[str]
    demand_weights: np.ndarray
    b_existing: np.ndarray  # shape (n_i,), 1 if existing covers cell i else 0
    existing_eval: CoverageEvaluationResult
    existing_metrics: CoverageMetricsReport
    existing_area_coverage_pct: float | None
    candidate_distance_matrix: CoverageDistanceMatrix
    existing_distance_matrix: CoverageDistanceMatrix
    a_matrix: np.ndarray  # shape (n_i, n_j_eligible) binary 0/1
    a_matrix_df: pd.DataFrame
    candidate_to_candidate_km: np.ndarray  # shape (n_j_eligible, n_j_eligible)
    evaluated_subset_only: bool
    completeness_note: str
    from_cache: bool = False


def build_optimization_coverage_inputs(
    opt_ws: OptimizationWorkspace,
    threshold_km: float = 2.0,
    distance_method: str = "haversine",
    road_graph: LocalRoadGraph | None = None,
    allow_osrm_network: bool = False,
    allow_evaluated_subset: bool = False,
    use_cache: bool = True,
) -> OptimizationCoverageInputs:
    """
    Compute existing baseline coverage indicators b_i and binary candidate-demand coverage a_{ij}.

    Reuses src.analysis.coverage distance & evaluation engines without silent fallback.
    Distinguishes UNAVAILABLE pairs from distances > R and blocks incomplete runs unless
    explicitly evaluated on the complete subset.
    """
    r_km = validate_threshold_km(threshold_km)
    elig_ids = list(opt_ws.eligible_candidate_ids)
    all_cand_ids = opt_ws.candidates_gdf["candidate_id"].astype(str).tolist()
    demand_ids = opt_ws.demand_gdf["cell_id"].astype(str).tolist()

    cache_key = (
        opt_ws.dataset_fingerprint,
        distance_method,
        round(r_km, 6),
        tuple(elig_ids),
        bool(opt_ws.equal_weights),
        opt_ws.weight_field,
        bool(allow_osrm_network),
        bool(allow_evaluated_subset),
    )
    if use_cache and cache_key in _OPT_MATRIX_CACHE:
        cached = _OPT_MATRIX_CACHE[cache_key]
        cached.from_cache = True
        return cached

    # 1. Existing station distance matrix & baseline evaluation
    eval_weight_col = opt_ws.weight_field
    temp_demand_gdf = opt_ws.demand_gdf.copy()
    if opt_ws.equal_weights:
        eval_weight_col = "_opt_equal_weight"
        temp_demand_gdf[eval_weight_col] = 1.0

    existing_dist_mat = compute_coverage_distance_matrix(
        origins_df=temp_demand_gdf,
        stations_df=opt_ws.stations_gdf,
        method=distance_method,
        origin_id_col="cell_id",
        station_id_col="station_id",
        projected_crs=opt_ws.projected_crs,
        dataset_fingerprint=f"{opt_ws.dataset_fingerprint}_OPT_EXISTING",
        road_graph=road_graph,
        allow_osrm_network=allow_osrm_network,
    )

    existing_eval = evaluate_coverage(
        demand_gdf=temp_demand_gdf,
        stations_df=opt_ws.stations_gdf,
        distance_matrix=existing_dist_mat,
        threshold_km=r_km,
        weight_field=eval_weight_col,
        station_id_col="station_id",
    )
    existing_metrics = compute_coverage_metrics(existing_eval)

    area_cov_pct: float | None = None
    if opt_ws.boundary_gdf is not None and distance_method in ("haversine", "euclidean"):
        try:
            area_res = compute_geographical_area_coverage(
                boundary_gdf=opt_ws.boundary_gdf,
                stations_df_or_gdf=opt_ws.stations_gdf,
                radius_km=r_km,
                projected_crs=opt_ws.projected_crs,
            )
            area_cov_pct = area_res.area_coverage_pct
        except Exception:
            area_cov_pct = None

    # 2. Candidate-to-demand distance matrix (ordered across eligible candidates)
    cand_elig_gdf = (
        opt_ws.candidates_gdf.set_index("candidate_id")
        .loc[elig_ids]
        .reset_index()
    )
    cand_dist_mat = compute_coverage_distance_matrix(
        origins_df=temp_demand_gdf,
        stations_df=cand_elig_gdf,
        method=distance_method,
        origin_id_col="cell_id",
        station_id_col="candidate_id",
        projected_crs=opt_ws.projected_crs,
        dataset_fingerprint=f"{opt_ws.dataset_fingerprint}_OPT_CANDS",
        road_graph=road_graph,
        allow_osrm_network=allow_osrm_network,
    )

    # Validate availability — never treat UNAVAILABLE as > threshold R
    stn_unavail = int(existing_dist_mat.unavailable_pairs)
    cand_unavail = int(cand_dist_mat.unavailable_pairs)
    if (stn_unavail > 0 or cand_unavail > 0) and not allow_evaluated_subset:
        raise AnalysisValidationError(
            f"Distance matrix for '{distance_method}' is incomplete "
            f"(existing unavailable pairs: {stn_unavail}, candidate unavailable pairs: {cand_unavail}). "
            "Switch to Haversine / Euclidean / Local OSM Road Graph or explicitly opt into the evaluated subset."
        )

    # Also enforce row alignment & build binary b_existing and a_matrix
    ex_cell_df = existing_eval.cell_results_df.set_index("cell_id").loc[demand_ids].reset_index()
    unavail_cells = int((ex_cell_df["coverage_status"] == STATUS_UNAVAILABLE).sum())
    if unavail_cells > 0 and not allow_evaluated_subset:
        raise AnalysisValidationError(
            f"{unavail_cells} demand cell(s) have UNAVAILABLE baseline distance status; "
            "cannot treat unavailable distances as uncovered."
        )

    # Filter to evaluated subset if explicitly enabled and needed
    cand_d_aligned = cand_dist_mat.matrix_km.loc[demand_ids, elig_ids].to_numpy(dtype=float)
    cand_s_aligned = cand_dist_mat.status_matrix.loc[demand_ids, elig_ids].to_numpy(dtype=object)

    if allow_evaluated_subset and (stn_unavail > 0 or cand_unavail > 0):
        row_ok = (ex_cell_df["coverage_status"] != STATUS_UNAVAILABLE).to_numpy() & np.all(
            cand_s_aligned != PAIR_UNAVAILABLE, axis=1
        )
        if not np.any(row_ok):
            raise AnalysisValidationError(
                "No demand cell has complete baseline and candidate route availability."
            )
        keep_idx = np.where(row_ok)[0]
        demand_ids = [demand_ids[i] for i in keep_idx]
        ex_cell_df = ex_cell_df.iloc[keep_idx].reset_index(drop=True)
        cand_d_aligned = cand_d_aligned[keep_idx]
        cand_s_aligned = cand_s_aligned[keep_idx]
        weights_out = opt_ws.demand_weights[keep_idx]
        subset_only = True
        comp_note = (
            f"Evaluated subset mode: {len(demand_ids)} of {len(opt_ws.demand_gdf)} cells had "
            "complete route availability."
        )
    else:
        weights_out = opt_ws.demand_weights.copy()
        subset_only = False
        unreach_n = int(existing_dist_mat.unreachable_pairs) + int(cand_dist_mat.unreachable_pairs)
        comp_note = (
            f"Complete evaluation across {len(demand_ids)} cells × {len(elig_ids)} eligible candidates"
            + (f" ({unreach_n} unreachable road-network pairs marked not covered)." if unreach_n else ".")
        )

    b_existing = np.where(ex_cell_df["coverage_status"] == STATUS_COVERED, 1, 0).astype(int)

    # Binary coverage matrix a_{ij}: 1 iff pair is AVAILABLE and d_{ij} <= R
    # Note: UNREACHABLE pairs receive a_{ij} = 0 (genuinely unreachable within road graph)
    a_matrix = np.where(
        (cand_s_aligned == PAIR_AVAILABLE) & np.isfinite(cand_d_aligned) & (cand_d_aligned <= r_km),
        1,
        0,
    ).astype(int)

    a_df = pd.DataFrame(a_matrix, index=demand_ids, columns=elig_ids)

    # Candidate-to-candidate distance matrix (km) for optional min separation constraint
    c2c_method = distance_method if distance_method in ("haversine", "euclidean", "road_network_local") else "euclidean"
    c2c_mat = compute_coverage_distance_matrix(
        origins_df=cand_elig_gdf,
        stations_df=cand_elig_gdf,
        method=c2c_method,
        origin_id_col="candidate_id",
        station_id_col="candidate_id",
        projected_crs=opt_ws.projected_crs,
        dataset_fingerprint=f"{opt_ws.dataset_fingerprint}_OPT_C2C",
        road_graph=road_graph,
    )
    c2c_km = c2c_mat.matrix_km.loc[elig_ids, elig_ids].to_numpy(dtype=float)

    result = OptimizationCoverageInputs(
        distance_method=distance_method,
        distance_method_label=cand_dist_mat.method_label,
        threshold_km=r_km,
        demand_ids=demand_ids,
        eligible_candidate_ids=elig_ids,
        all_candidate_ids=all_cand_ids,
        demand_weights=weights_out,
        b_existing=b_existing,
        existing_eval=existing_eval,
        existing_metrics=existing_metrics,
        existing_area_coverage_pct=area_cov_pct,
        candidate_distance_matrix=cand_dist_mat,
        existing_distance_matrix=existing_dist_mat,
        a_matrix=a_matrix,
        a_matrix_df=a_df,
        candidate_to_candidate_km=c2c_km,
        evaluated_subset_only=subset_only,
        completeness_note=comp_note,
        from_cache=False,
    )
    if use_cache:
        if len(_OPT_MATRIX_CACHE) > 64:
            _OPT_MATRIX_CACHE.clear()
        _OPT_MATRIX_CACHE[cache_key] = result
    return result
