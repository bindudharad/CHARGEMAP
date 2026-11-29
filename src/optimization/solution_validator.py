"""Independent solution verification, scenario comparison, and candidate explainability."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Sequence
import uuid

import numpy as np
import pandas as pd

from src.analysis.coverage.coverage_distance_service import PAIR_AVAILABLE
from src.analysis.coverage.coverage_engine import STATUS_COVERED
from src.analysis.coverage.scenario_comparison import ScenarioComparisonResult, compare_existing_vs_proposed
from src.optimization.coverage_matrix import OptimizationCoverageInputs
from src.optimization.mclp_model import (
    GreedyCoverageResult,
    MCLPConfig,
    MCLPModelResult,
    run_greedy_max_coverage,
)
from src.optimization.optimization_data import OptimizationWorkspace


@dataclass
class SolutionValidationReport:
    """Independent post-solve verification report for an MCLP solution."""

    passed: bool
    checks: list[dict[str, Any]]
    recomputed_newly_covered_cells: int
    recomputed_newly_covered_weight: float
    recomputed_total_covered_cells: int
    model_objective_value: float | None
    objective_diff: float | None
    failure_reasons: list[str] = field(default_factory=list)


@dataclass
class OptimizationRunBundle:
    """Complete verified optimization run: model result, validation, scenario comparison, and explainability."""

    run_id: str
    timestamp_utc: str
    model_result: MCLPModelResult
    validation_report: SolutionValidationReport
    scenario_comparison: ScenarioComparisonResult | None
    candidate_assessment_df: pd.DataFrame
    selected_candidates_df: pd.DataFrame
    demand_assignments_df: pd.DataFrame
    greedy_comparison: GreedyCoverageResult | None
    metadata: dict[str, Any]


def verify_mclp_solution(
    opt_ws: OptimizationWorkspace,
    cov_inputs: OptimizationCoverageInputs,
    model_result: MCLPModelResult,
    integrality_tol: float = 1e-6,
    objective_tol: float = 1e-2,
) -> SolutionValidationReport:
    """
    Independently verify binary integrality, selected IDs, constraints, and objective value.

    Never returns passed=True if the solver failed, variables are fractional, constraints
    fail, or independent recomputation disagrees with the model objective.
    """
    checks: list[dict[str, Any]] = []
    failures: list[str] = []

    if not model_result.is_feasible or model_result.objective_value is None:
        msg = f"Solver returned '{model_result.solver_status}'; no feasible solution to verify."
        checks.append({"check": "Solver feasibility", "passed": False, "detail": msg})
        return SolutionValidationReport(
            passed=False,
            checks=checks,
            recomputed_newly_covered_cells=0,
            recomputed_newly_covered_weight=0.0,
            recomputed_total_covered_cells=int(np.sum(cov_inputs.b_existing)),
            model_objective_value=model_result.objective_value,
            objective_diff=None,
            failure_reasons=[msg],
        )

    # 1. Integrality check
    max_int_dev = 0.0
    for val in list(model_result.x_values.values()) + list(model_result.y_values.values()):
        dev = abs(float(val) - round(float(val)))
        if dev > max_int_dev:
            max_int_dev = dev
    int_ok = max_int_dev <= integrality_tol
    checks.append(
        {
            "check": "Variable integrality (x_j, y_i in {0, 1})",
            "passed": int_ok,
            "detail": f"Max deviation from integer: {max_int_dev:.2e}",
        }
    )
    if not int_ok:
        failures.append(f"Variable integrality violated (max deviation {max_int_dev:.6f} > {integrality_tol}).")

    # 2. Candidate ID validity & no duplicates
    sel_ids = list(model_result.selected_candidate_ids)
    elig_set = set(cov_inputs.eligible_candidate_ids)
    no_dups = len(sel_ids) == len(set(sel_ids))
    all_valid = all(cid in elig_set for cid in sel_ids)
    ids_ok = no_dups and all_valid
    checks.append(
        {
            "check": "Selected candidate IDs unique & eligible",
            "passed": ids_ok,
            "detail": f"{len(sel_ids)} unique selected ID(s) checked against {len(elig_set)} eligible candidates.",
        }
    )
    if not ids_ok:
        failures.append("Selected candidate IDs contain duplicates or ineligible IDs.")

    # 3. Budget check
    cfg = model_result.config
    n_sel = len(sel_ids)
    budget_ok = (n_sel == cfg.max_stations_p) if cfg.exact_station_count else (n_sel <= cfg.max_stations_p)
    checks.append(
        {
            "check": "Station budget P",
            "passed": budget_ok,
            "detail": f"Selected {n_sel} vs P={cfg.max_stations_p} (exact={cfg.exact_station_count}).",
        }
    )
    if not budget_ok:
        failures.append(f"Station count {n_sel} violates budget P={cfg.max_stations_p} (exact={cfg.exact_station_count}).")

    # 4. Required / excluded / separation / cost / zone checks
    sel_set = set(sel_ids)
    req_ok = set(cfg.required_candidate_ids).issubset(sel_set)
    exc_ok = len(set(cfg.excluded_candidate_ids) & sel_set) == 0
    checks.append({"check": "Required/excluded candidates", "passed": req_ok and exc_ok, "detail": "Checked."})
    if not req_ok or not exc_ok:
        failures.append("Required or excluded candidate constraint failed.")

    sep_ok = True
    if cfg.min_separation_km is not None and float(cfg.min_separation_km) > 0.0 and len(sel_ids) > 1:
        idx_map = {cid: idx for idx, cid in enumerate(cov_inputs.eligible_candidate_ids)}
        for i in range(len(sel_ids)):
            for j in range(i + 1, len(sel_ids)):
                d = cov_inputs.candidate_to_candidate_km[idx_map[sel_ids[i]], idx_map[sel_ids[j]]]
                if np.isfinite(d) and d < float(cfg.min_separation_km) - 1e-6:
                    sep_ok = False
                    break
        checks.append(
            {
                "check": f"Min separation (>= {cfg.min_separation_km} km)",
                "passed": sep_ok,
                "detail": "Verified pairwise selected distances.",
            }
        )
        if not sep_ok:
            failures.append("Selected sites violate minimum separation constraint.")

    if cfg.max_cost_budget is not None and opt_ws.candidate_costs is not None:
        tot_cost = sum(float(opt_ws.candidate_costs[c]) for c in sel_ids)
        cost_ok = tot_cost <= float(cfg.max_cost_budget) + 1e-6
        checks.append({"check": "Cost budget", "passed": cost_ok, "detail": f"Cost {tot_cost:,.2f} <= {cfg.max_cost_budget:,.2f}"})
        if not cost_ok:
            failures.append(f"Total selected cost {tot_cost:,.2f} exceeds budget {cfg.max_cost_budget:,.2f}.")

    # 5. Independent coverage & objective recomputation
    idx_map = {cid: idx for idx, cid in enumerate(cov_inputs.eligible_candidate_ids)}
    sel_cols = [idx_map[cid] for cid in sel_ids if cid in idx_map]
    a = cov_inputs.a_matrix
    b = cov_inputs.b_existing
    w = cov_inputs.demand_weights

    if sel_cols:
        covered_by_sel = np.any(a[:, sel_cols] == 1, axis=1)
    else:
        covered_by_sel = np.zeros(len(b), dtype=bool)

    newly_cov_mask = (b == 0) & covered_by_sel
    total_cov_mask = (b == 1) | covered_by_sel

    recomp_new_cells = int(np.sum(newly_cov_mask))
    recomp_new_weight = float(np.sum(w[newly_cov_mask]))
    recomp_total_cells = int(np.sum(total_cov_mask))

    obj_diff = abs(recomp_new_weight - float(model_result.objective_value))
    obj_ok = obj_diff <= objective_tol
    checks.append(
        {
            "check": "Independent objective recomputation",
            "passed": obj_ok,
            "detail": (
                f"Model Z = {model_result.objective_value:.4f}, "
                f"Recomputed = {recomp_new_weight:.4f} (diff={obj_diff:.2e})"
            ),
        }
    )
    if not obj_ok:
        failures.append(
            f"Objective mismatch: solver={model_result.objective_value:.4f} vs independent={recomp_new_weight:.4f}."
        )

    # Verify solver y_i matches independent newly covered mask (also catches zero-weight inconsistency)
    y_model_vec = np.array([round(model_result.y_values.get(did, 0.0)) for did in cov_inputs.demand_ids], dtype=bool)
    y_match = bool(np.array_equal(y_model_vec, newly_cov_mask))
    checks.append(
        {
            "check": "Per-cell coverage indicator y_i consistency",
            "passed": y_match,
            "detail": "Exact boolean match on all evaluated demand cells." if y_match else "Mismatch in cell y_i indicators.",
        }
    )
    if not y_match:
        failures.append("Per-cell model y_i indicators disagree with recomputed binary newly-covered mask.")

    return SolutionValidationReport(
        passed=(len(failures) == 0),
        checks=checks,
        recomputed_newly_covered_cells=recomp_new_cells,
        recomputed_newly_covered_weight=round(recomp_new_weight, 4),
        recomputed_total_covered_cells=recomp_total_cells,
        model_objective_value=model_result.objective_value,
        objective_diff=round(obj_diff, 6),
        failure_reasons=failures,
    )


def evaluate_all_candidates(
    opt_ws: OptimizationWorkspace,
    cov_inputs: OptimizationCoverageInputs,
) -> pd.DataFrame:
    """
    Evaluate every candidate independently relative to the existing baseline (not as a combinatorial solution).
    """
    elig_df = opt_ws.candidate_eligibility_df.copy()
    cand_mat = cov_inputs.candidate_distance_matrix
    demand_df = opt_ws.demand_gdf.set_index("cell_id").loc[cov_inputs.demand_ids].reset_index()

    is_high_demand = (
        (demand_df["demand_category"].astype(str) == "High").to_numpy()
        if "demand_category" in demand_df.columns
        else np.zeros(len(demand_df), dtype=bool)
    )

    b = cov_inputs.b_existing
    w = cov_inputs.demand_weights
    r_km = cov_inputs.threshold_km
    elig_idx_map = {cid: idx for idx, cid in enumerate(cov_inputs.eligible_candidate_ids)}

    # Also compute distance for any ineligible candidates safely using candidate_distance_matrix only for eligible,
    # or direct distance check
    rows: list[dict[str, Any]] = []
    for _, erow in elig_df.iterrows():
        cid = str(erow["candidate_id"])
        if cid in elig_idx_map:
            j = elig_idx_map[cid]
            col_cov = cov_inputs.a_matrix[:, j] == 1
            total_cells_r = int(np.sum(col_cov))
            total_w_r = round(float(np.sum(w[col_cov])), 2)
            new_mask = col_cov & (b == 0)
            overlap_existing = int(np.sum(col_cov & (b == 1)))
            new_cells = int(np.sum(new_mask))
            new_weight = round(float(np.sum(w[new_mask])), 2)
            new_high_cells = int(np.sum(new_mask & is_high_demand))
        else:
            total_cells_r = 0
            total_w_r = 0.0
            overlap_existing = 0
            new_cells = 0
            new_weight = 0.0
            new_high_cells = 0

        rec = dict(erow)
        rec.update(
            {
                "cells_within_threshold": total_cells_r,
                "total_weight_within_threshold": total_w_r,
                "existing_overlap_cells": overlap_existing,
                "newly_coverable_cells": new_cells,
                "newly_coverable_weight": new_weight,
                "newly_coverable_high_demand_cells": new_high_cells,
                "documented_cost": (
                    round(float(opt_ws.candidate_costs[cid]), 2)
                    if opt_ws.candidate_costs is not None and cid in opt_ws.candidate_costs
                    else "Unavailable"
                ),
            }
        )
        rows.append(rec)

    df = pd.DataFrame(rows)
    df = df.sort_values(
        ["is_eligible", "newly_coverable_weight", "newly_coverable_cells", "candidate_id"],
        ascending=[False, False, False, True],
    ).reset_index(drop=True)
    df["independent_rank"] = np.where(df["is_eligible"], np.arange(1, len(df) + 1), np.nan)
    return df


def build_selected_candidate_explanations(
    opt_ws: OptimizationWorkspace,
    cov_inputs: OptimizationCoverageInputs,
    model_result: MCLPModelResult,
    candidate_assessment_df: pd.DataFrame,
) -> pd.DataFrame:
    """
    Compute each selected site's standalone coverage, co-selected overlap, and marginal removal impact.
    """
    sel_ids = list(model_result.selected_candidate_ids)
    if not sel_ids:
        return pd.DataFrame()

    elig_map = {cid: idx for idx, cid in enumerate(cov_inputs.eligible_candidate_ids)}
    sel_idx = [elig_map[cid] for cid in sel_ids]
    a = cov_inputs.a_matrix
    b = cov_inputs.b_existing
    w = cov_inputs.demand_weights

    # Total newly covered mask by full combination
    full_union_cov = np.any(a[:, sel_idx] == 1, axis=1)
    full_new_mask = (b == 0) & full_union_cov
    full_new_weight = float(np.sum(w[full_new_mask]))
    full_new_cells = int(np.sum(full_new_mask))

    assess_lookup = candidate_assessment_df.set_index("candidate_id").to_dict("index")

    out_rows: list[dict[str, Any]] = []
    for pos, (cid, j) in enumerate(zip(sel_ids, sel_idx)):
        cand_cov = (a[:, j] == 1) & (b == 0)
        indiv_new_cells = int(np.sum(cand_cov))
        indiv_new_w = round(float(np.sum(w[cand_cov])), 2)

        others_idx = [sel_idx[k] for k in range(len(sel_idx)) if k != pos]
        if others_idx:
            others_cov = np.any(a[:, others_idx] == 1, axis=1)
        else:
            others_cov = np.zeros(len(b), dtype=bool)

        without_new_mask = (b == 0) & others_cov
        without_w = float(np.sum(w[without_new_mask]))
        without_c = int(np.sum(without_new_mask))

        removal_loss_w = round(full_new_weight - without_w, 2)
        removal_loss_c = int(full_new_cells - without_c)
        overlap_with_selected = int(np.sum(cand_cov & others_cov))

        # Identify actual cell IDs newly added by this candidate and uniquely added
        unique_mask = cand_cov & (~others_cov)
        sample_cells = [cov_inputs.demand_ids[i] for i in np.where(unique_mask)[0][:5]]
        info = assess_lookup.get(cid, {})
        nearest_stn = str(info.get("nearest_existing_station_id", "N/A"))
        nearest_m = info.get("nearest_existing_station_m")
        nearest_str = f"{nearest_m:,.0f} m ({nearest_stn})" if nearest_m is not None else "N/A"

        if removal_loss_c > 0:
            reason = (
                f"Candidate {cid} covers {indiv_new_cells} baseline-uncovered cell(s) (weight {indiv_new_w:,.2f}) "
                f"nearest to {nearest_str}. Removing it from this optimal combination uniquely loses "
                f"{removal_loss_c} covered cell(s) and {removal_loss_w:,.2f} demand weight"
                + (f", while {overlap_with_selected} cell(s) overlap with co-selected candidates." if overlap_with_selected else ".")
            )
        else:
            reason = (
                f"Candidate {cid} covers {indiv_new_cells} baseline-uncovered cell(s) (weight {indiv_new_w:,.2f}) "
                f"nearest to {nearest_str}; in this exact configuration its uncovered cells are co-covered by other selected sites "
                f"(marginal removal loss = 0.00; possibly constrained by exact-P or mandatory selection)."
            )

        out_rows.append(
            {
                "candidate_id": cid,
                "latitude": info.get("latitude"),
                "longitude": info.get("longitude"),
                "site_type": info.get("site_type", "SYNTHETIC Candidate"),
                "conceptual_zone": info.get("conceptual_zone", "N/A"),
                "nearest_existing_station_id": nearest_stn,
                "nearest_existing_station_m": nearest_m,
                "standalone_newly_coverable_cells": indiv_new_cells,
                "standalone_newly_coverable_weight": indiv_new_w,
                "marginal_removal_loss_cells": removal_loss_c,
                "marginal_removal_loss_weight": removal_loss_w,
                "overlap_with_co_selected_cells": overlap_with_selected,
                "unique_cell_examples": ", ".join(sample_cells) if sample_cells else "None",
                "eligibility_status": info.get("eligibility_status", "Eligible"),
                "land_feasibility": info.get("land_feasibility", "UNKNOWN"),
                "grid_feasibility": info.get("grid_feasibility", "UNKNOWN"),
                "documented_cost": info.get("documented_cost", "Unavailable"),
                "explanation": reason,
            }
        )

    return pd.DataFrame(out_rows).sort_values(
        ["marginal_removal_loss_weight", "standalone_newly_coverable_weight", "candidate_id"],
        ascending=[False, False, True],
    ).reset_index(drop=True)


def execute_verified_mclp_run(
    opt_ws: OptimizationWorkspace,
    cov_inputs: OptimizationCoverageInputs,
    config: MCLPConfig,
    solve_mclp_fn: Any,
    include_greedy: bool = True,
) -> OptimizationRunBundle:
    """
    Solve MCLP, independently verify the solution against scenario comparison, and explain sites.
    """
    run_id = f"OPT_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    ts = datetime.now(timezone.utc).isoformat()

    model_res: MCLPModelResult = solve_mclp_fn(opt_ws, cov_inputs, config)
    val_report = verify_mclp_solution(opt_ws, cov_inputs, model_res)
    cand_assess_df = evaluate_all_candidates(opt_ws, cov_inputs)

    scenario_comp: ScenarioComparisonResult | None = None
    selected_df = pd.DataFrame()
    greedy_res: GreedyCoverageResult | None = None

    if model_res.is_feasible and val_report.passed:
        # Independent GIS/distance scenario recomputation using existing coverage comparison service
        if cov_inputs.evaluated_subset_only:
            eval_demand = opt_ws.demand_gdf.set_index("cell_id").loc[cov_inputs.demand_ids].reset_index()
        else:
            eval_demand = opt_ws.demand_gdf.copy()
        w_col = opt_ws.weight_field
        if opt_ws.equal_weights:
            w_col = "_opt_equal_weight"
            eval_demand[w_col] = 1.0

        cand_elig_gdf = opt_ws.candidates_gdf.set_index("candidate_id").loc[cov_inputs.eligible_candidate_ids].reset_index()
        scenario_comp = compare_existing_vs_proposed(
            demand_gdf=eval_demand,
            existing_stations_df=opt_ws.stations_gdf,
            candidates_df=cand_elig_gdf,
            selected_candidate_ids=model_res.selected_candidate_ids,
            threshold_km=cov_inputs.threshold_km,
            distance_method=cov_inputs.distance_method,
            weight_field=w_col,
            projected_crs=opt_ws.projected_crs,
            dataset_fingerprint=f"{opt_ws.dataset_fingerprint}_{run_id}",
            existing_distance_matrix=None if cov_inputs.evaluated_subset_only else cov_inputs.existing_distance_matrix,
            allow_osrm_network=(cov_inputs.distance_method == "road_network_osrm"),
            max_candidate_budget=config.max_stations_p,
        )

        # Cross-verify independent scenario comparison against model objective
        if not cov_inputs.evaluated_subset_only and scenario_comp.existing_metrics.covered_demand_weight is not None:
            scen_new_w = float(
                (scenario_comp.proposed_metrics.covered_demand_weight or 0.0)
                - (scenario_comp.existing_metrics.covered_demand_weight or 0.0)
            )
            scen_new_c = len(scenario_comp.newly_covered_cell_ids)
            diff_scen = abs(scen_new_w - float(model_res.objective_value or 0.0))
            scen_ok = (scen_new_c == val_report.recomputed_newly_covered_cells) and (diff_scen <= 0.15)
            val_report.checks.append(
                {
                    "check": "Independent scenario comparison cross-check",
                    "passed": scen_ok,
                    "detail": (
                        f"Scenario newly covered: {scen_new_c} cell(s), weight {scen_new_w:,.2f} "
                        f"vs MCLP {val_report.recomputed_newly_covered_cells} cell(s), weight {val_report.recomputed_newly_covered_weight:,.2f}"
                    ),
                }
            )
            if not scen_ok:
                val_report.passed = False
                val_report.failure_reasons.append(
                    "Full scenario distance recomputation disagreed with MCLP binary coverage solution."
                )

        selected_df = build_selected_candidate_explanations(opt_ws, cov_inputs, model_res, cand_assess_df)

    if include_greedy:
        greedy_res = run_greedy_max_coverage(
            cov_inputs,
            max_stations_p=config.max_stations_p,
            excluded_candidate_ids=config.excluded_candidate_ids,
        )

    # Build demand-cell optimization assignments DataFrame
    cand_ids = cov_inputs.eligible_candidate_ids
    sel_set = set(model_res.selected_candidate_ids)
    sel_indices = [j for j, cid in enumerate(cand_ids) if cid in sel_set]
    a = cov_inputs.a_matrix
    b = cov_inputs.b_existing
    w = cov_inputs.demand_weights

    demand_rows: list[dict[str, Any]] = []
    dem_lookup = opt_ws.demand_gdf.set_index("cell_id").to_dict("index")
    for i, did in enumerate(cov_inputs.demand_ids):
        dinfo = dem_lookup.get(did, {})
        base_cov = int(b[i]) == 1
        covering_sel = [cand_ids[j] for j in sel_indices if a[i, j] == 1]
        opt_cov = base_cov or (len(covering_sel) > 0)
        if base_cov:
            transition = "Already Covered (Baseline)"
        elif len(covering_sel) > 0:
            transition = "Newly Covered (Optimized)"
        else:
            transition = "Still Uncovered"

        demand_rows.append(
            {
                "cell_id": did,
                "latitude": dinfo.get("latitude"),
                "longitude": dinfo.get("longitude"),
                "zone_type": dinfo.get("zone_type", "N/A"),
                "demand_category": dinfo.get("demand_category", "N/A"),
                "demand_weight_used": round(float(w[i]), 4),
                "baseline_covered": base_cov,
                "optimized_covered": opt_cov,
                "newly_covered": (not base_cov) and (len(covering_sel) > 0),
                "coverage_transition": transition,
                "covering_selected_candidates": ", ".join(covering_sel) if covering_sel else "None",
                "covering_selected_count": len(covering_sel),
            }
        )
    assignments_df = pd.DataFrame(demand_rows)

    metadata: dict[str, Any] = {
        "run_id": run_id,
        "timestamp_utc": ts,
        "dataset_fingerprint": opt_ws.dataset_fingerprint,
        "solver_name": model_res.solver_name,
        "solver_version": model_res.solver_version,
        "solver_status": model_res.solver_status,
        "is_optimal": model_res.is_optimal,
        "is_feasible": model_res.is_feasible,
        "objective_value": model_res.objective_value,
        "best_bound": model_res.best_bound,
        "mip_gap": model_res.mip_gap,
        "station_budget_p": config.max_stations_p,
        "exact_station_count": config.exact_station_count,
        "threshold_km": cov_inputs.threshold_km,
        "distance_method": cov_inputs.distance_method,
        "distance_method_label": cov_inputs.distance_method_label,
        "weight_field": "equal_weights" if opt_ws.equal_weights else opt_ws.weight_field,
        "evaluated_subset_only": cov_inputs.evaluated_subset_only,
        "eligible_cells": len(cov_inputs.demand_ids),
        "eligible_candidates": len(cov_inputs.eligible_candidate_ids),
        "existing_stations": len(opt_ws.stations_gdf),
        "selected_candidate_ids": list(model_res.selected_candidate_ids),
        "n_candidate_vars": model_res.n_candidate_vars,
        "n_demand_vars": model_res.n_demand_vars,
        "n_constraints": model_res.n_constraints,
        "active_constraints": list(model_res.active_constraints),
        "validation_passed": val_report.passed,
        "runtime_sec": model_res.runtime_sec,
        "projected_crs": opt_ws.projected_crs,
        "geographic_crs": opt_ws.geographic_crs,
        "data_provenance": (
            "VERIFIED_OFFICIAL_GIS (Boundary) + OSM (Roads) + SYNTHETIC_PROTOTYPE "
            "(EV Demand, Existing Stations, Candidate Sites)"
        ),
        "disclaimer": (
            "Optimization recommendations are based on synthetic prototype demand, station, and "
            "candidate datasets. Analytical demonstration only — not construction approval."
        ),
    }

    return OptimizationRunBundle(
        run_id=run_id,
        timestamp_utc=ts,
        model_result=model_res,
        validation_report=val_report,
        scenario_comparison=scenario_comp,
        candidate_assessment_df=cand_assess_df,
        selected_candidates_df=selected_df,
        demand_assignments_df=assignments_df,
        greedy_comparison=greedy_res,
        metadata=metadata,
    )
