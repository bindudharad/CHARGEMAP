"""Tests for MasterAnalysisDataset construction, fingerprint determinism, weight discovery, and bugfix verification."""

from __future__ import annotations

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Polygon

from src.analysis.analysis_validation import AnalysisValidationError
from src.optimization import build_optimization_coverage_inputs, prepare_optimization_workspace
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED
from src.workflow import build_master_analysis_dataset


def _make_small_master_inputs():
    polys = [
        Polygon([(77.10, 13.34), (77.104, 13.34), (77.104, 13.344), (77.10, 13.344)]),
        Polygon([(77.104, 13.34), (77.108, 13.34), (77.108, 13.344), (77.104, 13.344)]),
        Polygon([(77.14, 13.34), (77.144, 13.34), (77.144, 13.344), (77.14, 13.344)]),
    ]
    grid = gpd.GeoDataFrame(
        [{"cell_id": f"G_{i+1}", "geometry": p} for i, p in enumerate(polys)],
        crs=CRS_GEOGRAPHIC,
    )
    demand = pd.DataFrame(
        [
            {"cell_id": "G_1", "ev_demand_proxy": 20.0, "demand_score": 25.0, "road_density": 0.4},
            {"cell_id": "G_2", "ev_demand_proxy": 55.0, "demand_score": 60.0, "road_density": 0.7},
            {"cell_id": "G_3", "ev_demand_proxy": 90.0, "demand_score": 95.0, "road_density": 0.9},
        ]
    )
    stations = pd.DataFrame(
        [
            {"station_id": "EX_1", "latitude": 13.342, "longitude": 77.102, "data_origin": "SYNTHETIC"},
        ]
    )
    candidates = pd.DataFrame(
        [
            {"candidate_id": "CAND_A", "latitude": 13.342, "longitude": 77.142, "data_origin": "SYNTHETIC"},
            {"candidate_id": "CAND_B", "latitude": 13.342, "longitude": 77.106, "data_origin": "SYNTHETIC"},
        ]
    )
    return grid, demand, stations, candidates


def test_real_master_dataset_loads_dynamically_and_preserves_crs() -> None:
    master_a = build_master_analysis_dataset(weight_field="demand_score")
    master_b = build_master_analysis_dataset(weight_field="demand_score")

    assert master_a.dataset_fingerprint == master_b.dataset_fingerprint
    assert master_a.run_id != master_b.run_id
    assert len(master_a.grid_demand_gdf) > 0
    assert len(master_a.grid_demand_gdf) == master_a.quality_report["grid_cells"]
    assert master_a.grid_demand_gdf["cell_id"].is_unique
    assert master_a.stations_gdf["station_id"].is_unique
    assert master_a.candidates_gdf["candidate_id"].is_unique
    assert str(master_a.grid_demand_gdf.crs).upper() == CRS_GEOGRAPHIC
    assert master_a.projected_crs == CRS_PROJECTED
    assert "demand_score" in master_a.available_weight_fields
    assert master_a.weight_status.available is True
    assert "rep_point_method" in master_a.grid_demand_gdf.columns
    assert "proj_x_m" in master_a.grid_demand_gdf.columns
    assert "proj_y_m" in master_a.grid_demand_gdf.columns
    assert any("Synthetic" in row["provenance"] for row in master_a.provenance_table)


def test_master_equal_weights_and_source_immutability() -> None:
    grid, demand, stations, candidates = _make_small_master_inputs()
    orig_cols = list(demand.columns)
    orig_grid_cols = list(grid.columns)

    master_weighted = build_master_analysis_dataset(
        grid_gdf=grid,
        demand_df=demand,
        stations_df=stations,
        candidates_df=candidates,
        weight_field="demand_score",
        equal_weights=False,
    )
    master_equal = build_master_analysis_dataset(
        grid_gdf=grid,
        demand_df=demand,
        stations_df=stations,
        candidates_df=candidates,
        weight_field="demand_score",
        equal_weights=True,
    )

    assert list(demand.columns) == orig_cols
    assert list(grid.columns) == orig_grid_cols
    assert master_weighted.dataset_fingerprint != master_equal.dataset_fingerprint
    assert master_equal.weight_definition["field"] == "equal_weights"
    assert (master_equal.grid_demand_gdf["demand_weight"] == 1.0).all()
    assert master_weighted.grid_demand_gdf["demand_weight"].tolist() == [25.0, 60.0, 95.0]


def test_master_partial_table_override_rejected() -> None:
    grid, demand, _, _ = _make_small_master_inputs()
    with pytest.raises(AnalysisValidationError):
        build_master_analysis_dataset(grid_gdf=grid, demand_df=demand)


def test_optimization_coverage_matrix_area_coverage_bugfix() -> None:
    opt_ws = prepare_optimization_workspace(weight_field="demand_score")
    cov_in = build_optimization_coverage_inputs(
        opt_ws=opt_ws,
        threshold_km=2.0,
        distance_method="haversine",
        use_cache=False,
    )
    assert cov_in.existing_area_coverage_pct is not None
    assert 0.0 < cov_in.existing_area_coverage_pct <= 100.0
