"""Workspace loader, demand-weight discovery, and optional clustering integration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

import geopandas as gpd
import pandas as pd

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.coverage.coverage_preprocessing import (
    DemandWeightStatus,
    compute_coverage_fingerprint,
    prepare_coverage_demand_cells,
    prepare_station_records,
)
from src.analysis.distance_similarity_service import load_analysis_workspace
from src.analysis.feature_preprocessing import FEATURE_LABELS
from src.geospatial.spatial_helpers import ensure_crs
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED

WEIGHT_CANDIDATE_ORDER: tuple[str, ...] = (
    "demand_score",
    "ev_demand_proxy",
    "population_proxy",
    "commercial_activity",
    "employment_activity",
    "institutional_activity",
    "transport_activity",
    "road_accessibility",
)


@dataclass
class CoverageWorkspace:
    """Complete validated workspace for Charging Coverage Analysis Studio."""

    demand_gdf: gpd.GeoDataFrame
    stations_gdf: gpd.GeoDataFrame
    candidates_gdf: gpd.GeoDataFrame | None
    boundary_gdf: gpd.GeoDataFrame | None
    roads_gdf: gpd.GeoDataFrame | None
    boundary_name: str
    boundary_status: str
    boundary_area_sqkm: float | None
    grid_size_m: int
    available_weight_fields: list[str]
    active_weight_field: str | None
    weight_status: DemandWeightStatus
    projected_crs: str
    geographic_crs: str
    dataset_fingerprint: str
    scenario_metadata: dict[str, Any]
    validation_notes: list[str]
    provenance_summary: dict[str, str]


def discover_demand_weight_fields(df: pd.DataFrame | None) -> list[str]:
    """Discover valid numeric non-negative demand weight columns from an actual demand DataFrame."""
    if df is None or len(df) == 0:
        return []
    found: list[str] = []
    for col in WEIGHT_CANDIDATE_ORDER:
        if col in df.columns:
            vals = pd.to_numeric(df[col], errors="coerce")
            if vals.notna().all() and (vals >= 0.0).all() and float(vals.sum()) > 0.0:
                found.append(col)
    return found


def build_coverage_workspace(
    grid_gdf: gpd.GeoDataFrame,
    demand_df: pd.DataFrame,
    stations_df: pd.DataFrame | gpd.GeoDataFrame,
    candidates_df: pd.DataFrame | gpd.GeoDataFrame | None = None,
    boundary_gdf: gpd.GeoDataFrame | None = None,
    roads_gdf: gpd.GeoDataFrame | None = None,
    weight_field: str | None = None,
    projected_crs: str = CRS_PROJECTED,
    grid_size_m: int = 500,
    boundary_name: str = "Study Area",
    boundary_status: str = "UNKNOWN",
    boundary_area_sqkm: float | None = None,
    scenario_metadata: dict[str, Any] | None = None,
) -> CoverageWorkspace:
    """Construct and validate a CoverageWorkspace from explicit project or test DataFrames."""
    discovered_weights = discover_demand_weight_fields(demand_df)
    resolved_weight = (
        weight_field
        if weight_field is not None
        else (discovered_weights[0] if discovered_weights else None)
    )

    demand_gdf, weight_status, notes = prepare_coverage_demand_cells(
        grid_gdf=grid_gdf,
        demand_df=demand_df,
        weight_field=resolved_weight,
        projected_crs=projected_crs,
    )
    stations_gdf = prepare_station_records(
        stations_df,
        id_col="station_id",
        dataset_label="Existing Charging Stations (SYNTHETIC)",
        projected_crs=projected_crs,
        default_provenance="SYNTHETIC",
    )
    candidates_gdf: gpd.GeoDataFrame | None = None
    if candidates_df is not None and len(candidates_df) > 0:
        candidates_gdf = prepare_station_records(
            candidates_df,
            id_col="candidate_id",
            dataset_label="Candidate Charging Locations (SYNTHETIC)",
            projected_crs=projected_crs,
            default_provenance="SYNTHETIC",
        )

    b_wgs = ensure_crs(boundary_gdf, CRS_GEOGRAPHIC) if boundary_gdf is not None and len(boundary_gdf) > 0 else None
    r_wgs = ensure_crs(roads_gdf, CRS_GEOGRAPHIC) if roads_gdf is not None and len(roads_gdf) > 0 else None

    fingerprint = compute_coverage_fingerprint(
        demand_gdf=demand_gdf,
        stations_gdf=stations_gdf,
        candidates_gdf=candidates_gdf,
        weight_field=resolved_weight,
    )

    return CoverageWorkspace(
        demand_gdf=demand_gdf,
        stations_gdf=stations_gdf,
        candidates_gdf=candidates_gdf,
        boundary_gdf=b_wgs,
        roads_gdf=r_wgs,
        boundary_name=boundary_name,
        boundary_status=boundary_status,
        boundary_area_sqkm=boundary_area_sqkm,
        grid_size_m=int(grid_size_m),
        available_weight_fields=discovered_weights,
        active_weight_field=resolved_weight,
        weight_status=weight_status,
        projected_crs=projected_crs,
        geographic_crs=CRS_GEOGRAPHIC,
        dataset_fingerprint=fingerprint,
        scenario_metadata=dict(scenario_metadata or {}),
        validation_notes=notes,
        provenance_summary={
            "study_boundary": f"{boundary_name} ({boundary_status})",
            "road_data": "OpenStreetMap (ODbL 1.0, local extract)" if r_wgs is not None else "Not loaded",
            "spatial_grid": f"Derived {int(grid_size_m)}m metric grid ({projected_crs})",
            "ev_demand": "SYNTHETIC prototype data",
            "existing_stations": "SYNTHETIC prototype data",
            "candidate_locations": "SYNTHETIC prototype data",
        },
    )


def load_coverage_workspace(weight_field: str | None = None) -> CoverageWorkspace:
    """Load real Tumakuru GIS layers and saved synthetic datasets into a CoverageWorkspace."""
    ws = load_analysis_workspace()
    if ws.grid_gdf is None:
        raise AnalysisValidationError("Tumakuru spatial grid could not be loaded.")
    if ws.demand_df is None:
        raise AnalysisValidationError(
            "Synthetic EV demand dataset is not generated yet. Open EV Demand Analysis first."
        )
    if ws.stations_df is None or len(ws.stations_df) == 0:
        raise AnalysisValidationError(
            "Synthetic charging station dataset is missing. Open EV Demand Analysis first."
        )

    boundary_gdf = ws.boundary.gdf_wgs84 if ws.boundary is not None else None
    boundary_name = ws.boundary.metadata.boundary_name if ws.boundary is not None else "Unknown Boundary"
    boundary_status = ws.boundary.metadata.verification_status if ws.boundary is not None else "NOT_LOADED"
    boundary_area = round(float(ws.boundary.area_sqkm), 4) if ws.boundary is not None else None
    meta = ws.syn_bundle.metadata if ws.syn_bundle is not None else {}

    return build_coverage_workspace(
        grid_gdf=ws.grid_gdf,
        demand_df=ws.demand_df,
        stations_df=ws.stations_gdf if ws.stations_gdf is not None else ws.stations_df,
        candidates_df=ws.candidates_gdf if ws.candidates_gdf is not None else ws.candidates_df,
        boundary_gdf=boundary_gdf,
        roads_gdf=ws.roads_gdf,
        weight_field=weight_field,
        projected_crs=CRS_PROJECTED,
        grid_size_m=ws.grid_size_m,
        boundary_name=boundary_name,
        boundary_status=boundary_status,
        boundary_area_sqkm=boundary_area,
        scenario_metadata=meta,
    )


def get_weight_field_label(field_name: str | None) -> str:
    """Human-readable label for a discovered demand weight field."""
    if not field_name:
        return "Unavailable"
    if field_name == "demand_score":
        return "Composite Demand Score (SYNTHETIC)"
    return f"{FEATURE_LABELS.get(field_name, field_name)} (SYNTHETIC)"


def extract_valid_cluster_labels(
    session_state: Mapping[str, Any] | None,
    demand_gdf: gpd.GeoDataFrame,
    algorithm: str = "K-Means",
) -> dict[str, Any]:
    """
    Safely extract cluster labels from Spatial Clustering Studio session state.

    Validates that the clustering run covers the exact same cell_id set (no stale labels
    after grid/demand changes) and preserves clustering run_id & clustering mode.
    """
    unavailable_msg = (
        "Cluster-based coverage analysis is unavailable until a valid clustering run is generated."
    )
    if not session_state or "clustering_run_state" not in session_state:
        return {"available": False, "message": unavailable_msg}

    run_state = session_state.get("clustering_run_state")
    if not isinstance(run_state, dict):
        return {"available": False, "message": unavailable_msg}

    assignments_map = run_state.get("assignments") or {}
    meta_map = run_state.get("meta") or {}
    if algorithm not in assignments_map or algorithm not in meta_map:
        return {"available": False, "message": unavailable_msg}

    assign_df = assignments_map[algorithm]
    meta = meta_map[algorithm]
    if assign_df is None or len(assign_df) == 0:
        return {"available": False, "message": unavailable_msg}

    demand_cells = set(demand_gdf["cell_id"].astype(str).tolist())
    cluster_cells = set(assign_df["cell_id"].astype(str).tolist())
    if not demand_cells.issubset(cluster_cells) or len(cluster_cells - demand_cells) > 0:
        return {
            "available": False,
            "message": (
                "Stored clustering labels do not match the active grid cells (stale run). "
                "Re-run Spatial Clustering Studio to synchronize."
            ),
        }

    return {
        "available": True,
        "run_id": str(meta.get("run_id", "UNKNOWN")),
        "algorithm": str(meta.get("algorithm", algorithm)),
        "clustering_mode": str(meta.get("clustering_mode", "unknown")),
        "dataset_fingerprint": str(meta.get("dataset_fingerprint", "")),
        "labels_df": assign_df[["cell_id", "cluster_id", "cluster_label"]].copy(),
        "message": (
            f"Linked to clustering run {meta.get('run_id', 'UNKNOWN')} "
            f"({meta.get('algorithm', algorithm)} · mode: {meta.get('clustering_mode', 'unknown')})."
        ),
    }
