"""Maximum Coverage Location Problem (MCLP) PuLP MILP formulation, Greedy baseline, and Redundant extension."""

from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
import pulp

from src.analysis.analysis_validation import AnalysisValidationError
from src.optimization.coverage_matrix import OptimizationCoverageInputs
from src.optimization.optimization_data import OptimizationWorkspace
from src.optimization.solver_backend import classify_solve_status, select_pulp_solver


@dataclass
class MCLPConfig:
    """Configuration for the PuLP Maximum Coverage Location Problem model."""

    max_stations_p: int = 5
    exact_station_count: bool = False
    required_candidate_ids: tuple[str, ...] = ()
    excluded_candidate_ids: tuple[str, ...] = ()
    min_separation_km: float | None = None
    zone_station_limits: dict[str, int] | None = None
    max_cost_budget: float | None = None
    high_priority_cell_ids: tuple[str, ...] = ()
    high_priority_target_fraction: float | None = None
    solver_preference: str = "auto"
    time_limit_sec: float = 30.0
    mip_rel_gap: float = 0.0
    solver_msg: bool = False


@dataclass
class MCLPModelResult:
    """Raw solver solution, decision variable values, model diagnostics, and status."""

    config: MCLPConfig
    solver_name: str
    solver_version: str
    solver_status: str
    is_optimal: bool
    is_feasible: bool
    is_infeasible: bool
    objective_value: float | None
    best_bound: float | None
    mip_gap: float | None
    runtime_sec: float
    n_candidate_vars: int
    n_demand_vars: int
    n_constraints: int
    selected_candidate_ids: list[str]
    unselected_candidate_ids: list[str]
    x_values: dict[str, float]
    y_values: dict[str, float]
    active_constraints: list[str]
    infeasibility_diagnostics: list[str]
    solver_notes: list[str] = field(default_factory=list)
    total_selected_cost: float | None = None
    remaining_cost_budget: float | None = None
    solver_message: str = ""


@dataclass
class GreedyCoverageResult:
    """Greedy heuristic sequential maximum-coverage baseline (not guaranteed globally optimal)."""

    selected_candidate_ids: list[str]
    selection_steps_df: pd.DataFrame
    objective_newly_covered_weight: float
    newly_covered_cells_count: int
    runtime_sec: float
    heuristic_note: str


@dataclass
class RedundantCoverageResult:
    """Optional two-level redundant coverage MILP extension result."""

    selected_candidate_ids: list[str]
    cells_covered_once_or_more: int
    cells_covered_twice_or_more: int
    weighted_first_coverage: float
    weighted_second_coverage: float
    second_level_weight: float
    solver_status: str
    is_optimal: bool
    runtime_sec: float


