"""Integration & Streamlit AppTest verification for Spatial Clustering Studio."""

from __future__ import annotations

import io
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest

from src.analysis.clustering.clustering_comparison import run_algorithm_comparison
from src.analysis.clustering.clustering_data import load_clustering_dataset
from src.analysis.clustering.clustering_export import (
    build_assignment_dataframe,
    create_run_metadata,
    export_cluster_geojson_bytes,
)
from src.analysis.clustering.clustering_preprocessing import prepare_clustering_inputs
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED
from src.visualization.clustering_charts import (
    cluster_distribution_chart,
    cluster_profile_heatmap,
    cluster_spatial_scatter,
    cross_algorithm_overlap_heatmap,
    dbscan_k_distance_chart,
    dbscan_noise_breakdown_chart,
    educational_medoid_vs_centroid_chart,
    kmeans_elbow_chart,
    kmeans_silhouette_chart,
    kmedoids_objective_chart,
    pca_projection_scatter,
)
from src.visualization.clustering_map import build_cluster_map
from src.visualization.overview_metrics import collect_overview_payload

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_real_project_geographical_and_demand_clustering_integration() -> None:
    ds = load_clustering_dataset()
    assert len(ds.merged_gdf) == 315
    assert ds.projected_crs == CRS_PROJECTED

    # 1. Geographical clustering (UTM metres + Haversine DBSCAN)
    prep_geo = prepare_clustering_inputs(ds.merged_gdf, mode="geographical", scaling_method="none")
    comp_geo = run_algorithm_comparison(
        prep_geo,
        kmeans_k=4,
        dbscan_eps=750.0,
        dbscan_min_samples=5,
        dbscan_metric="euclidean",
        kmedoids_k=4,
        kmedoids_metric="euclidean",
        random_seed=42,
    )
    assert len(comp_geo.kmeans_result.labels) == 315
    assert len(comp_geo.dbscan_result.labels) == 315
    assert len(comp_geo.kmedoids_result.labels) == 315
    assert all(cid in prep_geo.cell_ids for cid in comp_geo.kmedoids_result.medoid_cell_ids)

    # 2. Demand-profile clustering using real discovered features
    feats = ds.feature_report.available_features[:5]
    prep_dem = prepare_clustering_inputs(
        ds.merged_gdf,
        mode="demand_profile",
        selected_features=feats,
        scaling_method="standard",
    )
    comp_dem = run_algorithm_comparison(
        prep_dem,
        kmeans_k=4,
        dbscan_eps=1.35,
        dbscan_min_samples=5,
        dbscan_metric="euclidean",
        kmedoids_k=4,
        kmedoids_metric="manhattan",
        random_seed=42,
    )
    assert comp_dem.kmeans_eval.silhouette_score is not None
    assert comp_dem.kmedoids_eval.silhouette_score is not None

    meta = create_run_metadata(
        "K-Medoids (PAM)",
        prep_dem,
        comp_dem.kmedoids_result.parameters,
        comp_dem.kmedoids_eval,
        ds.dataset_fingerprint,
        ds.projected_crs,
        comp_dem.kmedoids_result.runtime_sec,
        random_seed=42,
    )
    assign_df = build_assignment_dataframe(
        prep_dem,
        comp_dem.kmedoids_result.labels,
        meta,
        distances_to_rep=comp_dem.kmedoids_result.distances_to_medoid,
        rep_distance_col="distance_to_medoid",
        medoid_cell_ids=comp_dem.kmedoids_result.medoid_cell_ids,
    )
    geojson_bytes = export_cluster_geojson_bytes(prep_dem, assign_df)
    gdf_export = gpd.read_file(io.BytesIO(geojson_bytes))
    assert str(gdf_export.crs) == CRS_GEOGRAPHIC
    assert len(gdf_export) == 315

    # Charts & Map execute cleanly
    clustered_gdf = prep_dem.eligible_gdf.merge(
        assign_df[["cell_id", "cluster_id", "cluster_label"]], on="cell_id", how="left"
    )
    assert build_cluster_map(
        clustered_gdf,
        "K-Medoids",
        boundary_gdf=ds.boundary_gdf,
        medoids_df=comp_dem.kmedoids_result.medoids_df,
        show_medoid_spokes=True,
        show_cluster_extents=True,
    ) is not None
    assert len(cluster_distribution_chart(comp_dem.kmedoids_summary["summary_df"], "K-Medoids").data) == 1
    assert len(cluster_spatial_scatter(assign_df, "K-Medoids", medoids_df=comp_dem.kmedoids_result.medoids_df).data) >= 4
    assert len(cluster_profile_heatmap(comp_dem.kmedoids_summary["summary_df"], feats, "K-Medoids").data) == 1
    assert len(cross_algorithm_overlap_heatmap(comp_dem.kmeans_vs_kmedoids_crosstab, "Overlap").data) == 1
    assert len(educational_medoid_vs_centroid_chart().data) == 4


def test_overview_and_spatial_clustering_page_renders_cleanly() -> None:
    payload = collect_overview_payload()
    assert payload["module_availability"]["hotspot_detection"] is True
    assert payload["routes"]["spatial_clustering"].endswith("/Spatial_Clustering")

    at = AppTest.from_file(
        str(PROJECT_ROOT / "pages" / "05_Spatial_Clustering.py"),
        default_timeout=45,
    )
    at.run()
    assert not at.exception
    assert len(at.tabs) == 6
    assert len(at.metric) >= 15

    # Switch mode to geographical and click Run Clustering Analysis
    at.selectbox(key="clu_mode").select("geographical").run()
    assert not at.exception
    at.button(key="btn_run_clustering").click().run()
    assert not at.exception
