"""Unit tests for the core mathematical coverage evaluation engine."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.coverage.coverage_distance_service import (
    PAIR_AVAILABLE,
    PAIR_UNAVAILABLE,
    PAIR_UNREACHABLE,
    CoverageDistanceMatrix,
)
from src.analysis.coverage.coverage_engine import (
    STATUS_COVERED,
    STATUS_UNAVAILABLE,
    STATUS_UNCOVERED,
    STATUS_UNREACHABLE,
    evaluate_coverage,
)
from src.utils.constants import CRS_GEOGRAPHIC


def _controlled_demand_gdf(weights=(10.0, 20.0, 30.0)):
    cells = ["A", "B", "C"][: len(weights)]
    geoms = [box(77.1 + i * 0.01, 13.34, 77.105 + i * 0.01, 13.345) for i in range(len(cells))]
    return gpd.GeoDataFrame(
        {
            "cell_id": cells,
            "latitude": [13.3425] * len(cells),
            "longitude": [77.1025 + i * 0.01 for i in range(len(cells))],
            "demand_score": list(weights),
            "ev_demand_proxy": list(weights),
            "geometry": geoms,
        },
        crs=CRS_GEOGRAPHIC,
    )


def _controlled_matrix(cell_ids, station_ids, values, statuses=None):
    dist_df = pd.DataFrame(values, index=cell_ids, columns=station_ids, dtype=float)
    if statuses is None:
        stat_df = pd.DataFrame(
            np.full((len(cell_ids), len(station_ids)), PAIR_AVAILABLE, dtype=object),
            index=cell_ids,
            columns=station_ids,
        )
    else:
        stat_df = pd.DataFrame(statuses, index=cell_ids, columns=station_ids, dtype=object)
    return CoverageDistanceMatrix(
        matrix_km=dist_df,
        status_matrix=stat_df,
        method="haversine",
        method_label="Haversine",
        crs_used=CRS_GEOGRAPHIC,
        unit="km",
        total_pairs=int(dist_df.size),
        available_pairs=int((stat_df.to_numpy() == PAIR_AVAILABLE).sum()),
        unreachable_pairs=int((stat_df.to_numpy() == PAIR_UNREACHABLE).sum()),
        unavailable_pairs=int((stat_df.to_numpy() == PAIR_UNAVAILABLE).sum()),
        overall_status="COMPLETE",
        status_message="test",
    )


def test_threshold_equality_multiple_stations_no_double_counting() -> None:
    demand_gdf = _controlled_demand_gdf()
    stations_df = pd.DataFrame({"station_id": ["S1", "S2"]})
    # Cell A: 2.0 km exact boundary from S1 AND 1.5 km from S2 -> covered once, nearest=1.5 (S2)
    # Cell B: 2.5 km from S1, 3.0 km from S2 -> uncovered (> 2.0)
    # Cell C: 2.0 km exact boundary from S1 -> covered (<= 2.0)
    dmat = _controlled_matrix(
        ["A", "B", "C"],
        ["S1", "S2"],
        [[2.0, 1.5], [2.5, 3.0], [2.0, 4.0]],
    )
    res = evaluate_coverage(demand_gdf, stations_df, dmat, threshold_km=2.0, weight_field="demand_score")
    df = res.cell_results_df.set_index("cell_id")

    assert df.loc["A", "coverage_status"] == STATUS_COVERED
    assert df.loc["A", "coverage_indicator"] == 1
    assert df.loc["A", "covering_station_count"] == 2
    assert df.loc["A", "nearest_station_id"] == "S2"
    assert df.loc["A", "nearest_distance_km"] == pytest.approx(1.5)
    assert df.loc["A", "second_nearest_station_id"] == "S1"
    assert df.loc["A", "first_second_diff_km"] == pytest.approx(0.5)

    assert df.loc["B", "coverage_status"] == STATUS_UNCOVERED
    assert df.loc["B", "coverage_indicator"] == 0

    assert df.loc["C", "coverage_status"] == STATUS_COVERED
    assert df.loc["C", "coverage_indicator"] == 1


def test_empty_stations_empty_demand_and_invalid_threshold() -> None:
    demand_gdf = _controlled_demand_gdf()
    dmat = _controlled_matrix(["A", "B", "C"], ["S1"], [[1.0], [2.0], [3.0]])
    empty_stns = pd.DataFrame(columns=["station_id"])

    res_no_stn = evaluate_coverage(demand_gdf, empty_stns, dmat, threshold_km=2.0)
    assert (res_no_stn.cell_results_df["coverage_status"] == STATUS_UNCOVERED).all()
    assert (res_no_stn.cell_results_df["coverage_indicator"] == 0).all()

    with pytest.raises(AnalysisValidationError):
        evaluate_coverage(demand_gdf.iloc[0:0], pd.DataFrame({"station_id": ["S1"]}), dmat, threshold_km=2.0)

    for bad_r in (0.0, -1.0, float("nan"), float("inf")):
        with pytest.raises(AnalysisValidationError):
            evaluate_coverage(demand_gdf, pd.DataFrame({"station_id": ["S1"]}), dmat, threshold_km=bad_r)


def test_unavailable_vs_unreachable_status_handling() -> None:
    demand_gdf = _controlled_demand_gdf()
    stations_df = pd.DataFrame({"station_id": ["S1", "S2"]})
    # A: covered by S1 even though S2 is UNAVAILABLE -> definitively COVERED
    # B: S1 is 3.0 km (>2.0) and S2 is UNAVAILABLE -> STATUS_UNAVAILABLE (S2 might have been <=2.0!)
    # C: both UNREACHABLE -> STATUS_UNREACHABLE
    dmat = _controlled_matrix(
        ["A", "B", "C"],
        ["S1", "S2"],
        [[1.0, np.nan], [3.0, np.nan], [np.nan, np.nan]],
        [[PAIR_AVAILABLE, PAIR_UNAVAILABLE], [PAIR_AVAILABLE, PAIR_UNAVAILABLE], [PAIR_UNREACHABLE, PAIR_UNREACHABLE]],
    )
    res = evaluate_coverage(demand_gdf, stations_df, dmat, threshold_km=2.0)
    df = res.cell_results_df.set_index("cell_id")
    assert df.loc["A", "coverage_status"] == STATUS_COVERED
    assert df.loc["B", "coverage_status"] == STATUS_UNAVAILABLE
    assert pd.isna(df.loc["B", "coverage_indicator"])
    assert df.loc["C", "coverage_status"] == STATUS_UNREACHABLE
    assert df.loc["C", "coverage_indicator"] == 0
