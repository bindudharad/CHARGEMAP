"""Tests for individual candidate marginal impact analysis."""

from __future__ import annotations

import pytest

from src.analysis.coverage.candidate_impact_analysis import compute_candidate_marginal_impacts
from src.analysis.coverage.coverage_distance_service import compute_coverage_distance_matrix
from src.analysis.coverage.coverage_engine import evaluate_coverage
from src.analysis.coverage.scenario_comparison import compare_existing_vs_proposed
from tests.test_scenario_comparison import _scenario_fixtures


def test_candidate_marginal_impact_does_not_add_overlapping_gains() -> None:
    demand_gdf, existing, candidates = _scenario_fixtures()
    dmat = compute_coverage_distance_matrix(demand_gdf, existing, method="euclidean", use_cache=False)
    base_eval = evaluate_coverage(demand_gdf, existing, dmat, threshold_km=1.5, weight_field="demand_score")

    impact = compute_candidate_marginal_impacts(
        demand_gdf=demand_gdf,
        existing_stations_df=existing,
        candidates_df=candidates,
        existing_eval=base_eval,
        threshold_km=1.5,
        distance_method="euclidean",
        weight_field="demand_score",
    )
    # K1 covers C2 & C3 (+2 cells, +90 weight); K2 covers C3 (+1 cell, +50 weight)
    assert len(impact.impact_df) == 2
    by_id = impact.impact_df.set_index("candidate_id")
    assert by_id.loc["K1", "newly_covered_cells"] == 2
    assert by_id.loc["K1", "additional_covered_weight"] == pytest.approx(90.0)
    assert by_id.loc["K2", "newly_covered_cells"] == 1
    assert by_id.loc["K2", "additional_covered_weight"] == pytest.approx(50.0)

    # Combined union covers ONLY +2 cells (+90 weight), NOT 2+1=3 (+140)
    comp = compare_existing_vs_proposed(
        demand_gdf, existing, candidates, ["K1", "K2"], distance_method="euclidean", threshold_km=1.5
    )
    assert len(comp.newly_covered_cell_ids) == 2
    assert comp.uncovered_weight_reduction == pytest.approx(90.0)
