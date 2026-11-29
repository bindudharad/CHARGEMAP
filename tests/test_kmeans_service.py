"""Unit tests for kmeans_service (known clusters, reproducibility, K validation, PCA)."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.clustering.clustering_data import build_clustering_dataset
from src.analysis.clustering.clustering_preprocessing import prepare_clustering_inputs
from src.analysis.clustering.kmeans_service import (
    compute_pca_projection,
    run_kmeans,
    run_kmeans_k_diagnostics,
)
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


def _controlled_kmeans_prep(mode: str = "demand_profile"):
    cells = []
    rows = []
    # Two clearly separated groups of 4 cells each
    for idx in range(8):
        lat_off = 0.0 if idx < 4 else 0.04
        lon_off = (idx % 4) * 0.004 + (0.0 if idx < 4 else 0.04)
        cells.append(
            {
                "cell_id": f"C_{idx+1:02d}",
                "geometry": box(77.08 + lon_off, 13.32 + lat_off, 77.083 + lon_off, 13.323 + lat_off),
            }
        )
        rows.append(
            {
                "cell_id": f"C_{idx+1:02d}",
                "ev_demand_proxy": 88.0 + (idx % 4) if idx < 4 else 18.0 + (idx % 4),
                "population_proxy": 80.0 + (idx % 4) if idx < 4 else 22.0 + (idx % 4),
                "commercial_activity": 90.0 - (idx % 4) if idx < 4 else 15.0 + (idx % 4),
            }
        )
    grid = gpd.GeoDataFrame(cells, crs=CRS_GEOGRAPHIC)
    demand = pd.DataFrame(rows)
    ds = build_clustering_dataset(grid, demand, projected_crs=CRS_PROJECTED)
    feats = None if mode == "geographical" else ["ev_demand_proxy", "population_proxy", "commercial_activity"]
    return prepare_clustering_inputs(ds.merged_gdf, mode=mode, selected_features=feats, scaling_method="standard")


def test_kmeans_recovers_known_groups_and_is_reproducible() -> None:
    prep = _controlled_kmeans_prep("demand_profile")
    r1 = run_kmeans(prep, k=2, random_seed=42, n_init=20)
    r2 = run_kmeans(prep, k=2, random_seed=42, n_init=20)

    assert len(r1.labels) == 8
    assert r1.centroids_transformed.shape == (2, 3)
    assert r1.inertia >= 0.0 and np.isfinite(r1.inertia)
    assert np.array_equal(r1.labels, r2.labels)
    # First 4 share one cluster, last 4 share the other
    assert len(set(r1.labels[:4])) == 1
    assert len(set(r1.labels[4:])) == 1
    assert r1.labels[0] != r1.labels[4]

    diag = run_kmeans_k_diagnostics(prep, k_min=2, k_max=5)
    assert list(diag["k"]) == [2, 3, 4, 5]
    assert diag["inertia"].is_monotonic_decreasing
    assert diag.loc[diag["k"] == 2, "silhouette_score"].iloc[0] > 0.7

    pca_res = compute_pca_projection(prep, r1.centroids_transformed)
    assert pca_res is not None
    assert len(pca_res["pc1"]) == 8
    assert pca_res["centroids_2d"].shape == (2, 2)


def test_kmeans_validation_k_bounds_and_duplicates() -> None:
    prep = _controlled_kmeans_prep("geographical")
    with pytest.raises(AnalysisValidationError):
        run_kmeans(prep, k=1)
    with pytest.raises(AnalysisValidationError):
        run_kmeans(prep, k=9)

    # Duplicate identical observations < K rejected cleanly
    grid = gpd.GeoDataFrame(
        {"cell_id": ["D1", "D2", "D3"], "geometry": [box(77.1, 13.34, 77.105, 13.345)] * 3},
        crs=CRS_GEOGRAPHIC,
    )
    demand = pd.DataFrame({"cell_id": ["D1", "D2", "D3"], "ev_demand_proxy": [50.0, 50.0, 50.0]})
    ds_dup = build_clustering_dataset(grid, demand, projected_crs=CRS_PROJECTED)
    prep_dup = prepare_clustering_inputs(ds_dup.merged_gdf, mode="geographical", scaling_method="none")
    with pytest.raises(AnalysisValidationError, match="distinct"):
        run_kmeans(prep_dup, k=2)