def _diagnose_infeasibility(
    opt_ws: OptimizationWorkspace,
    cov_inputs: OptimizationCoverageInputs,
    cfg: MCLPConfig,
    conflict_pairs: list[tuple[int, int]],
) -> list[str]:
    """Generate clear, factual explanations when the optimization problem is infeasible."""
    reasons: list[str] = []
    n_cand = len(cov_inputs.eligible_candidate_ids)
    req_set = set(cfg.required_candidate_ids)
    exc_set = set(cfg.excluded_candidate_ids)
    active_cand_count = len([c for c in cov_inputs.eligible_candidate_ids if c not in exc_set])

    if cfg.exact_station_count and cfg.max_stations_p > active_cand_count:
        reasons.append(
            f"Exact station mode requested P = {cfg.max_stations_p}, exceeding available non-excluded eligible candidates ({active_cand_count})."
        )
    if len(req_set) > cfg.max_stations_p:
        reasons.append(
            f"Required candidate count ({len(req_set)}) exceeds station budget P = {cfg.max_stations_p}."
        )
    if conflict_pairs and (cfg.exact_station_count or req_set):
        idx_map = {cid: idx for idx, cid in enumerate(cov_inputs.eligible_candidate_ids)}
        req_idx = [idx_map[c] for c in req_set if c in idx_map]
        conflict_set = set(conflict_pairs)
        for i in range(len(req_idx)):
            for j in range(i + 1, len(req_idx)):
                pair = (min(req_idx[i], req_idx[j]), max(req_idx[i], req_idx[j]))
                if pair in conflict_set:
                    reasons.append(
                        f"Required candidates '{cov_inputs.eligible_candidate_ids[pair[0]]}' and "
                        f"'{cov_inputs.eligible_candidate_ids[pair[1]]}' violate the minimum separation constraint ({cfg.min_separation_km} km)."
                    )
        if cfg.exact_station_count:
            reasons.append(
                f"Minimum separation ({cfg.min_separation_km} km) across {len(conflict_pairs)} pair(s) may make selecting exactly P = {cfg.max_stations_p} stations impossible."
            )
    if cfg.zone_station_limits and cfg.exact_station_count:
        total_cap = sum(int(v) for v in cfg.zone_station_limits.values())
        if total_cap < cfg.max_stations_p:
            reasons.append(
                f"Sum of zone caps ({total_cap}) is smaller than exact station requirement P = {cfg.max_stations_p}."
            )
    if cfg.max_cost_budget is not None and opt_ws.candidate_costs is not None:
        if req_set:
            req_cost = sum(float(opt_ws.candidate_costs[c]) for c in req_set if c in opt_ws.candidate_costs)
            if req_cost > float(cfg.max_cost_budget):
                reasons.append(
                    f"Required candidates alone cost {req_cost:,.2f}, exceeding budget B = {cfg.max_cost_budget:,.2f}."
                )
        if cfg.exact_station_count and active_cand_count >= cfg.max_stations_p:
            sorted_c = sorted(
                float(opt_ws.candidate_costs[c])
                for c in cov_inputs.eligible_candidate_ids
                if c not in exc_set and c in opt_ws.candidate_costs
            )
            min_p_cost = sum(sorted_c[: cfg.max_stations_p])
            if min_p_cost > float(cfg.max_cost_budget):
                reasons.append(
                    f"Selecting exact P = {cfg.max_stations_p} stations requires at least cost {min_p_cost:,.2f} (> B = {cfg.max_cost_budget:,.2f})."
                )
    if cfg.high_priority_target_fraction is not None and cfg.high_priority_cell_ids:
        cell_idx = {cid: idx for idx, cid in enumerate(cov_inputs.demand_ids)}
        h_indices = [cell_idx[cid] for cid in cfg.high_priority_cell_ids if cid in cell_idx]
        if h_indices:
            total_hw = float(np.sum(cov_inputs.demand_weights[h_indices]))
            max_coverable_hw = float(
                np.sum(
                    [
                        cov_inputs.demand_weights[idx]
                        for idx in h_indices
                        if cov_inputs.b_existing[idx] == 0 and np.any(cov_inputs.a_matrix[idx] == 1)
                    ]
                )
            )
            target_hw = float(cfg.high_priority_target_fraction) * total_hw
            if max_coverable_hw + 1e-6 < target_hw:
                reasons.append(
                    f"High-priority target weight ({target_hw:,.2f}) exceeds maximum newly coverable "
                    f"high-priority weight by all candidates combined ({max_coverable_hw:,.2f}, excluding already baseline-covered cells)."
                )
    if not reasons:
        reasons.append(
            f"No combination within {n_cand} candidates satisfied all simultaneous constraints. Relax one or more optional constraints."
        )
    return reasons


