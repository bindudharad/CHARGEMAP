"""Unit tests for underserved gap analysis and transparent prioritization."""

from __future__ import annotations

import pandas as pd
import pytest

from src.analysis.coverage.coverage_engine import evaluate_coverage
from src.analysis.coverage.coverage_gap_analysis import analyze_coverage_gaps
from tests.test_coverage_engine import _controlled_demand_gdf, _controlled_matrix


def test_gap_analysis_identifies_and_ranks_uncovered_cells() -> None:
    demand_gdf = _controlled_demand_gdf(weights=(10.0, 80.0, 50.0))
    stations_df = pd.DataFrame({"station_id": ["S1"]})
    # A covered (1.0 km); B uncovered nearby high demand (2.4 km); C uncovered long-distance (4.5 km)
    dmat = _controlled_matrix(["A", "B", "C"], ["S1"], [[1.0], [2.4], [4.5]])
    ev = evaluate_coverage(demand_gdf, stations_df, dmat, threshold_km=2.0, weight_field="demand_score")

    gap_dem = analyze_coverage_gaps(ev, sort_by="uncovered_demand_weight")
    assert gap_dem.uncovered_count == 2
    assert gap_dem.uncovered_demand_weight == pytest.approx(130.0)
    assert gap_dem.uncovered_df["cell_id"].tolist() == ["B", "C"]
    assert gap_dem.uncovered_df.loc[0, "gap_classification"] == "Nearby high-demand uncovered area"

    gap_dist = analyze_coverage_gaps(ev, sort_by="nearest_distance_km")
    assert gap_dist.uncovered_df["cell_id"].tolist() == ["C", "B"]
    assert gap_dist.uncovered_df.loc[0, "gap_classification"] == "Long-distance accessibility gap"
