"""Unit tests for cluster_interpretation (original-scale stats, relative tiers, noise)."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import box

from src.analysis.clustering.cluster_interpretation import summarize_and_interpret_clusters
from src.analysis.clustering.clustering_data import build_clustering_dataset
from src.analysis.clustering.clustering_preprocessing import prepare_clustering_inputs
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


def test_cluster_interpretation_preserves_original_scale_and_separates_noise() -> None:
    cells = [
        {"cell_id": f"C{i}", "geometry": box(77.1 + i * 0.002, 13.34, 77.101 + i * 0.002, 13.341)}
        for i in range(5)
    ]
    demand = pd.DataFrame(
        {
            "cell_id": [f"C{i}" for i in range(5)],
            "zone_type": ["Commercial", "Commercial", "Residential", "Residential", "Industrial"],
            "ev_demand_proxy": [95.0, 91.0, 25.0, 29.0, 50.0],
            "population_proxy": [80.0, 84.0, 30.0, 26.0, 45.0],
        }
    )
    ds = build_clustering_dataset(gpd.GeoDataFrame(cells, crs=CRS_GEOGRAPHIC), demand, projected_crs=CRS_PROJECTED)
    prep = prepare_clustering_inputs(
        ds.merged_gdf,
        mode="demand_profile",
        selected_features=["ev_demand_proxy", "population_proxy"],
        scaling_method="standard",
    )

    out = summarize_and_interpret_clusters(
        prep,
        labels=np.array([0, 0, 1, 1, -1]),
        algorithm_name="DBSCAN",
    )
    sdf = out["summary_df"]
    assert list(sdf["cluster_label"]) == ["Cluster 0", "Cluster 1", "Noise (-1)"]
    # Original-scale mean preserved (93.0, NOT standardized Z-score!)
    assert sdf.loc[sdf["cluster_id"] == 0, "mean_ev_demand_proxy"].iloc[0] == 93.0
    assert sdf.loc[sdf["cluster_id"] == 0, "relative_demand_tier"].iloc[0] == "Relatively high demand (SYNTHETIC)"
    assert sdf.loc[sdf["cluster_id"] == 1, "relative_demand_tier"].iloc[0] == "Relatively low demand (SYNTHETIC)"
    assert sdf.loc[sdf["cluster_id"] == -1, "relative_demand_tier"].iloc[0] == "Noise / Unclustered"
    assert len(out["interpretations"]) == 3