def solve_mclp(
    opt_ws: OptimizationWorkspace,
    cov_inputs: OptimizationCoverageInputs,
    config: MCLPConfig | None = None,
) -> MCLPModelResult:
    """
    Formulate and solve the Maximum Coverage Location Problem (MCLP) in PuLP.

    Decision variables:
      x_j in {0, 1} for candidate j in J
      y_i in {0, 1} for eligible demand cell i in I (newly covered beyond baseline)
    Objective:
      maximize sum_{i in I} w_i * y_i
    Constraints:
      sum_j x_j <= P (or == P if exact_station_count=True)
      y_i <= sum_j a_{ij} x_j
      y_i <= 1 - b_i
      y_i >= x_j   for all (i, j) where a_{ij} == 1 and b_i == 0
    Plus optional inclusion/exclusion, separation, zone limits, cost budget, and priority targets.
    """
    cfg = config or MCLPConfig()
    cand_ids = list(cov_inputs.eligible_candidate_ids)
    demand_ids = list(cov_inputs.demand_ids)
    n_j = len(cand_ids)
    n_i = len(demand_ids)

    if n_j == 0:
        raise AnalysisValidationError("No eligible candidates are available for optimization.")
    if n_i == 0:
        raise AnalysisValidationError("No eligible demand cells are available for optimization.")

    p_int = int(cfg.max_stations_p)
    if p_int < 0:
        raise AnalysisValidationError(f"Station budget P must be >= 0 (got {p_int}).")
    if p_int > n_j:
        raise AnalysisValidationError(
            f"Station budget P ({p_int}) cannot exceed eligible candidate count ({n_j})."
        )

    req_set = set(str(x) for x in cfg.required_candidate_ids)
    exc_set = set(str(x) for x in cfg.excluded_candidate_ids)
    if req_set & exc_set:
        raise AnalysisValidationError(
            f"Candidate(s) {sorted(req_set & exc_set)} cannot be both required and excluded."
        )
    unknown_req = sorted(req_set - set(cand_ids))
    if unknown_req:
        raise AnalysisValidationError(f"Required candidate(s) not eligible or unknown: {unknown_req}.")
    unknown_exc = sorted(exc_set - set(cand_ids))
    if unknown_exc:
        raise AnalysisValidationError(f"Excluded candidate(s) not in eligible set: {unknown_exc}.")

    if cfg.min_separation_km is not None and float(cfg.min_separation_km) < 0.0:
        raise AnalysisValidationError("Minimum separation distance must be >= 0.")

    if cfg.max_cost_budget is not None:
        if opt_ws.candidate_costs is None:
            raise AnalysisValidationError(
                "Cost-constrained optimization is unavailable: no documented candidate cost data exists."
            )
        if float(cfg.max_cost_budget) < 0.0:
            raise AnalysisValidationError("Cost budget B must be >= 0.")

    if cfg.high_priority_target_fraction is not None:
        tf = float(cfg.high_priority_target_fraction)
        if not (0.0 <= tf <= 1.0):
            raise AnalysisValidationError("High-priority target fraction must lie in [0.0, 1.0].")

    if cfg.zone_station_limits:
        for z_name, z_cap in cfg.zone_station_limits.items():
            if int(z_cap) < 0:
                raise AnalysisValidationError(f"Zone limit for '{z_name}' must be >= 0.")

    # Select PuLP solver (raises SolverUnavailableError cleanly if none enabled/found)
    solver, solver_info, solver_notes = select_pulp_solver(
        solver_preference=cfg.solver_preference,
        time_limit_sec=cfg.time_limit_sec,
        mip_rel_gap=cfg.mip_rel_gap,
        msg=cfg.solver_msg,
    )

    # Build PuLP 4.3.1 LpProblem
    prob = pulp.LpProblem("ChargeMap_MCLP", pulp.LpMaximize)
    x_vars: list[pulp.LpVariable] = [
        prob.add_variable(f"x_{cid}", cat=pulp.LpBinary) for cid in cand_ids
    ]
    y_vars: list[pulp.LpVariable] = [
        prob.add_variable(f"y_{did}", cat=pulp.LpBinary) for did in demand_ids
    ]

    w = cov_inputs.demand_weights
    a = cov_inputs.a_matrix
    b = cov_inputs.b_existing

    # Objective: maximize newly covered demand weight
    prob.setObjective(pulp.lpSum(float(w[i]) * y_vars[i] for i in range(n_i)))

    active_constraints: list[str] = []

    # 1. Station budget constraint
    budget_expr = pulp.lpSum(x_vars[j] for j in range(n_j))
    if cfg.exact_station_count:
        prob.addConstraint(budget_expr == p_int, name="station_budget_exact")
        active_constraints.append(f"Exact station deployment: sum(x_j) == {p_int}")
    else:
        prob.addConstraint(budget_expr <= p_int, name="station_budget_at_most")
        active_constraints.append(f"At-most station budget: sum(x_j) <= {p_int}")

    # 2. Coverage & existing-baseline constraints per demand cell i
    for i in range(n_i):
        covering_cols = np.where(a[i] == 1)[0]
        if len(covering_cols) == 0:
            prob.addConstraint(y_vars[i] <= 0, name=f"cov_upper_{i}")
        else:
            prob.addConstraint(
                y_vars[i] <= pulp.lpSum(x_vars[j] for j in covering_cols),
                name=f"cov_upper_{i}",
            )
        prob.addConstraint(y_vars[i] <= 1 - int(b[i]), name=f"not_baseline_{i}")

        # Exact lower-consistency constraints y_i >= a_{ij} x_j - b_i (only non-vacuous when a_{ij}=1 & b_i=0)
        if int(b[i]) == 0 and len(covering_cols) > 0:
            for j in covering_cols:
                prob.addConstraint(y_vars[i] >= x_vars[j], name=f"cov_lower_{i}_{j}")

    active_constraints.append("Existing infrastructure baseline fixed (y_i <= 1 - b_i)")
    active_constraints.append("Binary coverage linking (y_i <= sum_j a_ij x_j and y_i >= a_ij x_j - b_i)")

    # 3. Optional required / excluded candidate selections
    for j, cid in enumerate(cand_ids):
        if cid in req_set:
            prob.addConstraint(x_vars[j] == 1, name=f"req_cand_{j}")
        elif cid in exc_set:
            prob.addConstraint(x_vars[j] == 0, name=f"exc_cand_{j}")
    if req_set:
        active_constraints.append(f"Required candidate(s): {sorted(req_set)}")
    if exc_set:
        active_constraints.append(f"Excluded candidate(s): {sorted(exc_set)}")

    # 4. Optional minimum separation constraint
    conflict_pairs: list[tuple[int, int]] = []
    if cfg.min_separation_km is not None and float(cfg.min_separation_km) > 0.0:
        min_sep = float(cfg.min_separation_km)
        c2c = cov_inputs.candidate_to_candidate_km
        for j1 in range(n_j):
            for j2 in range(j1 + 1, n_j):
                d_val = c2c[j1, j2]
                if np.isfinite(d_val) and d_val < min_sep - 1e-9:
                    prob.addConstraint(x_vars[j1] + x_vars[j2] <= 1, name=f"min_sep_{j1}_{j2}")
                    conflict_pairs.append((j1, j2))
        active_constraints.append(
            f"Minimum candidate separation >= {min_sep:.2f} km ({len(conflict_pairs)} conflict pair(s))"
        )

    # 5. Optional zone-based limits (explicitly conceptual if from synthetic zone_type)
    if cfg.zone_station_limits and opt_ws.candidate_zones is not None:
        for z_idx, (z_name, z_cap) in enumerate(cfg.zone_station_limits.items()):
            z_members = [j for j, cid in enumerate(cand_ids) if opt_ws.candidate_zones.get(cid) == z_name]
            if z_members:
                prob.addConstraint(
                    pulp.lpSum(x_vars[j] for j in z_members) <= int(z_cap),
                    name=f"zone_cap_{z_idx}",
                )
        active_constraints.append(f"Zone limits ({opt_ws.zone_source_label}): {cfg.zone_station_limits}")

    # 6. Optional documented cost budget constraint
    if cfg.max_cost_budget is not None and opt_ws.candidate_costs is not None:
        prob.addConstraint(
            pulp.lpSum(float(opt_ws.candidate_costs[cand_ids[j]]) * x_vars[j] for j in range(n_j))
            <= float(cfg.max_cost_budget),
            name="cost_budget",
        )
        active_constraints.append(
            f"Cost constraint ({opt_ws.cost_field}): sum(c_j x_j) <= {float(cfg.max_cost_budget):,.2f}"
        )

    # 7. Optional high-priority subset target fraction
    if cfg.high_priority_target_fraction is not None and cfg.high_priority_cell_ids:
        cell_idx = {cid: idx for idx, cid in enumerate(demand_ids)}
        h_indices = [cell_idx[cid] for cid in cfg.high_priority_cell_ids if cid in cell_idx]
        if h_indices:
            total_hw = float(np.sum(w[h_indices]))
            if total_hw > 0.0:
                target_hw = float(cfg.high_priority_target_fraction) * total_hw
                prob.addConstraint(
                    pulp.lpSum(float(w[i]) * y_vars[i] for i in h_indices) >= target_hw,
                    name="high_priority_target",
                )
                active_constraints.append(
                    f"High-priority subset target: >= {100.0 * float(cfg.high_priority_target_fraction):.1f}% of subset weight ({target_hw:,.2f})"
                )

    t0 = time.perf_counter()
    stats = prob.solve(solver)
    wall_sec = time.perf_counter() - t0
    status_info = classify_solve_status(stats, solver)

    x_vals: dict[str, float] = {}
    y_vals: dict[str, float] = {}
    selected_ids: list[str] = []
    unselected_ids: list[str] = []

    if status_info["is_feasible"]:
        for j, cid in enumerate(cand_ids):
            val = float(x_vars[j].varValue if x_vars[j].varValue is not None else 0.0)
            x_vals[cid] = val
            if round(val) == 1:
                selected_ids.append(cid)
            else:
                unselected_ids.append(cid)
        for i, did in enumerate(demand_ids):
            y_vals[did] = float(y_vars[i].varValue if y_vars[i].varValue is not None else 0.0)
        obj_val = float(sum(float(w[i]) * y_vals[demand_ids[i]] for i in range(n_i)))
    else:
        unselected_ids = list(cand_ids)
        obj_val = None

    infeas_reasons = (
        _diagnose_infeasibility(opt_ws, cov_inputs, cfg, conflict_pairs)
        if status_info["is_infeasible"]
        else []
    )

    total_cost: float | None = None
    rem_budget: float | None = None
    if opt_ws.candidate_costs is not None and status_info["is_feasible"]:
        total_cost = round(sum(float(opt_ws.candidate_costs[cid]) for cid in selected_ids), 2)
        if cfg.max_cost_budget is not None:
            rem_budget = round(float(cfg.max_cost_budget) - total_cost, 2)

    return MCLPModelResult(
        config=cfg,
        solver_name=solver_info.display_name,
        solver_version=solver_info.version,
        solver_status=status_info["status_label"],
        is_optimal=status_info["is_optimal"],
        is_feasible=status_info["is_feasible"],
        is_infeasible=status_info["is_infeasible"],
        objective_value=round(obj_val, 4) if obj_val is not None else None,
        best_bound=round(status_info["best_bound"], 4) if status_info["best_bound"] is not None else None,
        mip_gap=status_info["mip_gap"],
        runtime_sec=round(float(wall_sec), 5),
        n_candidate_vars=n_j,
        n_demand_vars=n_i,
        n_constraints=len(prob.constraints()),
        selected_candidate_ids=selected_ids,
        unselected_candidate_ids=unselected_ids,
        x_values=x_vals,
        y_values=y_vals,
        active_constraints=active_constraints,
        infeasibility_diagnostics=infeas_reasons,
        solver_notes=solver_notes,
        total_selected_cost=total_cost,
        remaining_cost_budget=rem_budget,
        solver_message=status_info["solver_message"],
    )


