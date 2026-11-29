"""Reproducible run metadata and CSV / EPSG:4326 GeoJSON export builders for clustering."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any
import uuid

import geopandas as gpd
import numpy as np
import pandas as pd

from src.analysis.clustering.clustering_metrics import ClusterEvaluationReport
from src.analysis.clustering.clustering_preprocessing import PreparedClusteringData
from src.geospatial.spatial_helpers import ensure_crs
from src.utils.constants import CRS_GEOGRAPHIC


def create_run_metadata(
    algorithm: str,
    prepared: PreparedClusteringData,
    parameters: dict[str, Any],
    eval_report: ClusterEvaluationReport,
    dataset_fingerprint: str,
    projected_crs: str,
    runtime_sec: float,
    random_seed: int | None = None,
    data_provenance: str = "REAL_GIS_BOUNDARY_GRID + SYNTHETIC_DEMAND_PROTOTYPE",
) -> dict[str, Any]:
    """Create immutable reproducibility metadata for a completed clustering run."""
    return {
        "run_id": f"CLU_{algorithm.upper().replace(' ', '_').replace('(', '').replace(')', '')}_{uuid.uuid4().hex[:8]}",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "algorithm": algorithm,
        "clustering_mode": prepared.mode,
        "dataset_fingerprint": dataset_fingerprint,
        "eligible_grid_cells": len(prepared.cell_ids),
        "removed_incomplete_cells": prepared.removed_count,
        "imputed_value_count": len(prepared.imputed_records),
        "features": list(prepared.feature_columns),
        "projected_crs": projected_crs,
        "scaling_method": prepared.scaling_method,
        "missing_policy": prepared.missing_policy,
        "weights_applied": prepared.weights_applied,
        "feature_weights": {k: round(v, 4) for k, v in prepared.weights_normalized.items()},
        "parameters": parameters,
        "random_seed": random_seed if random_seed is not None else "N/A",
        "output_clusters": eval_report.n_clusters,
        "noise_count": eval_report.excluded_noise_count if "DBSCAN" in algorithm.upper() else 0,
        "validation_metrics": {
            "silhouette_score": eval_report.silhouette_score,
            "davies_bouldin_index": eval_report.davies_bouldin_index,
            "calinski_harabasz_index": eval_report.calinski_harabasz_index,
            "objective_label": eval_report.objective_label,
            "objective_value": eval_report.objective_value,
        },
        "runtime_sec": round(float(runtime_sec), 4),
        "data_provenance": data_provenance,
    }


def build_assignment_dataframe(
    prepared: PreparedClusteringData,
    labels: np.ndarray,
    run_meta: dict[str, Any],
    distances_to_rep: np.ndarray | None = None,
    rep_distance_col: str | None = None,
    point_roles: list[str] | None = None,
    medoid_cell_ids: list[str] | None = None,
) -> pd.DataFrame:
    """
    Build the full interactive & exportable cluster-assignment DataFrame with provenance.

    Never adds representative-distance columns when mathematically inapplicable (e.g. DBSCAN).
    """
    gdf = prepared.eligible_gdf
    base = pd.DataFrame(
        {
            "cell_id": gdf["cell_id"].astype(str),
            "cluster_id": np.asarray(labels, dtype=int),
            "cluster_label": ["Noise (-1)" if int(c) == -1 else f"Cluster {int(c)}" for c in labels],
            "latitude": gdf["latitude"].astype(float),
            "longitude": gdf["longitude"].astype(float),
            "proj_x_m": gdf["proj_x_m"].astype(float),
            "proj_y_m": gdf["proj_y_m"].astype(float),
            "zone_type": gdf["zone_type"].astype(str) if "zone_type" in gdf.columns else "N/A",
            "demand_score": gdf["demand_score"].astype(float) if "demand_score" in gdf.columns else np.nan,
            "demand_category": gdf["demand_category"].astype(str) if "demand_category" in gdf.columns else "N/A",
        }
    )

    if point_roles is not None:
        base["dbscan_point_role"] = point_roles

    if medoid_cell_ids is not None:
        base["assigned_medoid_cell_id"] = [
            medoid_cell_ids[int(c)] if 0 <= int(c) < len(medoid_cell_ids) else "N/A"
            for c in labels
        ]
        medoid_set = set(medoid_cell_ids)
        base["is_medoid"] = base["cell_id"].isin(medoid_set)

    if distances_to_rep is not None and rep_distance_col:
        base[rep_distance_col] = np.round(distances_to_rep, 4)

    # Attach original-scale numerical demand indicators
    for col in prepared.feature_columns:
        if col not in base.columns and col in gdf.columns:
            base[col] = np.round(pd.to_numeric(gdf[col], errors="coerce").to_numpy(dtype=float), 2)

    base["algorithm"] = run_meta["algorithm"]
    base["clustering_mode"] = run_meta["clustering_mode"]
    base["preprocessing"] = run_meta["scaling_method"]
    base["features_used"] = "|".join(run_meta["features"])
    base["parameters_json"] = json.dumps(run_meta["parameters"])
    base["random_seed"] = run_meta["random_seed"]
    base["data_provenance"] = run_meta["data_provenance"]
    base["run_id"] = run_meta["run_id"]
    return base


def export_assignments_csv_bytes(assignments_df: pd.DataFrame) -> bytes:
    """Serialize cluster assignment DataFrame to UTF-8 CSV bytes."""
    return assignments_df.to_csv(index=False).encode("utf-8")


def export_cluster_summary_csv_bytes(summary_df: pd.DataFrame, run_meta: dict[str, Any]) -> bytes:
    """Attach run metadata and export cluster summary table as UTF-8 CSV bytes."""
    out = summary_df.copy()
    out["algorithm"] = run_meta["algorithm"]
    out["clustering_mode"] = run_meta["clustering_mode"]
    out["preprocessing"] = run_meta["scaling_method"]
    out["features_used"] = "|".join(run_meta["features"])
    out["random_seed"] = run_meta["random_seed"]
    out["data_provenance"] = run_meta["data_provenance"]
    out["run_id"] = run_meta["run_id"]
    return out.to_csv(index=False).encode("utf-8")


def export_metadata_json_bytes(run_meta: dict[str, Any]) -> bytes:
    """Serialize run parameters and validation metadata to UTF-8 JSON bytes."""
    return json.dumps(run_meta, indent=2).encode("utf-8")


def export_cluster_geojson_bytes(
    prepared: PreparedClusteringData,
    assignments_df: pd.DataFrame,
) -> bytes:
    """
    Export clustered grid cell polygons in EPSG:4326 GeoJSON with cluster properties.

    Never exports projected UTM coordinates as WGS84 lon/lat.
    """
    gdf_wgs = ensure_crs(prepared.eligible_gdf[["cell_id", "geometry"]].copy(), CRS_GEOGRAPHIC)
    merged = gdf_wgs.merge(assignments_df, on="cell_id", how="inner")
    return merged.to_json().encode("utf-8")
