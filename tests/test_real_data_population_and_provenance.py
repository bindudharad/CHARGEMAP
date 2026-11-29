"""Tests for WorldPop 2020 EPSG:32643 zonal population, OSM road metrics, proxies, and provenance."""

from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pytest

from src.data_acquisition.data_normalizer import build_modelled_potential_demand_proxy
from src.data_acquisition.osm_ev_importer import extract_road_accessibility_per_cell
from src.data_acquisition.population_importer import compute_worldpop_zonal_population
from src.data_quality.provenance_validation import (
    MODE_REAL_PLUS_PROXIES,
    MODE_SYNTHETIC_DEMO,
    MODE_VERIFIED_REAL,
    validate_mode_purity,
)
from src.data_quality.quality_scoring import compute_quality_score
from src.utils.config import DATA_DIR, PROCESSED_DATA_DIR, PROCESSED_ROADS_DIR, RAW_DATA_DIR

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_worldpop_zonal_population_and_osm_road_metrics_on_tumakuru_grid() -> None:
    grid_gdf = gpd.read_file(PROCESSED_DATA_DIR / "grid_cells_500m.geojson")
    roads_gdf = gpd.read_file(PROCESSED_ROADS_DIR / "tumakuru_roads.geojson")
    tif_path = RAW_DATA_DIR / "real_world" / "population" / "worldpop_ind_ppp_2020_1km_UNadj.tif"

    pop_res = compute_worldpop_zonal_population(tif_path, grid_gdf=grid_gdf)
    assert len(pop_res.cell_population_df) == 315
    assert pop_res.total_grid_population_estimate > 100_000.0
    assert (pop_res.cell_population_df["population_estimate"] >= 0.0).all()
    assert (pop_res.cell_population_df["population_epoch"] == 2020).all()

    road_df = extract_road_accessibility_per_cell(grid_gdf=grid_gdf, roads_gdf=roads_gdf)
    assert len(road_df) == 315
    assert (road_df["osm_road_length_m"] >= 0.0).all()
    assert int(road_df["osm_road_segment_count"].sum()) > 1000

    proxy_df = build_modelled_potential_demand_proxy(pop_res.cell_population_df, road_df)
    assert len(proxy_df) == 315
    assert proxy_df["potential_demand_proxy_score"].between(0.0, 100.0).all()
    assert (proxy_df["demand_provenance"] == "MODELLED_POTENTIAL_DEMAND_PROXY").all()
    assert (proxy_df["observed_ev_demand_status"] == "NOT_AVAILABLE_PUBLICLY").all()


def test_mode_purity_blocks_synthetic_contamination_in_real_modes() -> None:
    validate_mode_purity(MODE_VERIFIED_REAL, ["OFFICIAL_GOV_BEE_SNAPSHOT", "WORLDPOP_2020"])
    validate_mode_purity(MODE_SYNTHETIC_DEMO, ["SYNTHETIC"])

    with pytest.raises(ValueError, match="Mode purity violation"):
        validate_mode_purity(MODE_VERIFIED_REAL, ["OFFICIAL_GOV_BEE_SNAPSHOT", "SYNTHETIC"])

    with pytest.raises(ValueError, match="Mode purity violation"):
        validate_mode_purity(MODE_REAL_PLUS_PROXIES, ["MODELLED_POTENTIAL_DEMAND_PROXY", "SYNTHETIC_DEMO"])


def test_multi_dimensional_quality_score_and_manifest_integrity() -> None:
    qs = compute_quality_score(
        "TEST_DS",
        "Test Dataset",
        "VALIDATED_WITH_LIMITATIONS",
        authority_score=90,
        geographic_precision_score=80,
        temporal_recency_score=50,
        completeness_score=70,
        consistency_score=85,
        verification_status_score=75,
        license_clarity_score=100,
        identified_gaps=["Snapshot >180 days old"],
    )
    assert np.isclose(qs.composite_summary_score, (90 + 80 + 50 + 70 + 85 + 75 + 100) / 7.0, atol=0.02)

    manifest_path = DATA_DIR / "metadata" / "DATASET_MANIFEST.json"
    assert manifest_path.exists()
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert len(payload["entries"]) >= 6
    for entry in payload["entries"]:
        assert len(entry["sha256"]) == 64
        assert (PROJECT_ROOT / entry["path"]).exists()
