"""Unit tests for dbscan_service (dense clusters, noise, Haversine radians, edge cases)."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.clustering.clustering_data import build_clustering_dataset
from src.analysis.clustering.clustering_preprocessing import prepare_clustering_inputs
from src.analysis.clustering.dbscan_service import (
    EARTH_RADIUS_MEAN_KM,
    compute_k_distance_curve,
    run_dbscan,
)
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


def _dense_and_noise_geo_prep():
    cells = []
    rows = []
    # Dense Cluster A (4 tightly packed cells near 13.340, 77.100 -> ~200m spacing)
    for i in range(4):
        d = i * 0.0015
        cells.append({"cell_id": f"A{i}", "geometry": box(77.100 + d, 13.340, 77.101 + d, 13.341)})
        rows.append({"cell_id": f"A{i}", "ev_demand_proxy": 85.0})
    # Dense Cluster B (4 tightly packed cells ~4 km NE)
    for i in range(4):
        d = i * 0.0015
        cells.append({"cell_id": f"B{i}", "geometry": box(77.130 + d, 13.370, 77.131 + d, 13.371)})
        rows.append({"cell_id": f"B{i}", "ev_demand_proxy": 75.0})
    # Isolated noise point far away
    cells.append({"cell_id": "N1", "geometry": box(77.050, 13.300, 77.051, 13.301)})
    rows.append({"cell_id": "N1", "ev_demand_proxy": 20.0})

    ds = build_clustering_dataset(
        gpd.GeoDataFrame(cells, crs=CRS_GEOGRAPHIC),
        pd.DataFrame(rows),
        projected_crs=CRS_PROJECTED,
    )
    return prepare_clustering_inputs(ds.merged_gdf, mode="geographical", scaling_method="none")


def test_dbscan_identifies_two_dense_clusters_and_noise_in_utm_and_haversine() -> None:
    prep = _dense_and_noise_geo_prep()

    res_utm = run_dbscan(prep, eps=400.0, min_samples=3, metric="euclidean")
    assert res_utm.n_clusters == 2
    assert res_utm.n_noise == 1
    assert res_utm.labels[-1] == -1
    assert res_utm.point_roles[-1] == "Noise"

    # Haversine mode: eps in km converted cleanly to radians
    res_hav = run_dbscan(prep, eps=0.4, min_samples=3, metric="haversine")
    assert res_hav.eps_internal == pytest.approx(0.4 / EARTH_RADIUS_MEAN_KM, rel=1e-12)
    assert res_hav.n_clusters == 2
    assert res_hav.n_noise == 1

    kdist = compute_k_distance_curve(prep, min_samples=3, metric="haversine")
    assert len(kdist) == 9
    assert kdist["kth_distance"].is_monotonic_increasing


def test_dbscan_edge_cases_all_noise_single_cluster_and_invalid_params() -> None:
    prep = _dense_and_noise_geo_prep()

    # Tiny epsilon -> all noise
    res_all_noise = run_dbscan(prep, eps=1.0, min_samples=3, metric="euclidean")
    assert res_all_noise.n_clusters == 0
    assert res_all_noise.n_noise == 9
    assert res_all_noise.noise_pct == 100.0

    # Huge epsilon -> single cluster
    res_one = run_dbscan(prep, eps=25_000.0, min_samples=2, metric="euclidean")
    assert res_one.n_clusters == 1
    assert res_one.n_noise == 0

    with pytest.raises(AnalysisValidationError):
        run_dbscan(prep, eps=-10.0, min_samples=3)
    with pytest.raises(AnalysisValidationError):
        run_dbscan(prep, eps=200.0, min_samples=0)
