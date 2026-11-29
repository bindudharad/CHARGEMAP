"""Canonical master dataset preparation shared across all ChargeMap workflow stages."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from typing import Any
import uuid

import geopandas as gpd
import pandas as pd

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.coverage.coverage_data import (
    CoverageWorkspace,
    build_coverage_workspace,
    load_coverage_workspace,
)
from src.analysis.coverage.coverage_preprocessing import DemandWeightStatus
from src.analysis.feature_preprocessing import discover_demand_features
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED, DEFAULT_GRID_SIZE_M, PILOT_AREA_NAME
from src.workflow.workflow_models import MasterAnalysisDataset


def _compute_master_fingerprint(
    grid_demand_gdf: gpd.GeoDataFrame,
    stations_gdf: gpd.GeoDataFrame,
    candidates_gdf: gpd.GeoDataFrame,
    weight_field: str | None,
    equal_weights: bool,
) -> str:
    """Compute a deterministic SHA-256 fingerprint across canonical cells, features, stations, and candidates."""
    hasher = hashlib.sha256()
    d_cols = [
        c
        for c in (
            "cell_id",
            "latitude",
            "longitude",
            "proj_x_m",
            "proj_y_m",
            "demand_score",
            "ev_demand_proxy",
            weight_field,
        )
        if c and c in grid_demand_gdf.columns
    ]
    d_cols = list(dict.fromkeys(d_cols))
    hasher.update(grid_demand_gdf.sort_values("cell_id")[d_cols].to_csv(index=False).encode("utf-8"))

    s_cols = [c for c in ("station_id", "latitude", "longitude") if c in stations_gdf.columns]
    hasher.update(stations_gdf.sort_values("station_id")[s_cols].to_csv(index=False).encode("utf-8"))

    c_cols = [c for c in ("candidate_id", "latitude", "longitude") if c in candidates_gdf.columns]
    hasher.update(candidates_gdf.sort_values("candidate_id")[c_cols].to_csv(index=False).encode("utf-8"))
    hasher.update(f"|w={weight_field}|eq={equal_weights}".encode("utf-8"))
    return hasher.hexdigest()[:16]


def build_master_analysis_dataset(
    grid_gdf: gpd.GeoDataFrame | None = None,
    demand_df: pd.DataFrame | None = None,
    stations_df: pd.DataFrame | gpd.GeoDataFrame | None = None,
    candidates_df: pd.DataFrame | gpd.GeoDataFrame | None = None,
    boundary_gdf: gpd.GeoDataFrame | None = None,
    roads_gdf: gpd.GeoDataFrame | None = None,
    weight_field: str | None = "demand_score",
    equal_weights: bool = False,
    projected_crs: str = CRS_PROJECTED,
    grid_size_m: int = DEFAULT_GRID_SIZE_M,
    boundary_name: str = PILOT_AREA_NAME,
    boundary_status: str = "VERIFIED_OFFICIAL_GIS",
    boundary_area_sqkm: float | None = None,
    scenario_metadata: dict[str, Any] | None = None,
) -> MasterAnalysisDataset:
    """
    Build the canonical MasterAnalysisDataset used across Distance, Similarity, Clustering,
    Coverage, Optimization, and Final Reporting.

    When explicit DataFrames are omitted, loads the verified Tumakuru GIS layers and saved
    synthetic scenario from disk. Never mutates caller DataFrames.
    """
    if grid_gdf is None and demand_df is None and stations_df is None and candidates_df is None:
        cov_ws = load_coverage_workspace(weight_field=weight_field)
    else:
        if grid_gdf is None or demand_df is None or stations_df is None or candidates_df is None:
            raise AnalysisValidationError(
                "Provide either no explicit tables (to load project datasets) or all of "
                "grid_gdf, demand_df, stations_df, and candidates_df."
            )
        cov_ws = build_coverage_workspace(
            grid_gdf=grid_gdf,
            demand_df=demand_df,
            stations_df=stations_df,
            candidates_df=candidates_df,
            boundary_gdf=boundary_gdf,
            roads_gdf=roads_gdf,
            weight_field=weight_field,
            projected_crs=projected_crs,
            grid_size_m=grid_size_m,
            boundary_name=boundary_name,
            boundary_status=boundary_status,
            boundary_area_sqkm=boundary_area_sqkm,
            scenario_metadata=scenario_metadata,
        )

    if cov_ws.candidates_gdf is None or len(cov_ws.candidates_gdf) == 0:
        raise AnalysisValidationError(
            "Candidate charging locations dataset is missing or empty; required for integrated workflow."
        )

    grid_demand_gdf = cov_ws.demand_gdf.copy()
    grid_demand_gdf["cell_id"] = grid_demand_gdf["cell_id"].astype(str)
    grid_demand_gdf["data_quality_status"] = "VALIDATED"

    stations_clean = cov_ws.stations_gdf.copy()
    stations_clean["station_id"] = stations_clean["station_id"].astype(str)

    candidates_clean = cov_ws.candidates_gdf.copy()
    candidates_clean["candidate_id"] = candidates_clean["candidate_id"].astype(str)

    # Resolve canonical demand weight definition
    if equal_weights:
        grid_demand_gdf["demand_weight"] = 1.0
        eff_weight_field: str | None = None
        w_status = DemandWeightStatus(
            weight_field="equal_weights",
            available=True,
            total_weight=float(len(grid_demand_gdf)),
            min_weight=1.0,
            max_weight=1.0,
            missing_count=0,
            invalid_reason=None,
            is_synthetic_proxy=False,
            weight_unit_note="Equal cell weights (1.0 per cell — unweighted cell-count mode).",
        )
        weight_def = {
            "field": "equal_weights",
            "meaning": "Uniform cell weight (1.0 per demand grid cell)",
            "unit_or_scale": "Unit count",
            "origin": "Configured unweighted mode",
            "is_synthetic": False,
            "available": True,
            "missing_policy": "Strict (no missing weights)",
        }
    else:
        eff_weight_field = cov_ws.active_weight_field
        w_status = cov_ws.weight_status
        if w_status.available and eff_weight_field and eff_weight_field in grid_demand_gdf.columns:
            grid_demand_gdf["demand_weight"] = pd.to_numeric(
                grid_demand_gdf[eff_weight_field], errors="coerce"
            ).astype(float)
        else:
            grid_demand_gdf["demand_weight"] = float("nan")
        weight_def = {
            "field": eff_weight_field or "Unavailable",
            "meaning": (
                f"Relative spatial EV demand priority proxy ({eff_weight_field})"
                if eff_weight_field
                else "Unavailable"
            ),
            "unit_or_scale": "0–100 relative score (NOT kWh or measured sessions)",
            "origin": "SYNTHETIC prototype data",
            "is_synthetic": True,
            "available": bool(w_status.available),
            "missing_policy": "Explicitly marked unavailable; never fabricated",
        }

    # Rebuild CoverageWorkspace referencing the exact validated canonical tables
    canonical_cov_ws = CoverageWorkspace(
        demand_gdf=grid_demand_gdf,
        stations_gdf=stations_clean,
        candidates_gdf=candidates_clean,
        boundary_gdf=cov_ws.boundary_gdf,
        roads_gdf=cov_ws.roads_gdf,
        boundary_name=cov_ws.boundary_name,
        boundary_status=cov_ws.boundary_status,
        boundary_area_sqkm=cov_ws.boundary_area_sqkm,
        grid_size_m=cov_ws.grid_size_m,
        available_weight_fields=list(cov_ws.available_weight_fields),
        active_weight_field=eff_weight_field,
        weight_status=w_status,
        projected_crs=cov_ws.projected_crs,
        geographic_crs=cov_ws.geographic_crs,
        dataset_fingerprint=cov_ws.dataset_fingerprint,
        scenario_metadata=dict(cov_ws.scenario_metadata),
        validation_notes=list(cov_ws.validation_notes),
        provenance_summary=dict(cov_ws.provenance_summary),
    )

    feature_report = discover_demand_features(grid_demand_gdf.drop(columns=["geometry"]))
    master_fp = _compute_master_fingerprint(
        grid_demand_gdf, stations_clean, candidates_clean, eff_weight_field, equal_weights
    )
    canonical_cov_ws.dataset_fingerprint = master_fp

    study_sqkm = cov_ws.boundary_area_sqkm
    if study_sqkm is None and cov_ws.boundary_gdf is not None and len(cov_ws.boundary_gdf) > 0:
        b_proj = cov_ws.boundary_gdf.to_crs(cov_ws.projected_crs)
        study_sqkm = round(float(b_proj.geometry.area.sum()) / 1_000_000.0, 4)

    provenance_table = [
        {
            "dataset": "Study Boundary",
            "provenance": "Verified GIS source",
            "detail": f"{cov_ws.boundary_name} ({cov_ws.boundary_status})",
        },
        {
            "dataset": "OpenStreetMap Roads",
            "provenance": "OpenStreetMap (ODbL 1.0)",
            "detail": f"{len(cov_ws.roads_gdf):,} road geometries" if cov_ws.roads_gdf is not None else "Not loaded",
        },
        {
            "dataset": "Spatial Grid",
            "provenance": "Derived from study boundary",
            "detail": f"{len(grid_demand_gdf):,} cells ({cov_ws.grid_size_m} m, {cov_ws.projected_crs})",
        },
        {
            "dataset": "EV Demand Records",
            "provenance": "Synthetic prototype data",
            "detail": f"{len(grid_demand_gdf):,} records (1-to-1 cell join; weight='{weight_def['field']}')",
        },
        {
            "dataset": "Existing Charging Stations",
            "provenance": "Synthetic prototype data",
            "detail": f"{len(stations_clean):,} demonstration stations",
        },
        {
            "dataset": "Candidate Locations",
            "provenance": "Synthetic prototype data",
            "detail": f"{len(candidates_clean):,} hypothetical candidate sites (feasibility UNKNOWN)",
        },
    ]

    rep_counts = grid_demand_gdf["rep_point_method"].value_counts().to_dict()
    quality_report = {
        "grid_cells": int(len(grid_demand_gdf)),
        "stations": int(len(stations_clean)),
        "candidates": int(len(candidates_clean)),
        "unique_cell_ids": bool(not grid_demand_gdf["cell_id"].duplicated().any()),
        "unique_station_ids": bool(not stations_clean["station_id"].duplicated().any()),
        "unique_candidate_ids": bool(not candidates_clean["candidate_id"].duplicated().any()),
        "all_geometries_valid": bool(grid_demand_gdf.geometry.is_valid.all()),
        "geographic_crs": CRS_GEOGRAPHIC,
        "projected_crs": cov_ws.projected_crs,
        "rep_point_methods": {str(k): int(v) for k, v in rep_counts.items()},
        "demand_weight_available": bool(w_status.available),
        "validation_notes": list(cov_ws.validation_notes),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }

    return MasterAnalysisDataset(
        run_id=f"DATA_{uuid.uuid4().hex[:10].upper()}",
        dataset_fingerprint=master_fp,
        study_area_name=cov_ws.boundary_name,
        boundary_status=cov_ws.boundary_status,
        study_area_sqkm=study_sqkm,
        grid_size_m=cov_ws.grid_size_m,
        geographic_crs=CRS_GEOGRAPHIC,
        projected_crs=cov_ws.projected_crs,
        grid_demand_gdf=grid_demand_gdf,
        stations_gdf=stations_clean,
        candidates_gdf=candidates_clean,
        boundary_gdf=cov_ws.boundary_gdf,
        roads_gdf=cov_ws.roads_gdf,
        feature_report=feature_report,
        available_features=list(feature_report.available_features),
        available_weight_fields=list(cov_ws.available_weight_fields),
        weight_field=eff_weight_field,
        equal_weights=equal_weights,
        weight_status=w_status,
        weight_definition=weight_def,
        provenance_table=provenance_table,
        quality_report=quality_report,
        coverage_workspace=canonical_cov_ws,
        scenario_metadata=dict(cov_ws.scenario_metadata),
    )
