"""Station-budget P and coverage-threshold R sensitivity analyses using separate MCLP solves."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Sequence

import numpy as np
import pandas as pd

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.coverage.coverage_distance_service import LocalRoadGraph
from src.optimization.coverage_matrix import (
    OptimizationCoverageInputs,
    build_optimization_coverage_inputs,
)
from src.optimization.mclp_model import MCLPConfig, solve_mclp
from src.optimization.optimization_data import OptimizationWorkspace
from src.optimization.solution_validator import verify_mclp_solution


@dataclass
class BudgetSensitivityResult:
    """Results from solving independent MCLP models across station budgets P."""

    curve_df: pd.DataFrame
    distance_method: str
    threshold_km: float
    weight_field: str
    baseline_count_coverage_pct: float
    baseline_weighted_coverage_pct: float
    baseline_uncovered_weight: float
    reused_coverage_matrix: bool
    note: str


@dataclass
class ThresholdSensitivityResult:
    """Results from rebuilding matrices and solving independent MCLP models across thresholds R."""

    curve_df: pd.DataFrame
    station_budget_p: int
    distance_method: str
    weight_field: str
    note: str


def run_budget_sensitivity(
    opt_ws: OptimizationWorkspace,
    cov_inputs: OptimizationCoverageInputs,
    budgets_p: Sequence[int],
    base_config: MCLPConfig | None = None,
) -> BudgetSensitivityResult:
    """
    Solve separate MCLP optimization models across station budgets P.

    Reuses the pre-validated distance and binary coverage matrix cov_inputs without altering R
    or reusing another budget's solver outputs.
    """
    clean_p = sorted(set(int(p) for p in budgets_p))
    if not clean_p:
        raise AnalysisValidationError("Provide at least one station budget P for sensitivity analysis.")
    max_avail = len(cov_inputs.eligible_candidate_ids)
    clean_p = [p for p in clean_p if 0 <= p <= max_avail]
    if not clean_p:
        raise AnalysisValidationError(
            f"All requested budgets exceed available eligible candidate count ({max_avail})."
        )

    b_vec = cov_inputs.b_existing
    w_vec = cov_inputs.demand_weights
    n_cells = len(cov_inputs.demand_ids)
    total_w = float(np.sum(w_vec))
    base_cov_cells = int(np.sum(b_vec == 1))
    base_cov_w = float(np.sum(w_vec[b_vec == 1]))
    base_uncov_w = float(total_w - base_cov_w)
    base_count_pct = round(100.0 * base_cov_cells / n_cells, 2) if n_cells > 0 else 0.0
    base_w_pct = round(100.0 * base_cov_w / total_w, 2) if total_w > 0 else 0.0

    cfg_template = base_config or MCLPConfig()
    rows: list[dict[str, Any]] = []
    prev_w: float | None = None

    for p_val in clean_p:
        cfg_p = replace(cfg_template, max_stations_p=p_val)
        res = solve_mclp(opt_ws, cov_inputs, cfg_p)
        val = verify_mclp_solution(opt_ws, cov_inputs, res)

        if res.is_feasible and val.passed:
            new_cells = val.recomputed_newly_covered_cells
            new_w = val.recomputed_newly_covered_weight
            opt_cells = base_cov_cells + new_cells
            opt_w = base_cov_w + new_w
            opt_count_pct = round(100.0 * opt_cells / n_cells, 2) if n_cells > 0 else 0.0
            opt_w_pct = round(100.0 * opt_w / total_w, 2) if total_w > 0 else 0.0
            uncov_w = round(max(0.0, total_w - opt_w), 2)
            marginal_gain = round(new_w - prev_w, 2) if prev_w is not None else round(new_w, 2)
            prev_w = new_w
        else:
            new_cells = 0
            new_w = 0.0
            opt_cells = base_cov_cells
            opt_count_pct = None
            opt_w_pct = None
            uncov_w = None
            marginal_gain = None

        rows.append(
            {
                "budget_p": p_val,
                "selected_count": len(res.selected_candidate_ids),
                "selected_candidate_ids": ", ".join(res.selected_candidate_ids) if res.selected_candidate_ids else "None",
                "solver_status": res.solver_status,
                "is_optimal": res.is_optimal,
                "validation_passed": val.passed,
                "newly_covered_cells": new_cells,
                "objective_newly_covered_weight": round(new_w, 2) if res.is_feasible else None,
                "marginal_gain_over_prev_p": marginal_gain,
                "optimized_covered_cells": opt_cells if res.is_feasible else None,
                "optimized_count_coverage_pct": opt_count_pct,
                "optimized_weighted_coverage_pct": opt_w_pct,
                "remaining_uncovered_weight": uncov_w,
                "runtime_sec": res.runtime_sec,
            }
        )

    return BudgetSensitivityResult(
        curve_df=pd.DataFrame(rows),
        distance_method=cov_inputs.distance_method,
        threshold_km=cov_inputs.threshold_km,
        weight_field="equal_weights" if opt_ws.equal_weights else str(opt_ws.weight_field),
        baseline_count_coverage_pct=base_count_pct,
        baseline_weighted_coverage_pct=base_w_pct,
        baseline_uncovered_weight=round(base_uncov_w, 2),
        reused_coverage_matrix=True,
        note=(
            "Each budget P runs an independent PuLP optimization reusing the same pairwise distance & "
            "coverage eligibility matrix for the fixed threshold R. Marginal gains typically diminish as "
            "high-demand uncovered pockets become saturated."
        ),
    )


def run_threshold_sensitivity(
    opt_ws: OptimizationWorkspace,
    thresholds_km: Sequence[float],
    station_budget_p: int = 5,
    distance_method: str = "haversine",
    base_config: MCLPConfig | None = None,
    road_graph: LocalRoadGraph | None = None,
    allow_osrm_network: bool = False,
) -> ThresholdSensitivityResult:
    """
    For each threshold R, rebuild baseline & candidate coverage matrices and solve a fresh MCLP model.
    """
    clean_r = sorted(set(float(r) for r in thresholds_km if float(r) > 0.0))
    if not clean_r:
        raise AnalysisValidationError("Provide at least one positive coverage threshold (km).")

    cfg_template = replace(base_config or MCLPConfig(), max_stations_p=int(station_budget_p))
    rows: list[dict[str, Any]] = []

    for r_km in clean_r:
        cov_r = build_optimization_coverage_inputs(
            opt_ws=opt_ws,
            threshold_km=r_km,
            distance_method=distance_method,
            road_graph=road_graph,
            allow_osrm_network=allow_osrm_network,
            use_cache=True,
        )
        res_r = solve_mclp(opt_ws, cov_r, cfg_template)
        val_r = verify_mclp_solution(opt_ws, cov_r, res_r)

        b_vec = cov_r.b_existing
        w_vec = cov_r.demand_weights
        n_cells = len(cov_r.demand_ids)
        total_w = float(np.sum(w_vec))
        base_cov_c = int(np.sum(b_vec == 1))
        base_cov_w = float(np.sum(w_vec[b_vec == 1]))
        base_c_pct = round(100.0 * base_cov_c / n_cells, 2) if n_cells > 0 else 0.0
        base_w_pct = round(100.0 * base_cov_w / total_w, 2) if total_w > 0 else 0.0

        if res_r.is_feasible and val_r.passed:
            new_c = val_r.recomputed_newly_covered_cells
            new_w = val_r.recomputed_newly_covered_weight
            opt_c_pct = round(100.0 * (base_cov_c + new_c) / n_cells, 2) if n_cells > 0 else 0.0
            opt_w_pct = round(100.0 * (base_cov_w + new_w) / total_w, 2) if total_w > 0 else 0.0
            gain_pp = round(opt_w_pct - base_w_pct, 2)
        else:
            new_c = 0
            new_w = None
            opt_c_pct = None
            opt_w_pct = None
            gain_pp = None

        rows.append(
            {
                "threshold_km": r_km,
                "existing_count_coverage_pct": base_c_pct,
                "existing_weighted_coverage_pct": base_w_pct,
                "optimized_count_coverage_pct": opt_c_pct,
                "optimized_weighted_coverage_pct": opt_w_pct,
                "weighted_coverage_gain_pp": gain_pp,
                "newly_covered_cells": new_c,
                "newly_covered_weight": round(new_w, 2) if new_w is not None else None,
                "selected_candidate_ids": ", ".join(res_r.selected_candidate_ids) if res_r.selected_candidate_ids else "None",
                "solver_status": res_r.solver_status,
                "is_optimal": res_r.is_optimal,
                "validation_passed": val_r.passed,
                "runtime_sec": res_r.runtime_sec,
            }
        )

    return ThresholdSensitivityResult(
        curve_df=pd.DataFrame(rows),
        station_budget_p=int(station_budget_p),
        distance_method=distance_method,
        weight_field="equal_weights" if opt_ws.equal_weights else str(opt_ws.weight_field),
        note=(
            "Every threshold step rebuilds both the baseline vector b_i and candidate matrix a_{ij} from exact "
            "distances and solves an independent PuLP optimization. Selected sites may shift as catchments expand."
        ),
    )
