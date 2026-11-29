"""Clustering data loader and validation for ChargeMap Spatial Clustering Studio."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd

from src.analysis.analysis_validation import (
    AnalysisValidationError,
    validate_required_columns,
    verify_projected_metric_crs,
)
from src.analysis.distance_engine import project_coords_to_utm
from src.analysis.distance_similarity_service import load_analysis_workspace
from src.analysis.feature_preprocessing import FeatureDiscoveryReport, discover_demand_features
from src.geospatial.spatial_helpers import ensure_crs
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


@dataclass
class ClusteringDataset:
    """Validated one-row-per-grid-cell dataset prepared for spatial & demand clustering."""

    merged_gdf: gpd.GeoDataFrame
    boundary_gdf: gpd.GeoDataFrame | None
    stations_gdf: gpd.GeoDataFrame | None
    candidates_gdf: gpd.GeoDataFrame | None
    feature_report: FeatureDiscoveryReport
    projected_crs: str
    geographic_crs: str
    grid_size_m: int
    dataset_fingerprint: str
    validation_notes: list[str]
    data_provenance: str


def compute_dataset_fingerprint(df: pd.DataFrame, cols: list[str]) -> str:
    """Compute a deterministic short SHA-256 fingerprint for reproducibility metadata."""
    sub = df.sort_values("cell_id")[cols].copy()
    payload = sub.to_csv(index=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:12]


def build_clustering_dataset(
    grid_gdf: gpd.GeoDataFrame,
    demand_df: pd.DataFrame,
    boundary_gdf: gpd.GeoDataFrame | None = None,
    stations_gdf: gpd.GeoDataFrame | None = None,
    candidates_gdf: gpd.GeoDataFrame | None = None,
    projected_crs: str = CRS_PROJECTED,
    grid_size_m: int = 500,
) -> ClusteringDataset:
    """
    Join spatial grid cells and demand records into a validated 1-to-1 GeoDataFrame.

    - Preserves EPSG:4326 geometries for web mapping.
    - Computes projected (proj_x_m, proj_y_m) coordinates in verified metric CRS (EPSG:32643).
    - Prevents many-to-many join duplication and validates geometry/coordinate integrity.
    - Never mutates input DataFrames.
    """
    if grid_gdf is None or len(grid_gdf) == 0:
        raise AnalysisValidationError("Grid GeoDataFrame is empty or missing.")
    validate_required_columns(grid_gdf, "Grid", ["cell_id", "geometry"])
    validate_required_columns(demand_df, "Demand", ["cell_id"])
    verify_projected_metric_crs(projected_crs)

    notes: list[str] = []

    grid_clean = ensure_crs(grid_gdf.copy(), CRS_GEOGRAPHIC)
    grid_clean["cell_id"] = grid_clean["cell_id"].astype(str)
    if grid_clean["cell_id"].duplicated().any():
        dup_count = int(grid_clean["cell_id"].duplicated().sum())
        grid_clean = grid_clean.drop_duplicates(subset=["cell_id"], keep="first").reset_index(drop=True)
        notes.append(f"Removed {dup_count} duplicate cell_id entries from grid geometry layer.")

    # Filter out missing/empty/invalid geometries safely
    valid_geom_mask = grid_clean.geometry.notna() & (~grid_clean.geometry.is_empty) & grid_clean.geometry.is_valid
    if not bool(valid_geom_mask.all()):
        invalid_n = int((~valid_geom_mask).sum())
        grid_clean = grid_clean[valid_geom_mask].reset_index(drop=True)
        notes.append(f"Excluded {invalid_n} invalid or empty grid cell geometries.")
    if len(grid_clean) == 0:
        raise AnalysisValidationError("No valid grid cell geometries remain after geometry validation.")

    demand_clean = demand_df.copy()
    demand_clean["cell_id"] = demand_clean["cell_id"].astype(str)
    if demand_clean["cell_id"].duplicated().any():
        dup_d = int(demand_clean["cell_id"].duplicated().sum())
        num_cols = [c for c in demand_clean.columns if pd.api.types.is_numeric_dtype(demand_clean[c])]
        agg_spec: dict[str, Any] = {c: "mean" for c in num_cols}
        for c in demand_clean.columns:
            if c != "cell_id" and c not in agg_spec:
                agg_spec[c] = "first"
        demand_clean = demand_clean.groupby("cell_id", as_index=False).agg(agg_spec)
        notes.append(f"Aggregated {dup_d} duplicate demand rows by cell_id mean to keep 1 record per cell.")

    # Avoid column collisions during merge (keep grid's authoritative geometry & centroids if demand lacks them)
    grid_proj = ensure_crs(grid_clean, projected_crs)
    rep_pts_proj = [
        g.centroid if g.covers(g.centroid) else g.representative_point()
        for g in grid_proj.geometry
    ]
    rep_pts_wgs = gpd.GeoSeries(rep_pts_proj, crs=projected_crs).to_crs(CRS_GEOGRAPHIC)

    grid_clean["latitude"] = np.round([float(pt.y) for pt in rep_pts_wgs], 6)
    grid_clean["longitude"] = np.round([float(pt.x) for pt in rep_pts_wgs], 6)
    xs, ys = project_coords_to_utm(
        grid_clean["latitude"].to_numpy(dtype=float),
        grid_clean["longitude"].to_numpy(dtype=float),
        projected_crs=projected_crs,
    )
    grid_clean["proj_x_m"] = np.round(xs, 3)
    grid_clean["proj_y_m"] = np.round(ys, 3)

    # Drop duplicate lat/lon columns from demand_clean before joining on cell_id
    demand_cols_to_merge = [
        c for c in demand_clean.columns if c not in ("latitude", "longitude", "geometry")
    ]
    merged = grid_clean.merge(demand_clean[demand_cols_to_merge], on="cell_id", how="inner")

    if len(merged) == 0:
        raise AnalysisValidationError(
            "No matching cell_id records found between spatial grid and demand dataset."
        )

    unmatched_grid = len(grid_clean) - len(merged)
    unmatched_demand = len(demand_clean) - len(merged)
    if unmatched_grid > 0:
        notes.append(f"{unmatched_grid} grid cell(s) had no matching demand record and were excluded.")
    if unmatched_demand > 0:
        notes.append(f"{unmatched_demand} demand record(s) had no matching grid cell geometry.")

    if "data_origin" not in merged.columns:
        merged["data_origin"] = "SYNTHETIC"

    merged_gdf = gpd.GeoDataFrame(merged, geometry="geometry", crs=CRS_GEOGRAPHIC)
    feature_report = discover_demand_features(merged_gdf.drop(columns=["geometry"]))

    fp_cols = ["cell_id", "proj_x_m", "proj_y_m"] + feature_report.available_features[:4]
    fingerprint = compute_dataset_fingerprint(merged_gdf.drop(columns=["geometry"]), fp_cols)

    return ClusteringDataset(
        merged_gdf=merged_gdf,
        boundary_gdf=ensure_crs(boundary_gdf, CRS_GEOGRAPHIC) if boundary_gdf is not None else None,
        stations_gdf=ensure_crs(stations_gdf, CRS_GEOGRAPHIC) if stations_gdf is not None else None,
        candidates_gdf=ensure_crs(candidates_gdf, CRS_GEOGRAPHIC) if candidates_gdf is not None else None,
        feature_report=feature_report,
        projected_crs=projected_crs,
        geographic_crs=CRS_GEOGRAPHIC,
        grid_size_m=int(grid_size_m),
        dataset_fingerprint=fingerprint,
        validation_notes=notes,
        data_provenance="REAL_GIS_BOUNDARY_GRID + SYNTHETIC_DEMAND_PROTOTYPE",
    )


def load_clustering_dataset() -> ClusteringDataset:
    """Load real Tumakuru GIS grid/boundary and saved synthetic demand into a ClusteringDataset."""
    ws = load_analysis_workspace()
    if ws.grid_gdf is None:
        raise AnalysisValidationError("Tumakuru spatial grid could not be loaded.")
    if ws.demand_df is None:
        raise AnalysisValidationError(
            "Synthetic EV demand dataset is not generated yet. Open EV Demand Analysis first."
        )

    return build_clustering_dataset(
        grid_gdf=ws.grid_gdf,
        demand_df=ws.demand_df,
        boundary_gdf=ws.boundary.gdf_wgs84 if ws.boundary else None,
        stations_gdf=ws.stations_gdf,
        candidates_gdf=ws.candidates_gdf,
        projected_crs=CRS_PROJECTED,
        grid_size_m=ws.grid_size_m,
    )