def run_greedy_max_coverage(
    cov_inputs: OptimizationCoverageInputs,
    max_stations_p: int,
    excluded_candidate_ids: Sequence[str] = (),
) -> GreedyCoverageResult:
    """
    Greedy heuristic baseline for comparison with exact MCLP.

    Iteratively picks the candidate offering the largest immediate addition in uncovered
    demand weight, recomputing uncovered state after each selection so overlap is not
    double-counted. Explicitly a heuristic — never labeled globally optimal.
    """
    t0 = time.perf_counter()
    cand_ids = list(cov_inputs.eligible_candidate_ids)
    exc_set = {str(c) for c in excluded_candidate_ids}
    p_lim = min(int(max_stations_p), len([c for c in cand_ids if c not in exc_set]))

    currently_covered = cov_inputs.b_existing.copy().astype(bool)
    a = cov_inputs.a_matrix
    w = cov_inputs.demand_weights

    selected: list[str] = []
    used_idx: set[int] = set()
    steps: list[dict[str, Any]] = []

    for step in range(1, p_lim + 1):
        best_idx = -1
        best_gain = -1.0
        best_cells = 0
        uncov_mask = ~currently_covered
        for j, cid in enumerate(cand_ids):
            if j in used_idx or cid in exc_set:
                continue
            newly_mask = uncov_mask & (a[:, j] == 1)
            gain_w = float(np.sum(w[newly_mask]))
            gain_c = int(np.sum(newly_mask))
            if gain_w > best_gain + 1e-12:
                best_gain = gain_w
                best_idx = j
                best_cells = gain_c
        if best_idx == -1 or best_gain <= 0.0:
            break
        used_idx.add(best_idx)
        chosen_cid = cand_ids[best_idx]
        selected.append(chosen_cid)
        currently_covered |= (a[:, best_idx] == 1)
        cum_newly = int(np.sum(currently_covered & (cov_inputs.b_existing == 0)))
        cum_w = float(np.sum(w[currently_covered & (cov_inputs.b_existing == 0)]))
        steps.append(
            {
                "step": step,
                "candidate_id": chosen_cid,
                "step_added_cells": best_cells,
                "step_added_weight": round(best_gain, 2),
                "cumulative_newly_covered_cells": cum_newly,
                "cumulative_newly_covered_weight": round(cum_w, 2),
            }
        )

    final_new_mask = currently_covered & (cov_inputs.b_existing == 0)
    return GreedyCoverageResult(
        selected_candidate_ids=selected,
        selection_steps_df=pd.DataFrame(steps),
        objective_newly_covered_weight=round(float(np.sum(w[final_new_mask])), 4),
        newly_covered_cells_count=int(np.sum(final_new_mask)),
        runtime_sec=round(time.perf_counter() - t0, 5),
        heuristic_note=(
            "Sequential Greedy heuristic — selects the best marginal single site at each step without "
            "backtracking; not guaranteed globally optimal when candidate catchments interact."
        ),
    )


