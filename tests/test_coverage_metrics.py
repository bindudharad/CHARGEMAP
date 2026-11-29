"""Unit tests for count-based coverage, demand-weighted coverage, bands, and station summaries."""

from __future__ import annotations

import pandas as pd
import pytest

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.coverage.coverage_engine import evaluate_coverage
from src.analysis.coverage.coverage_metrics import (
    compute_coverage_metrics,
    compute_distance_band_summary,
    compute_station_assignment_summary,
)
from tests.test_coverage_engine import _controlled_demand_gdf, _controlled_matrix


def test_controlled_demand_weighted_coverage_66_6667() -> None:
    # Weights: A=10, B=20, C=30; A and C covered -> (10+30)/60 * 100 = 66.6667% -> 66.67%
    demand_gdf = _controlled_demand_gdf(weights=(10.0, 20.0, 30.0))
    stations_df = pd.DataFrame({"station_id": ["S1", "S2"]})
    dmat = _controlled_matrix(
        ["A", "B", "C"],
        ["S1", "S2"],
        [[1.0, 1.5], [3.5, 4.0], [1.8, 1.2]],
    )
    ev = evaluate_coverage(demand_gdf, stations_df, dmat, threshold_km=2.0, weight_field="demand_score")
    met = compute_coverage_metrics(ev)

    assert met.total_cells == 3
    assert met.covered_cells == 2
    assert met.uncovered_cells == 1
    assert met.count_coverage_pct == pytest.approx(66.67, abs=0.01)
    assert met.weighted_coverage_available is True
    assert met.total_demand_weight == pytest.approx(60.0)
    assert met.covered_demand_weight == pytest.approx(40.0)
    assert met.uncovered_demand_weight == pytest.approx(20.0)
    assert met.demand_weighted_coverage_pct == pytest.approx(66.67, abs=0.01)
    assert met.uncovered_demand_pct == pytest.approx(33.33, abs=0.01)


def test_unavailable_weights_do_not_invent_values() -> None:
    demand_gdf = _controlled_demand_gdf(weights=(-5.0, 20.0, 30.0))
    stations_df = pd.DataFrame({"station_id": ["S1"]})
    dmat = _controlled_matrix(["A", "B", "C"], ["S1"], [[1.0], [3.0], [1.5]])
    ev = evaluate_coverage(demand_gdf, stations_df, dmat, threshold_km=2.0, weight_field="demand_score")
    met = compute_coverage_metrics(ev)

    assert met.count_coverage_pct == pytest.approx(66.67, abs=0.01)
    assert met.weighted_coverage_available is False
    assert met.demand_weighted_coverage_pct is None
    assert met.uncovered_demand_weight is None


def test_full_and_zero_coverage_and_distance_bands() -> None:
    demand_gdf = _controlled_demand_gdf(weights=(10.0, 20.0, 30.0))
    stations_df = pd.DataFrame({"station_id": ["S1"]})
    dmat = _controlled_matrix(["A", "B", "C"], ["S1"], [[0.8], [1.5], [4.2]])

    # Full coverage at 5.0 km
    ev_full = evaluate_coverage(demand_gdf, stations_df, dmat, threshold_km=5.0, weight_field="demand_score")
    met_full = compute_coverage_metrics(ev_full)
    assert met_full.count_coverage_pct == 100.0
    assert met_full.demand_weighted_coverage_pct == 100.0
    assert met_full.uncovered_demand_weight == 0.0

    # Zero coverage at 0.5 km
    ev_zero = evaluate_coverage(demand_gdf, stations_df, dmat, threshold_km=0.5, weight_field="demand_score")
    met_zero = compute_coverage_metrics(ev_zero)
    assert met_zero.count_coverage_pct == 0.0
    assert met_zero.demand_weighted_coverage_pct == 0.0
    assert met_zero.uncovered_demand_weight == 60.0

    # Non-overlapping bands sum exactly to total cells & total weight
    band_df, _ = compute_distance_band_summary(ev_full, cutoffs_km=(1.0, 2.0, 3.0, 5.0))
    assert int(band_df["cell_count"].sum()) == 3
    assert band_df["demand_weight_sum"].sum() == pytest.approx(60.0)

    with pytest.raises(AnalysisValidationError):
        compute_distance_band_summary(ev_full, cutoffs_km=(2.0, 2.0, 5.0))

    # Station assignment sums cleanly
    stn_df = compute_station_assignment_summary(ev_full)
    assert int(stn_df["assigned_cells"].sum()) == 3
    assert stn_df["assigned_demand_weight"].sum() == pytest.approx(60.0)
