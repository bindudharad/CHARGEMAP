"""Optimization constraints & marginal candidate explainability tests (Part 24.4 & 24.6)."""

from __future__ import annotations

import pytest

from src.analysis.analysis_validation import AnalysisValidationError
from src.optimization.coverage_matrix import build_optimization_coverage_inputs
from src.optimization.mclp_model import MCLPConfig, solve_mclp
from src.optimization.optimization_data import prepare_optimization_workspace
from src.optimization.solution_validator import execute_verified_mclp_run
from tests.test_optimization_math import _make_tiny_workspace


def test_inclusion_exclusion_separation_zone_cost_and_priority_constraints() -> None:
    ws = _make_tiny_workspace()
    opt_ws = prepare_optimization_workspace(
        ws,
        weight_field="demand_score",
        custom_costs={"X": 100.0, "Y": 250.0, "Z": 50.0},
    )
    cov_in = build_optimization_coverage_inputs(opt_ws, threshold_km=1.0, distance_method="euclidean", use_cache=False)

    # 1. Exclude Y -> must choose X (weight 30) instead of Y (weight 50)
    b_exc = execute_verified_mclp_run(
        opt_ws, cov_in, MCLPConfig(max_stations_p=1, excluded_candidate_ids=("Y",)), solve_mclp
    )
    assert b_exc.model_result.selected_candidate_ids == ["X"]
    assert b_exc.model_result.objective_value == pytest.approx(30.0)

    # 2. Require Z -> must pick Z (weight 10) at P=1
    b_req = execute_verified_mclp_run(
        opt_ws, cov_in, MCLPConfig(max_stations_p=1, required_candidate_ids=("Z",)), solve_mclp
    )
    assert b_req.model_result.selected_candidate_ids == ["Z"]
    assert b_req.model_result.objective_value == pytest.approx(10.0)

    # 3. Minimum separation 2.0 km blocks X and Y together (1.5 km apart), allows Y+Z (2.25 km apart)
    b_sep = execute_verified_mclp_run(
        opt_ws, cov_in, MCLPConfig(max_stations_p=2, exact_station_count=True, min_separation_km=2.0), solve_mclp
    )
    assert set(b_sep.model_result.selected_candidate_ids) == {"Y", "Z"}
    assert b_sep.validation_report.passed is True

    # 4. Documented cost budget B=120 prevents picking Y (250) or X+Z (150), forces X (cost 100)
    b_cost = execute_verified_mclp_run(
        opt_ws, cov_in, MCLPConfig(max_stations_p=2, max_cost_budget=120.0), solve_mclp
    )
    assert b_cost.model_result.selected_candidate_ids == ["X"]
    assert b_cost.model_result.total_selected_cost == pytest.approx(100.0)
    assert b_cost.model_result.remaining_cost_budget == pytest.approx(20.0)

    # 5. Missing documented costs rejects cost-constrained solve cleanly
    opt_nocost = prepare_optimization_workspace(ws, weight_field="demand_score")
    cov_nocost = build_optimization_coverage_inputs(opt_nocost, threshold_km=1.0, distance_method="euclidean", use_cache=False)
    with pytest.raises(AnalysisValidationError, match="no documented candidate cost data"):
        solve_mclp(opt_nocost, cov_nocost, MCLPConfig(max_stations_p=1, max_cost_budget=100.0))

    # 6. Conceptual zone limit: max 0 in Commercial forces Z (Residential) when X is Commercial
    b_zone = execute_verified_mclp_run(
        opt_ws,
        cov_in,
        MCLPConfig(max_stations_p=1, zone_station_limits={"Commercial": 0}),
        solve_mclp,
    )
    assert b_zone.model_result.selected_candidate_ids == ["Z"]

    # 7. High-priority target (cell C must reach 100%) combined with excluding Y -> infeasible cleanly
    res_hp_inf = solve_mclp(
        opt_ws,
        cov_in,
        MCLPConfig(
            max_stations_p=2,
            excluded_candidate_ids=("Y",),
            high_priority_cell_ids=("C",),
            high_priority_target_fraction=1.0,
        ),
    )
    assert res_hp_inf.is_infeasible is True


def test_marginal_removal_impact_vs_standalone_and_overlap_reporting() -> None:
    ws = _make_tiny_workspace()
    opt_ws = prepare_optimization_workspace(ws, weight_field="demand_score")
    cov_in = build_optimization_coverage_inputs(opt_ws, threshold_km=1.0, distance_method="euclidean", use_cache=False)

    # Select both X (covers A+B) and Y (covers B+C):
    # - Full newly covered = A(10)+B(20)+C(30) = 60
    # - Standalone X = 30, standalone Y = 50
    # - Overlap between X and Y = cell B (1 cell)
    # - Marginal removal loss of X = losing only unique cell A = 10 (1 cell)!
    # - Marginal removal loss of Y = losing only unique cell C = 30 (1 cell)!
    bundle = execute_verified_mclp_run(
        opt_ws, cov_in, MCLPConfig(max_stations_p=2, exact_station_count=True, required_candidate_ids=("X", "Y")), solve_mclp
    )
    sel_df = bundle.selected_candidates_df.set_index("candidate_id")
    assert sel_df.loc["X", "standalone_newly_coverable_weight"] == pytest.approx(30.0)
    assert sel_df.loc["X", "marginal_removal_loss_weight"] == pytest.approx(10.0)
    assert sel_df.loc["X", "overlap_with_co_selected_cells"] == 1
    assert sel_df.loc["Y", "standalone_newly_coverable_weight"] == pytest.approx(50.0)
    assert sel_df.loc["Y", "marginal_removal_loss_weight"] == pytest.approx(30.0)
    assert sel_df.loc["Y", "overlap_with_co_selected_cells"] == 1
    assert "Removing it" in sel_df.loc["Y", "explanation"]
