"""Unit tests for clustering_metrics (valid/invalid partitions, DBSCAN noise exclusion)."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import box

from src.analysis.clustering.clustering_data import build_clustering_dataset
from src.analysis.clustering.clustering_metrics import (
    build_evaluation_comparison_table,
    evaluate_clustering_metrics,
)
from src.analysis.clustering.clustering_preprocessing import prepare_clustering_inputs
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


def _metrics_prep():
    cells = [
        {"cell_id": f"C{i}", "geometry": box(77.1 + i * 0.002, 13.34, 77.101 + i * 0.002, 13.341)}
        for i in range(6)
    ]
    demand = pd.DataFrame(
        {
            "cell_id": [f"C{i}" for i in range(6)],
            "ev_demand_proxy": [90.0, 88.0, 92.0, 20.0, 18.0, 22.0],
            "population_proxy": [80.0, 82.0, 79.0, 25.0, 22.0, 20.0],
        }
    )
    ds = build_clustering_dataset(gpd.GeoDataFrame(cells, crs=CRS_GEOGRAPHIC), demand, projected_crs=CRS_PROJECTED)
    return prepare_clustering_inputs(
        ds.merged_gdf,
        mode="demand_profile",
        selected_features=["ev_demand_proxy", "population_proxy"],
        scaling_method="standard",
    )


def test_metrics_valid_invalid_and_dbscan_noise_exclusion() -> None:
    prep = _metrics_prep()

    # Valid 2-cluster partition
    rep_valid = evaluate_clustering_metrics(
        prep,
        labels=np.array([0, 0, 0, 1, 1, 1]),
        algorithm_name="K-Means",
        objective_label="Inertia",
        objective_value=0.45,
    )
    assert rep_valid.metrics_valid is True
    assert rep_valid.silhouette_score > 0.7
    assert rep_valid.davies_bouldin_index < 0.5
    assert rep_valid.calinski_harabasz_index > 10.0

    # Single cluster -> unavailable (None, never 0.0)
    rep_one = evaluate_clustering_metrics(prep, labels=np.array([0, 0, 0, 0, 0, 0]), algorithm_name="K-Means")
    assert rep_one.metrics_valid is False
    assert rep_one.silhouette_score is None
    assert rep_one.davies_bouldin_index is None
    assert rep_one.calinski_harabasz_index is None

    # Every sample singleton -> unavailable
    rep_singletons = evaluate_clustering_metrics(prep, labels=np.array([0, 1, 2, 3, 4, 5]), algorithm_name="K-Means")
    assert rep_singletons.metrics_valid is False
    assert rep_singletons.silhouette_score is None

    # DBSCAN with noise (-1) excluded cleanly
    rep_db = evaluate_clustering_metrics(
        prep,
        labels=np.array([0, 0, -1, 1, 1, -1]),
        algorithm_name="DBSCAN",
        is_dbscan=True,
    )
    assert rep_db.evaluated_samples == 4
    assert rep_db.excluded_noise_count == 2
    assert rep_db.metrics_valid is True

    table = build_evaluation_comparison_table([rep_valid, rep_db])
    assert len(table) == 2
    assert table.loc[table["Algorithm"] == "K-Means", "Noise Points"].iloc[0] == "Not applicable"
