"""Offline tests for synthetic data validation and atomic scenario persistence."""

import json
from pathlib import Path

import geopandas as gpd
from shapely.geometry import Polygon

from src.demand.scenario_manager import (
    generate_and_save_synthetic_scenario,
    load_saved_synthetic_scenario,
)
from src.geospatial.grid_generator import generate_study_grid
from src.ingestion.boundary_loader import validate_boundary_gdf
from src.ingestion.data_validator import validate_synthetic_scenario
from src.utils.constants import CRS_PROJECTED


def _test_boundary_and_grid():
    poly = Polygon(
        [
            (726000, 1474000),
            (729000, 1474000),
            (729000, 1477000),
            (726000, 1477000),
            (726000, 1474000),
        ]
    )
    raw = gpd.GeoDataFrame({"name": ["TestBoundary"]}, geometry=[poly], crs=CRS_PROJECTED)
    loaded = validate_boundary_gdf(raw)
    grid = generate_study_grid(loaded.gdf_wgs84, grid_size_m=500)
    return loaded, grid


def test_full_scenario_validation_and_atomic_save(tmp_path: Path) -> None:
    boundary, grid = _test_boundary_and_grid()
    bundle = generate_and_save_synthetic_scenario(
        boundary=boundary,
        grid_gdf=grid,
        roads_gdf=None,
        seed=42,
        station_count=10,
        candidate_count=20,
        grid_size_m=500,
        output_dir=tmp_path,
        save_files=True,
    )

    assert bundle.validation.is_valid
    assert (tmp_path / "ev_demand.csv").exists()
    assert (tmp_path / "charging_stations.csv").exists()
    assert (tmp_path / "charging_stations.geojson").exists()
    assert (tmp_path / "candidate_sites.csv").exists()
    assert (tmp_path / "candidate_sites.geojson").exists()
    assert (tmp_path / "scenario_metadata.json").exists()
    assert (tmp_path / "hotspot_anchors.json").exists()

    meta = json.loads((tmp_path / "scenario_metadata.json").read_text(encoding="utf-8"))
    assert meta["boundary_status"] == boundary.metadata.verification_status
    assert meta["number_of_demand_records"] == 36
    assert meta["number_of_charging_stations"] == 10
    assert meta["number_of_candidate_locations"] == 20
    assert meta["data_origin"] == "SYNTHETIC"

    reloaded = load_saved_synthetic_scenario(tmp_path)
    assert reloaded is not None
    assert len(reloaded.demand_df) == 36
    assert len(reloaded.stations_gdf) == 10
    assert len(reloaded.candidates_gdf) == 20


def test_validator_catches_out_of_bounds_and_missing_provenance() -> None:
    boundary, grid = _test_boundary_and_grid()
    bundle = generate_and_save_synthetic_scenario(
        boundary=boundary,
        grid_gdf=grid,
        roads_gdf=None,
        seed=42,
        station_count=6,
        candidate_count=10,
        save_files=False,
    )

    bad_stations = bundle.stations_df.copy()
    bad_stations.loc[0, "latitude"] = 25.0  # far outside test polygon
    bad_stations.loc[1, "data_origin"] = "REAL"

    report = validate_synthetic_scenario(
        demand_df=bundle.demand_df,
        stations_df=bad_stations,
        candidates_df=bundle.candidates_df,
        grid_gdf=grid,
        boundary_gdf=boundary.gdf_wgs84,
        expected_seed=42,
    )
    assert not report.is_valid
    assert any("outside the study boundary" in err for err in report.errors)
    assert any("SYNTHETIC" in err for err in report.errors)
