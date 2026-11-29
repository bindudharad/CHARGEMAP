"""Tests for Existing vs. Proposed scenario union and sensitivity curves."""

from __future__ import annotations

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.coverage.coverage_distance_service import compute_coverage_distance_matrix
from src.analysis.coverage.scenario_comparison import (
    compare_existing_vs_proposed,
    compute_coverage_sensitivity,
)
from src.utils.constants import CRS_GEOGRAPHIC


def _scenario_fixtures():
    # Three cells spaced along lon: 77.08, 77.10, 77.12
    geoms = [
        box(77.079, 13.339, 77.081, 13.341),
        box(77.099, 13.339, 77.101, 13.341),
        box(77.119, 13.339, 77.121, 13.341),
    ]
    demand_gdf = gpd.GeoDataFrame(
        {
            "cell_id": ["C1", "C2", "C3"],
            "latitude": [13.34, 13.34, 13.34],
            "longitude": [77.08, 77.10, 77.12],
            "zone_type": ["Commercial", "Residential", "Industrial"],
            "demand_score": [10.0, 40.0, 50.0],
            "ev_demand_proxy": [10.0, 40.0, 50.0],
            "geometry": geoms,
        },
        crs=CRS_GEOGRAPHIC,
    )
    existing = pd.DataFrame(
        [{"station_id": "S1", "station_name": "Ex 1", "latitude": 13.34, "longitude": 77.08}]
    )
    # Two candidates both near C2 & C3 (overlapping coverage!) -> union must NOT double count C2/C3!
    candidates = pd.DataFrame(
        [
            {"candidate_id": "K1", "site_type": "Hub", "latitude": 13.34, "longitude": 77.11},
            {"candidate_id": "K2", "site_type": "Lot", "latitude": 13.34, "longitude": 77.115},
        ]
    )
    return demand_gdf, existing, candidates


def test_proposed_union_no_double_counting_and_budget_checks() -> None:
    demand_gdf, existing, candidates = _scenario_fixtures()
    ex_before = existing.copy()
    cand_before = candidates.copy()

    comp = compare_existing_vs_proposed(
        demand_gdf=demand_gdf,
        existing_stations_df=existing,
        candidates_df=candidates,
        selected_candidate_ids=["K1", "K2"],
        distance_method="euclidean",
        threshold_km=1.5,
        weight_field="demand_score",
    )

    # Source datasets remain untouched
    pd.testing.assert_frame_equal(existing, ex_before)
    pd.testing.assert_frame_equal(candidates, cand_before)

    # Existing covers C1 (10/100 = 10%); Proposed covers C1, C2, C3 (100%)
    assert comp.existing_metrics.covered_cells == 1
    assert comp.proposed_metrics.covered_cells == 3
    assert comp.proposed_station_count == 3
    assert set(comp.newly_covered_cell_ids) == {"C2", "C3"}
    assert comp.persisted_covered_cell_ids == ["C1"]
    assert comp.still_uncovered_cell_ids == []
    assert comp.proposed_metrics.demand_weighted_coverage_pct == 100.0
    assert comp.uncovered_weight_reduction == pytest.approx(90.0)
    assert comp.count_coverage_gain_pp == pytest.approx(66.67, abs=0.01)

    # Budget exceeded & unknown candidate rejected
    with pytest.raises(AnalysisValidationError):
        compare_existing_vs_proposed(
            demand_gdf, existing, candidates, ["K1", "K2"], max_candidate_budget=1
        )
    with pytest.raises(AnalysisValidationError):
        compare_existing_vs_proposed(demand_gdf, existing, candidates, ["UNKNOWN_CAND"])


def test_sensitivity_curve_monotonic_non_decreasing() -> None:
    demand_gdf, existing, _ = _scenario_fixtures()
    dmat = compute_coverage_distance_matrix(demand_gdf, existing, method="haversine", use_cache=False)
    sens = compute_coverage_sensitivity(
        demand_gdf,
        existing,
        dmat,
        thresholds_km=(0.5, 1.0, 2.0, 3.0, 5.0),
        weight_field="demand_score",
    )
    df = sens.curve_df.sort_values("threshold_km")
    counts = df["count_coverage_pct"].tolist()
    weighted = df["demand_weighted_coverage_pct"].tolist()
    assert all(b >= a for a, b in zip(counts[:-1], counts[1:]))
    assert all(b >= a for a, b in zip(weighted[:-1], weighted[1:]))
