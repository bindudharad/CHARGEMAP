"""Unit tests for clustering_comparison and clustering_export (ARI, crosstab, CSV, EPSG:4326 GeoJSON)."""

from __future__ import annotations

import io
import json

import geopandas as gpd
import pandas as pd
from shapely.geometry import box

from src.analysis.clustering.clustering_comparison import run_algorithm_comparison
from src.analysis.clustering.clustering_data import build_clustering_dataset
from src.analysis.clustering.clustering_export import (
    build_assignment_dataframe,
    create_run_metadata,
    export_assignments_csv_bytes,
    export_cluster_geojson_bytes,
    export_cluster_summary_csv_bytes,
    export_metadata_json_bytes,
)
from src.analysis.clustering.clustering_preprocessing import prepare_clustering_inputs
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


def _comparison_prep():
    cells = []
    rows = []
    for i in range(10):
        lon_off = (i % 5) * 0.002 + (0.0 if i < 5 else 0.03)
        lat_off = 0.0 if i < 5 else 0.03
        cells.append({"cell_id": f"C{i+1:02d}", "geometry": box(77.1 + lon_off, 13.34 + lat_off, 77.1015 + lon_off, 13.3415 + lat_off)})
        rows.append(
            {
                "cell_id": f"C{i+1:02d}",
                "zone_type": "Commercial" if i < 5 else "Residential",
                "ev_demand_proxy": 85.0 + (i % 5) if i < 5 else 20.0 + (i % 5),
                "population_proxy": 70.0 + (i % 5) if i < 5 else 30.0 + (i % 5),
                "demand_score": 80.0 if i < 5 else 25.0,
                "demand_category": "High" if i < 5 else "Low",
            }
        )
    ds = build_clustering_dataset(gpd.GeoDataFrame(cells, crs=CRS_GEOGRAPHIC), pd.DataFrame(rows), projected_crs=CRS_PROJECTED)
    prep = prepare_clustering_inputs(
        ds.merged_gdf,
        mode="demand_profile",
        selected_features=["ev_demand_proxy", "population_proxy"],
        scaling_method="standard",
    )
    return ds, prep


def test_algorithm_comparison_and_exports_integrity() -> None:
    ds, prep = _comparison_prep()
    comp = run_algorithm_comparison(
        prep,
        kmeans_k=2,
        dbscan_eps=1.0,
        dbscan_min_samples=3,
        dbscan_metric="euclidean",
        kmedoids_k=2,
        kmedoids_metric="euclidean",
        random_seed=42,
    )

    assert len(comp.comparison_table_df) == 3
    assert comp.ari_matrix_df.shape == (3, 3)
    assert comp.ari_matrix_df.loc["K-Means", "K-Medoids (PAM)"] > 0.8
    assert len(comp.interpretations) >= 4

    meta = create_run_metadata(
        algorithm="K-Medoids (PAM)",
        prepared=prep,
        parameters=comp.kmedoids_result.parameters,
        eval_report=comp.kmedoids_eval,
        dataset_fingerprint=ds.dataset_fingerprint,
        projected_crs=ds.projected_crs,
        runtime_sec=comp.kmedoids_result.runtime_sec,
        random_seed=42,
    )
    assign_df = build_assignment_dataframe(
        prep,
        comp.kmedoids_result.labels,
        meta,
        distances_to_rep=comp.kmedoids_result.distances_to_medoid,
        rep_distance_col="distance_to_medoid",
        medoid_cell_ids=comp.kmedoids_result.medoid_cell_ids,
    )

    csv_df = pd.read_csv(io.BytesIO(export_assignments_csv_bytes(assign_df)))
    for col in ("cell_id", "cluster_id", "assigned_medoid_cell_id", "is_medoid", "algorithm", "run_id", "data_provenance"):
        assert col in csv_df.columns
    assert len(csv_df) == 10

    sum_csv = pd.read_csv(io.BytesIO(export_cluster_summary_csv_bytes(comp.kmedoids_summary["summary_df"], meta)))
    assert "run_id" in sum_csv.columns

    meta_json = json.loads(export_metadata_json_bytes(meta).decode("utf-8"))
    assert meta_json["run_id"] == meta["run_id"]

    geojson_bytes = export_cluster_geojson_bytes(prep, assign_df)
    gdf_out = gpd.read_file(io.BytesIO(geojson_bytes))
    assert str(gdf_out.crs) == CRS_GEOGRAPHIC
    assert len(gdf_out) == 10
    assert "cluster_id" in gdf_out.columns
