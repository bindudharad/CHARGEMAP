"""Unit tests for kmedoids_service (PAM swap, actual medoids, Euclidean/Manhattan, memory cap)."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.clustering.clustering_data import build_clustering_dataset
from src.analysis.clustering.clustering_preprocessing import prepare_clustering_inputs
from src.analysis.clustering.kmedoids_service import (
    compute_pairwise_distance_matrix,
    run_kmedoids,
    run_kmedoids_k_diagnostics,
)
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


def _medoid_test_prep():
    # Two clear clusters with obvious central medoid cells
    pts = [
        ("M1_A", 77.100, 13.340, 80.0, 80.0),
        ("M1_CENTER", 77.101, 13.341, 85.0, 85.0),
        ("M1_B", 77.102, 13.342, 90.0, 90.0),
        ("M2_A", 77.140, 13.380, 15.0, 15.0),
        ("M2_CENTER", 77.141, 13.381, 20.0, 20.0),
        ("M2_B", 77.142, 13.382, 25.0, 25.0),
    ]
    grid = gpd.GeoDataFrame(
        [{"cell_id": cid, "geometry": box(lon, lat, lon + 0.0005, lat + 0.0005)} for cid, lon, lat, _, _ in pts],
        crs=CRS_GEOGRAPHIC,
    )
    demand = pd.DataFrame(
        [{"cell_id": cid, "ev_demand_proxy": ev, "population_proxy": pop} for cid, _, _, ev, pop in pts]
    )
    ds = build_clustering_dataset(grid, demand, projected_crs=CRS_PROJECTED)
    return prepare_clustering_inputs(
        ds.merged_gdf,
        mode="demand_profile",
        selected_features=["ev_demand_proxy", "population_proxy"],
        scaling_method="standard",
    )


def test_kmedoids_pam_selects_actual_central_medoids_and_both_metrics() -> None:
    prep = _medoid_test_prep()

    res_euc = run_kmedoids(prep, k=2, metric="euclidean", init_method="build", random_seed=42)
    assert res_euc.converged is True
    assert set(res_euc.medoid_cell_ids) == {"M1_CENTER", "M2_CENTER"}
    assert all(cid in prep.cell_ids for cid in res_euc.medoid_cell_ids)
    assert np.isfinite(res_euc.objective_cost) and res_euc.objective_cost > 0.0

    # Manhattan metric + random init reproducibility
    res_man1 = run_kmedoids(prep, k=2, metric="manhattan", init_method="random", random_seed=42)
    res_man2 = run_kmedoids(prep, k=2, metric="manhattan", init_method="random", random_seed=42)
    assert np.array_equal(res_man1.labels, res_man2.labels)
    assert res_man1.medoid_cell_ids == res_man2.medoid_cell_ids
    # PAM swap finds optimal centers even from random seed
    assert set(res_man1.medoid_cell_ids) == {"M1_CENTER", "M2_CENTER"}

    diag = run_kmedoids_k_diagnostics(prep, k_min=2, k_max=4, metric="manhattan")
    assert list(diag["k"]) == [2, 3, 4]
    assert diag["objective_cost"].is_monotonic_decreasing


def test_kmedoids_validation_and_memory_limit() -> None:
    prep = _medoid_test_prep()
    with pytest.raises(AnalysisValidationError):
        run_kmedoids(prep, k=1)
    with pytest.raises(AnalysisValidationError):
        run_kmedoids(prep, k=10)
    with pytest.raises(AnalysisValidationError, match="Unsupported"):
        run_kmedoids(prep, k=2, metric="cosine")
    with pytest.raises(AnalysisValidationError, match="pairwise matrix cap"):
        compute_pairwise_distance_matrix(prep.X_transformed, metric="euclidean", max_samples=4)
