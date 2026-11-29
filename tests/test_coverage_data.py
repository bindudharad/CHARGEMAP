"""Tests for coverage data loading, representative points, weight checks, and cluster linkage."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import Polygon

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.coverage.coverage_data import (
    discover_demand_weight_fields,
    extract_valid_cluster_labels,
    load_coverage_workspace,
)
from src.analysis.coverage.coverage_preprocessing import (
    prepare_coverage_demand_cells,
    prepare_station_records,
    validate_demand_weights,
)
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


def _sample_grid_and_demand():
    # L-shaped polygon whose centroid falls OUTSIDE the polygon -> tests representative_point fallback!
    l_poly = Polygon([(77.10, 13.34), (77.11, 13.34), (77.11, 13.342), (77.102, 13.342), (77.102, 13.35), (77.10, 13.35)])
    sq_poly = Polygon([(77.12, 13.34), (77.125, 13.34), (77.125, 13.345), (77.12, 13.345)])
    grid = gpd.GeoDataFrame(
        [{"cell_id": "C_L", "geometry": l_poly}, {"cell_id": "C_SQ", "geometry": sq_poly}],
        crs=CRS_GEOGRAPHIC,
    )
    demand = pd.DataFrame(
        [
            {"cell_id": "C_L", "ev_demand_proxy": 80.0, "demand_score": 75.0, "data_origin": "SYNTHETIC"},
            {"cell_id": "C_SQ", "ev_demand_proxy": 40.0, "demand_score": 45.0, "data_origin": "SYNTHETIC"},
        ]
    )
    return grid, demand


def test_representative_point_fallback_for_concave_cell() -> None:
    grid, demand = _sample_grid_and_demand()
    merged_gdf, w_status, notes = prepare_coverage_demand_cells(grid, demand, weight_field="demand_score")
    assert len(merged_gdf) == 2
    assert w_status.available is True
    methods = dict(zip(merged_gdf["cell_id"], merged_gdf["rep_point_method"]))
    assert methods["C_L"] == "representative_point"
    assert methods["C_SQ"] == "centroid"
    assert any("representative_point" in n for n in notes)


def test_duplicate_ids_missing_crs_and_bad_geoms_rejected() -> None:
    grid, demand = _sample_grid_and_demand()

    # Duplicate cell_id
    dup_grid = pd.concat([grid, grid.iloc[[0]]], ignore_index=True)
    with pytest.raises(AnalysisValidationError):
        prepare_coverage_demand_cells(dup_grid, demand)

    # Missing CRS
    no_crs = grid.set_crs(None, allow_override=True)
    with pytest.raises(AnalysisValidationError):
        prepare_coverage_demand_cells(no_crs, demand)

    # Duplicate station_id
    stns = pd.DataFrame(
        [
            {"station_id": "S1", "latitude": 13.34, "longitude": 77.10},
            {"station_id": "S1", "latitude": 13.35, "longitude": 77.11},
        ]
    )
    with pytest.raises(AnalysisValidationError):
        prepare_station_records(stns)


def test_demand_weight_validation_edges() -> None:
    df = pd.DataFrame({"cell_id": ["A", "B"], "w": [10.0, 20.0]})
    assert validate_demand_weights(df, "w").available is True

    # Missing column
    assert validate_demand_weights(df, "missing_col").available is False
    # Negative weight
    df_neg = pd.DataFrame({"cell_id": ["A", "B"], "w": [-1.0, 20.0]})
    assert validate_demand_weights(df_neg, "w").available is False
    # Missing value
    df_nan = pd.DataFrame({"cell_id": ["A", "B"], "w": [np.nan, 20.0]})
    assert validate_demand_weights(df_nan, "w").available is False
    # Non-numeric
    df_str = pd.DataFrame({"cell_id": ["A", "B"], "w": ["bad", "20.0"]})
    assert validate_demand_weights(df_str, "w").available is False
    # Zero total
    df_zero = pd.DataFrame({"cell_id": ["A", "B"], "w": [0.0, 0.0]})
    assert validate_demand_weights(df_zero, "w").available is False


def test_real_workspace_loads_and_cluster_stale_check() -> None:
    ws = load_coverage_workspace("demand_score")
    assert len(ws.demand_gdf) == 315
    assert len(ws.stations_gdf) == 12
    assert ws.candidates_gdf is not None and len(ws.candidates_gdf) == 40
    assert ws.projected_crs == CRS_PROJECTED
    assert "demand_score" in discover_demand_weight_fields(ws.demand_gdf)

    # Unavailable when no session clustering exists
    res_none = extract_valid_cluster_labels({}, ws.demand_gdf)
    assert res_none["available"] is False

    # Stale clustering rejected cleanly
    stale_state = {
        "clustering_run_state": {
            "assignments": {"K-Means": pd.DataFrame([{"cell_id": "WRONG_ID", "cluster_id": 0, "cluster_label": "Cluster 0"}])},
            "meta": {"K-Means": {"run_id": "CLU_OLD", "algorithm": "K-Means", "clustering_mode": "geographical"}},
        }
    }
    res_stale = extract_valid_cluster_labels(stale_state, ws.demand_gdf)
    assert res_stale["available"] is False