def solve_redundant_coverage_mclp(
    opt_ws: OptimizationWorkspace,
    cov_inputs: OptimizationCoverageInputs,
    max_stations_p: int = 5,
    second_level_weight: float = 0.25,
    solver_preference: str = "auto",
) -> RedundantCoverageResult:
    """
    Separate optional multi-level accessibility extension rewarding 1st and 2nd station coverage.

    Never mixed with the primary single-coverage MCLP objective unless invoked explicitly here.
    """
    if not (0.0 < float(second_level_weight) <= 1.0):
        raise AnalysisValidationError("second_level_weight must lie in (0.0, 1.0].")

    cand_ids = list(cov_inputs.eligible_candidate_ids)
    n_j = len(cand_ids)
    n_i = len(cov_inputs.demand_ids)
    p_int = min(int(max_stations_p), n_j)
    w = cov_inputs.demand_weights
    a = cov_inputs.a_matrix
    b = cov_inputs.b_existing

    solver, _, _ = select_pulp_solver(solver_preference=solver_preference, time_limit_sec=30.0, mip_rel_gap=0.0)
    prob = pulp.LpProblem("ChargeMap_Redundant_MCLP", pulp.LpMaximize)

    x_vars = [prob.add_variable(f"rx_{cid}", cat=pulp.LpBinary) for cid in cand_ids]
    y1_vars = [prob.add_variable(f"y1_{i}", cat=pulp.LpBinary) for i in range(n_i)]
    y2_vars = [prob.add_variable(f"y2_{i}", cat=pulp.LpBinary) for i in range(n_i)]

    prob.setObjective(
        pulp.lpSum(float(w[i]) * (y1_vars[i] + float(second_level_weight) * y2_vars[i]) for i in range(n_i))
    )
    prob.addConstraint(pulp.lpSum(x_vars[j] for j in range(n_j)) <= p_int, name="redundant_budget")

    for i in range(n_i):
        cols = np.where(a[i] == 1)[0]
        total_cov_i = int(b[i]) + pulp.lpSum(x_vars[j] for j in cols)
        prob.addConstraint(y1_vars[i] + y2_vars[i] <= total_cov_i, name=f"red_sum_{i}")
        prob.addConstraint(y2_vars[i] <= y1_vars[i], name=f"red_order_{i}")

    t0 = time.perf_counter()
    stats = prob.solve(solver)
    runtime_sec = time.perf_counter() - t0
    st_info = classify_solve_status(stats, solver)

    selected = [cand_ids[j] for j in range(n_j) if round(float(x_vars[j].varValue or 0.0)) == 1]
    y1_count = sum(1 for i in range(n_i) if round(float(y1_vars[i].varValue or 0.0)) == 1)
    y2_count = sum(1 for i in range(n_i) if round(float(y2_vars[i].varValue or 0.0)) == 1)
    w1 = float(sum(float(w[i]) for i in range(n_i) if round(float(y1_vars[i].varValue or 0.0)) == 1))
    w2 = float(sum(float(w[i]) for i in range(n_i) if round(float(y2_vars[i].varValue or 0.0)) == 1))

    return RedundantCoverageResult(
        selected_candidate_ids=selected,
        cells_covered_once_or_more=y1_count,
        cells_covered_twice_or_more=y2_count,
        weighted_first_coverage=round(w1, 2),
        weighted_second_coverage=round(w2, 2),
        second_level_weight=float(second_level_weight),
        solver_status=st_info["status_label"],
        is_optimal=st_info["is_optimal"],
        runtime_sec=round(runtime_sec, 5),
    )
