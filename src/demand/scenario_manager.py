"""End-to-end synthetic scenario orchestrator with validation and atomic storage."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd

from src.demand.candidate_generator import generate_synthetic_candidates
from src.demand.demand_generator import generate_synthetic_demand
from src.demand.station_generator import generate_synthetic_stations
from src.ingestion.boundary_loader import LoadedBoundary
from src.ingestion.data_validator import (
    DataValidationError,
    ValidationReport,
    validate_synthetic_scenario,
)
from src.utils.config import (
    SYNTHETIC_ANCHORS_PATH,
    SYNTHETIC_CANDIDATES_CSV_PATH,
    SYNTHETIC_CANDIDATES_GEOJSON_PATH,
    SYNTHETIC_DATA_DIR,
    SYNTHETIC_EV_DEMAND_PATH,
    SYNTHETIC_METADATA_PATH,
    SYNTHETIC_STATIONS_CSV_PATH,
    SYNTHETIC_STATIONS_GEOJSON_PATH,
)
from src.utils.constants import (
    APP_NAME,
    DEFAULT_CANDIDATE_COUNT,
    DEFAULT_DEMAND_THRESHOLDS,
    DEFAULT_DEMAND_WEIGHTS,
    DEFAULT_GRID_SIZE_M,
    DEFAULT_RANDOM_SEED,
    DEFAULT_SYNTHETIC_STATION_COUNT,
    GENERATOR_VERSION,
    SYNTHETIC_DATA_ORIGIN,
)
from src.utils.helpers import atomic_write_csv, atomic_write_geojson, atomic_write_text


@dataclass
class SyntheticScenarioBundle:
    """Complete in-memory synthetic scenario with metadata and validation report."""

    demand_df: pd.DataFrame
    stations_df: pd.DataFrame
    stations_gdf: gpd.GeoDataFrame
    candidates_df: pd.DataFrame
    candidates_gdf: gpd.GeoDataFrame
    anchors: list[dict[str, Any]]
    metadata: dict[str, Any]
    validation: ValidationReport


def generate_and_save_synthetic_scenario(
    boundary: LoadedBoundary,
    grid_gdf: gpd.GeoDataFrame,
    roads_gdf: gpd.GeoDataFrame | None = None,
    seed: int = DEFAULT_RANDOM_SEED,
    station_count: int = DEFAULT_SYNTHETIC_STATION_COUNT,
    candidate_count: int = DEFAULT_CANDIDATE_COUNT,
    station_scenario: str = "uneven_coverage",
    weights: dict[str, float] | None = None,
    low_max: float = DEFAULT_DEMAND_THRESHOLDS["low_max"],
    medium_max: float = DEFAULT_DEMAND_THRESHOLDS["medium_max"],
    grid_size_m: int = DEFAULT_GRID_SIZE_M,
    output_dir: Path = SYNTHETIC_DATA_DIR,
    save_files: bool = True,
) -> SyntheticScenarioBundle:
    """
    Generate demand, stations, and candidate datasets, validate all checks, and save atomically.
    """
    scenario_id = f"TMK_SYN_{grid_size_m}M_SEED{int(seed)}_{station_scenario.upper()}"

    demand_res = generate_synthetic_demand(
        grid_gdf=grid_gdf,
        roads_gdf=roads_gdf,
        seed=seed,
        scenario_id=scenario_id,
        weights=weights or DEFAULT_DEMAND_WEIGHTS,
        low_max=low_max,
        medium_max=medium_max,
    )

    stations_df, stations_gdf = generate_synthetic_stations(
        grid_gdf=grid_gdf,
        demand_df=demand_res.demand_df,
        boundary_gdf=boundary.gdf_wgs84,
        anchors=demand_res.anchors,
        count=station_count,
        scenario=station_scenario,
        seed=seed,
        scenario_id=scenario_id,
    )

    candidates_df, candidates_gdf = generate_synthetic_candidates(
        grid_gdf=grid_gdf,
        demand_df=demand_res.demand_df,
        stations_gdf=stations_gdf,
        boundary_gdf=boundary.gdf_wgs84,
        roads_gdf=roads_gdf,
        count=candidate_count,
        seed=seed,
        scenario_id=scenario_id,
    )

    validation = validate_synthetic_scenario(
        demand_df=demand_res.demand_df,
        stations_df=stations_df,
        candidates_df=candidates_df,
        grid_gdf=grid_gdf,
        boundary_gdf=boundary.gdf_wgs84,
        expected_seed=seed,
    )
    if not validation.is_valid:
        raise DataValidationError(
            "Synthetic scenario failed validation; existing files were NOT overwritten. "
            f"Errors: {validation.errors}"
        )

    metadata: dict[str, Any] = {
        "project_name": APP_NAME,
        "scenario_id": scenario_id,
        "geographical_area": boundary.metadata.boundary_name,
        "boundary_status": boundary.metadata.verification_status,
        "boundary_source": boundary.metadata.source_organization,
        "grid_size_m": int(grid_size_m),
        "number_of_grid_cells": int(len(grid_gdf)),
        "number_of_demand_records": int(len(demand_res.demand_df)),
        "number_of_charging_stations": int(len(stations_df)),
        "number_of_candidate_locations": int(len(candidates_df)),
        "high_demand_cells": int(demand_res.scoring_summary.high_count),
        "medium_demand_cells": int(demand_res.scoring_summary.medium_count),
        "low_demand_cells": int(demand_res.scoring_summary.low_count),
        "random_seed": int(seed),
        "demand_weights": demand_res.scoring_summary.weights_used,
        "demand_weights_normalized": demand_res.scoring_summary.was_normalized,
        "demand_category_thresholds": {
            "low_below": float(low_max),
            "medium_below": float(medium_max),
            "high_at_or_above": float(medium_max),
        },
        "station_distribution_scenario": station_scenario,
        "used_road_network_reference": bool(demand_res.used_road_network),
        "generation_timestamp": datetime.now(timezone.utc).isoformat(),
        "generator_version": GENERATOR_VERSION,
        "data_origin": SYNTHETIC_DATA_ORIGIN,
        "assumptions": [
            "All EV demand, population, and activity indicators are synthetic 0-100 spatial proxies generated via distance-decay from 5 synthetic hotspot anchors.",
            "Existing charging stations and operator names are synthetic demonstration points; in 'uneven_coverage' mode they intentionally cluster near Anchor 1 while leaving Anchor 2 underserved.",
            "Candidate locations are demonstration points aligned to grid cells and optional OSM roads with land_feasibility='UNKNOWN' and grid_feasibility='UNKNOWN'.",
        ],
        "limitations": [
            "Demand scores represent a synthetic planning priority index, not measured EV charging loads or official vehicle forecasts.",
            "Synthetic charging stations do not reflect actual operational EVSE installations in Tumakuru.",
            "Candidate sites are not legally vetted, parcel-verified, or grid-interconnection approved construction locations.",
        ],
    }

    if save_files:
        output_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_csv(demand_res.demand_df, output_dir / SYNTHETIC_EV_DEMAND_PATH.name)
        atomic_write_csv(stations_df, output_dir / SYNTHETIC_STATIONS_CSV_PATH.name)
        atomic_write_geojson(stations_gdf, output_dir / SYNTHETIC_STATIONS_GEOJSON_PATH.name)
        atomic_write_csv(candidates_df, output_dir / SYNTHETIC_CANDIDATES_CSV_PATH.name)
        atomic_write_geojson(candidates_gdf, output_dir / SYNTHETIC_CANDIDATES_GEOJSON_PATH.name)
        atomic_write_text(
            output_dir / SYNTHETIC_ANCHORS_PATH.name,
            json.dumps(demand_res.anchors, indent=2),
        )
        atomic_write_text(
            output_dir / SYNTHETIC_METADATA_PATH.name,
            json.dumps(metadata, indent=2),
        )

    return SyntheticScenarioBundle(
        demand_df=demand_res.demand_df,
        stations_df=stations_df,
        stations_gdf=stations_gdf,
        candidates_df=candidates_df,
        candidates_gdf=candidates_gdf,
        anchors=demand_res.anchors,
        metadata=metadata,
        validation=validation,
    )


def load_saved_synthetic_scenario(
    synthetic_dir: Path = SYNTHETIC_DATA_DIR,
) -> SyntheticScenarioBundle | None:
    """Load previously generated synthetic scenario files from disk if all files exist."""
    required_files = [
        synthetic_dir / SYNTHETIC_EV_DEMAND_PATH.name,
        synthetic_dir / SYNTHETIC_STATIONS_CSV_PATH.name,
        synthetic_dir / SYNTHETIC_STATIONS_GEOJSON_PATH.name,
        synthetic_dir / SYNTHETIC_CANDIDATES_CSV_PATH.name,
        synthetic_dir / SYNTHETIC_CANDIDATES_GEOJSON_PATH.name,
        synthetic_dir / SYNTHETIC_METADATA_PATH.name,
    ]
    if not all(p.exists() for p in required_files):
        return None

    demand_df = pd.read_csv(required_files[0])
    stations_df = pd.read_csv(required_files[1])
    stations_gdf = gpd.read_file(required_files[2])
    candidates_df = pd.read_csv(required_files[3])
    candidates_gdf = gpd.read_file(required_files[4])
    metadata = json.loads(required_files[5].read_text(encoding="utf-8"))

    anchors_path = synthetic_dir / SYNTHETIC_ANCHORS_PATH.name
    anchors = json.loads(anchors_path.read_text(encoding="utf-8")) if anchors_path.exists() else []

    return SyntheticScenarioBundle(
        demand_df=demand_df,
        stations_df=stations_df,
        stations_gdf=stations_gdf,
        candidates_df=candidates_df,
        candidates_gdf=candidates_gdf,
        anchors=anchors,
        metadata=metadata,
        validation=ValidationReport(is_valid=True, checks_passed=["Loaded saved scenario"]),
    )
