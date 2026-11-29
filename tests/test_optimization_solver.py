"""Solver statuses, edge cases, missing solver, and tamper-detection verification tests (Part 24.2)."""

from __future__ import annotations

import pytest

from src.analysis.analysis_validation import AnalysisValidationError
from src.optimization.coverage_matrix import build_optimization_coverage_inputs
from src.optimization.mclp_model import MCLPConfig, solve_mclp
from src.optimization.optimization_data import prepare_optimization_workspace
from src.optimization.solution_validator import verify_mclp_solution
from src.optimization.solver_backend import SolverUnavailableError
from tests.test_optimization_math import _make_tiny_workspace


def test_solver_edge_cases_zero_budget_over_budget_all_covered_and_missing_solver() -> None:
    ws = _make_tiny_workspace()
    opt_ws = prepare_optimization_workspace(ws, weight_field="demand_score")
    cov_in = build_optimization_coverage_inputs(opt_ws, threshold_km=1.0, distance_method="euclidean", use_cache=False)

    # 1. P = 0 -> optimal with 0 selected and objective 0
    res0 = solve_mclp(opt_ws, cov_in, MCLPConfig(max_stations_p=0))
    assert res0.is_optimal is True
    assert res0.selected_candidate_ids == []
    assert res0.objective_value == pytest.approx(0.0)
    assert verify_mclp_solution(opt_ws, cov_in, res0).passed is True

    # 2. P > eligible candidates -> rejected
    with pytest.raises(AnalysisValidationError, match="cannot exceed eligible candidate count"):
        solve_mclp(opt_ws, cov_in, MCLPConfig(max_stations_p=99))

    # 3. Missing solver path explicitly tested
    with pytest.raises(SolverUnavailableError):
        solve_mclp(opt_ws, cov_in, MCLPConfig(max_stations_p=1, solver_preference="none"))

    # 4. All demand already covered by existing stations -> at-most-P selects 0 (no gain), exact-P forces P
    ws_all = _make_tiny_workspace(
        station_coords=[("S1", 727000.0, 1476000.0), ("S2", 728500.0, 1476000.0), ("S3", 730000.0, 1476000.0)]
    )
    opt_all = prepare_optimization_workspace(ws_all, weight_field="demand_score")
    cov_all = build_optimization_coverage_inputs(opt_all, threshold_km=0.5, distance_method="euclidean", use_cache=False)
    assert list(cov_all.b_existing) == [1, 1, 1]

    res_atmost = solve_mclp(opt_all, cov_all, MCLPConfig(max_stations_p=2, exact_station_count=False))
    assert res_atmost.objective_value == pytest.approx(0.0)
    assert res_atmost.selected_candidate_ids == []

    res_exact = solve_mclp(opt_all, cov_all, MCLPConfig(max_stations_p=2, exact_station_count=True))
    assert res_exact.objective_value == pytest.approx(0.0)
    assert len(res_exact.selected_candidate_ids) == 2


def test_infeasible_constraints_and_verification_rejects_tampered_solutions() -> None:
    ws = _make_tiny_workspace()
    opt_ws = prepare_optimization_workspace(ws, weight_field="demand_score")
    cov_in = build_optimization_coverage_inputs(opt_ws, threshold_km=1.0, distance_method="euclidean", use_cache=False)

    # Require 2 candidates under P=1 -> infeasible with diagnostic explanation
    res_inf = solve_mclp(
        opt_ws,
        cov_in,
        MCLPConfig(max_stations_p=1, required_candidate_ids=("X", "Y")),
    )
    assert res_inf.is_infeasible is True
    assert res_inf.is_feasible is False
    assert res_inf.solver_status == "Infeasible"
    assert res_inf.selected_candidate_ids == []
    assert len(res_inf.infeasibility_diagnostics) >= 1
    assert verify_mclp_solution(opt_ws, cov_in, res_inf).passed is False

    # Independent verification must catch objective tampering or fractional x_j
    good = solve_mclp(opt_ws, cov_in, MCLPConfig(max_stations_p=1))
    assert verify_mclp_solution(opt_ws, cov_in, good).passed is True

    good.objective_value = 9999.0
    tampered_obj = verify_mclp_solution(opt_ws, cov_in, good)
    assert tampered_obj.passed is False
    assert any("Objective mismatch" in r for r in tampered_obj.failure_reasons)

    good2 = solve_mclp(opt_ws, cov_in, MCLPConfig(max_stations_p=1))
    good2.x_values["X"] = 0.5
    tampered_int = verify_mclp_solution(opt_ws, cov_in, good2)
    assert tampered_int.passed is False
    assert any("integrality" in r.lower() for r in tampered_int.failure_reasons)
