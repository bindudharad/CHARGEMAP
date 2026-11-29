"""End-to-end controlled deterministic fixture & real-data tests for the ChargeMap integrated workflow."""

from __future__ import annotations

import math

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Polygon

from src.utils.constants import CRS_GEOGRAPHIC
from src.workflow import (
    STATUS_COMPLETED,
    STATUS_COMPLETED_WITH_WARNINGS,
    IntegratedWorkflowConfig,
    build_master_analysis_dataset,
    run_integrated_workflow,
)


def _controlled_small_fixture():
    """
    Create a tiny 4-cell synthetic GIS fixture with exact known geometry, clusters, and optimal MCLP solution:
      - Cluster West (C_1, C_2): near x=77.10, served already by EX_W (G1 covered, G2 covered) -> total covered = 30
      - Cluster East (C_3, C_4): ~4.4 km away near x=77.14 (both UNCOVERED at R=1.5 km!)
          * C_3 weight = 80.0 (77.140, 13.340)
          * C_4 weight = 90.0 (77.142, 13.340)
      - Candidate sites:
          * CAND_FAR_LOW (near C_1, 0 uncovered weight)
          * CAND_EAST (77.141, 13.341) within ~0.2 km of BOTH C_3 and C_4 -> covers 80 + 90 = 170.0 weight!
    With budget P=1 and R=1.5 km, ANY exact MCLP solver MUST pick ['CAND_EAST'] with objective = 170.0.
    """
    specs = [
        ("C_1", 77.099, 13.339, 10.0, 10.0, 0.2),
        ("C_2", 77.101, 13.339, 20.0, 20.0, 0.3),
        ("C_3", 77.139, 13.339, 80.0, 80.0, 0.8),
        ("C_4", 77.141, 13.339, 90.0, 90.0, 0.9),
    ]
    grid_rows = []
    dem_rows = []
    for cid, lon, lat, ev_p, d_score, r_den in specs:
        poly = Polygon([(lon, lat), (lon + 0.002, lat), (lon + 0.002, lat + 0.002), (lon, lat + 0.002)])
        grid_rows.append({"cell_id": cid, "geometry": poly})
        dem_rows.append(
            {
                "cell_id": cid,
                "ev_demand_proxy": ev_p,
                "demand_score": d_score,
                "road_density": r_den,
                "data_origin": "SYNTHETIC",
            }
        )

    grid = gpd.GeoDataFrame(grid_rows, crs=CRS_GEOGRAPHIC)
    demand = pd.DataFrame(dem_rows)
    stations = pd.DataFrame(
        [{"station_id": "EX_W", "latitude": 13.340, "longitude": 77.101, "data_origin": "SYNTHETIC"}]
    )
    candidates = pd.DataFrame(
        [
            {"candidate_id": "CAND_WEST", "latitude": 13.340, "longitude": 77.100, "data_origin": "SYNTHETIC"},
            {"candidate_id": "CAND_EAST", "latitude": 13.340, "longitude": 77.141, "data_origin": "SYNTHETIC"},
        ]
    )
    boundary = gpd.GeoDataFrame(
        [{"name": "Test Area", "geometry": Polygon([(77.095, 13.335), (77.146, 13.335), (77.146, 13.345), (77.095, 13.345)])}],
        crs=CRS_GEOGRAPHIC,
    )
    return build_master_analysis_dataset(
        grid_gdf=grid,
        demand_df=demand,
        stations_df=stations,
        candidates_df=candidates,
        boundary_gdf=boundary,
        weight_field="demand_score",
        boundary_name="Controlled GIS Fixture",
    )


def test_controlled_fixture_exact_end_to_end_mathematics() -> None:
    master = _controlled_small_fixture()
    cfg = IntegratedWorkflowConfig(
        distance_method="euclidean",
        coverage_threshold_km=1.5,
        weight_field="demand_score",
        similarity_features=("ev_demand_proxy", "demand_score", "road_density"),
        clustering_algorithm="K-Means",
        clustering_mode="geographical",
        clustering_k=2,
        clustering_features=("ev_demand_proxy", "demand_score", "road_density"),
        station_budget_p=1,
        compute_area_coverage=True,
    )
    run = run_integrated_workflow(config=cfg, master_override=master)

    assert run.overall_status in (STATUS_COMPLETED, STATUS_COMPLETED_WITH_WARNINGS)
    assert run.cross_validation is not None and run.cross_validation.passed is True

    # 1. Exact baseline coverage: C_1 & C_2 covered (weight=30/200=15%), C_3 & C_4 uncovered (weight=170)
    cov_m = run.coverage_result.metrics
    assert cov_m.covered_cells == 2
    assert cov_m.uncovered_cells == 2
    assert cov_m.count_coverage_pct == pytest.approx(50.0, abs=1e-6)
    assert cov_m.demand_weighted_coverage_pct == pytest.approx(15.0, abs=1e-6)

    # 2. Spatial clustering separates West (C_1, C_2) from East (C_3, C_4)
    assign_df = run.clustering_result.assignments_df.set_index("cell_id")
    assert assign_df.loc["C_1", "cluster_id"] == assign_df.loc["C_2", "cluster_id"]
    assert assign_df.loc["C_3", "cluster_id"] == assign_df.loc["C_4", "cluster_id"]
    assert assign_df.loc["C_1", "cluster_id"] != assign_df.loc["C_3", "cluster_id"]

    # 3. Exact MCLP selects CAND_EAST covering C_3 + C_4 (objective = 170.0) -> 100% coverage!
    opt = run.optimization_result
    assert opt.is_optimal is True
    assert opt.selected_candidate_ids == ["CAND_EAST"]
    assert opt.objective_value == pytest.approx(170.0, abs=1e-4)
    assert opt.newly_covered_cells == 2
    assert opt.newly_covered_demand_weight == pytest.approx(170.0, abs=1e-4)
    assert opt.recomputed_count_coverage_pct == pytest.approx(100.0, abs=1e-6)
    assert opt.recomputed_weighted_coverage_pct == pytest.approx(100.0, abs=1e-6)

    # 4. Complete traceability links CAND_EAST -> {C_3, C_4}
    tr = run.traceability_df
    assert set(tr["selected_candidate_id"]) == {"CAND_EAST"}
    assert set(tr["newly_covered_cell_id"]) == {"C_3", "C_4"}


def test_real_tumakuru_workflow_e2e_completes_cleanly() -> None:
    cfg = IntegratedWorkflowConfig(
        distance_method="haversine",
        coverage_threshold_km=2.0,
        clustering_algorithm="K-Means",
        clustering_mode="demand_profile",
        clustering_k=4,
        station_budget_p=5,
    )
    run = run_integrated_workflow(cfg)

    assert run.overall_status in (STATUS_COMPLETED, STATUS_COMPLETED_WITH_WARNINGS)
    assert run.cross_validation is not None
    assert run.cross_validation.passed is True
    assert len(run.optimization_result.selected_candidate_ids) == 5
    assert run.optimization_result.newly_covered_cells > 0
    assert run.optimization_result.recomputed_weighted_coverage_pct > run.coverage_result.metrics.demand_weighted_coverage_pct
