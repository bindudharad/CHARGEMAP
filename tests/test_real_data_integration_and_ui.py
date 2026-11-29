"""Integration tests for real-world mode adapter, real-station Coverage Engine execution, and Page 09 UI."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from src.analysis.coverage.coverage_data import build_coverage_workspace
from src.analysis.coverage.coverage_distance_service import compute_coverage_distance_matrix
from src.analysis.coverage.coverage_engine import evaluate_coverage
from src.analysis.coverage.coverage_metrics import compute_coverage_metrics
from src.data_acquisition.data_mode_service import (
    build_real_vs_synthetic_comparison,
    load_real_world_bundle,
    prepare_coverage_inputs_for_mode,
)
from src.data_quality.provenance_validation import (
    MODE_REAL_PLUS_PROXIES,
    MODE_VERIFIED_REAL,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_real_world_bundle_and_comparative_audit() -> None:
    rw = load_real_world_bundle(auto_build=True)
    assert len(rw["master_gdf"]) == 315
    assert len(rw["municipal_stations_gdf"]) == 18
    assert len(rw["district_stations_gdf"]) == 66
    assert (rw["master_gdf"]["observed_utilization_status"] == "NOT_AVAILABLE_PUBLICLY").all()
    assert (rw["master_gdf"]["electricity_grid_feasibility_status"] == "UNKNOWN").all()

    comp = build_real_vs_synthetic_comparison()
    assert len(comp) >= 5
    assert "Verified Real World" in comp.columns
    assert "Synthetic Prototype" in comp.columns


def test_coverage_engine_runs_cleanly_on_verified_real_bee_stations_and_worldpop() -> None:
    for mode in (MODE_VERIFIED_REAL, MODE_REAL_PLUS_PROXIES):
        inputs = prepare_coverage_inputs_for_mode(mode)
        assert len(inputs["stations_df"]) == 18
        assert inputs["candidates_df"] is None  # Never fabricates candidate parcels in real mode

        ws = build_coverage_workspace(
            grid_gdf=inputs["grid_gdf"],
            demand_df=inputs["demand_df"],
            stations_df=inputs["stations_df"],
            candidates_df=None,
            boundary_gdf=inputs["boundary_gdf"],
            roads_gdf=inputs["roads_gdf"],
            weight_field=inputs["recommended_weight"],
        )
        dist_res = compute_coverage_distance_matrix(
            origins_df=ws.demand_gdf,
            stations_df=ws.stations_gdf,
            method="haversine",
        )
        cov = evaluate_coverage(
            ws.demand_gdf,
            ws.stations_gdf,
            dist_res,
            threshold_km=2.0,
            weight_field=ws.active_weight_field,
        )
        metrics = compute_coverage_metrics(cov)
        assert metrics.total_cells == 315
        assert 0 < metrics.covered_cells <= 315
        assert metrics.demand_weighted_coverage_pct is not None
        assert 0.0 < metrics.demand_weighted_coverage_pct <= 100.0


def test_page09_data_quality_and_sources_renders_cleanly() -> None:
    at = AppTest.from_file(
        str(PROJECT_ROOT / "pages" / "09_Data_Quality_And_Sources.py"),
        default_timeout=35,
    )
    at.run()
    assert not at.exception
    metric_values = [m.value for m in at.metric]
    assert "18" in metric_values
    assert "66" in metric_values
    assert "NOT AVAILABLE" in metric_values
    assert "AWAITING EXPORT" in metric_values
