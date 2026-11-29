"""End-to-end integration, export, and Streamlit AppTest verification for Coverage Studio."""

from __future__ import annotations

import io
from pathlib import Path

import geopandas as gpd
import pandas as pd
from streamlit.testing.v1 import AppTest

from src.analysis.coverage import (
    analyze_coverage_gaps,
    compare_existing_vs_proposed,
    compute_candidate_marginal_impacts,
    compute_coverage_distance_matrix,
    compute_coverage_metrics,
    compute_coverage_sensitivity,
    compute_geographical_area_coverage,
    evaluate_coverage,
    export_candidate_impact_csv_bytes,
    export_coverage_cells_csv_bytes,
    export_coverage_geojson_bytes,
    export_coverage_summary_csv_bytes,
    export_scenario_comparison_csv_bytes,
    export_sensitivity_csv_bytes,
    export_underserved_cells_csv_bytes,
    load_coverage_workspace,
)
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED
from src.visualization.coverage_charts import (
    candidate_impact_ranking_chart,
    covered_vs_uncovered_comparison_chart,
    nearest_distance_histogram_chart,
    scenario_comparison_bar_chart,
    sensitivity_curve_chart,
)
from src.visualization.coverage_map import (
    build_area_coverage_map,
    build_coverage_map,
    build_scenario_transition_map,
)
from src.visualization.overview_metrics import collect_overview_payload

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_real_chargemap_coverage_pipeline_and_exports() -> None:
    ws = load_coverage_workspace("demand_score")
    assert len(ws.demand_gdf) == 315
    assert len(ws.stations_gdf) == 12
    assert ws.candidates_gdf is not None and len(ws.candidates_gdf) == 40

    # Haversine + Euclidean + Local OSM road network
    dmat_hav = compute_coverage_distance_matrix(
        ws.demand_gdf, ws.stations_gdf, method="haversine", dataset_fingerprint=ws.dataset_fingerprint
    )
    dmat_euc = compute_coverage_distance_matrix(
        ws.demand_gdf, ws.stations_gdf, method="euclidean", dataset_fingerprint=ws.dataset_fingerprint
    )
    dmat_road = compute_coverage_distance_matrix(
        ws.demand_gdf, ws.stations_gdf, method="road_network_local", dataset_fingerprint=ws.dataset_fingerprint
    )
    assert dmat_hav.overall_status == "COMPLETE"
    assert dmat_euc.overall_status == "COMPLETE"
    assert dmat_road.available_pairs > 0

    ev = evaluate_coverage(ws.demand_gdf, ws.stations_gdf, dmat_hav, threshold_km=2.0, weight_field="demand_score")
    met = compute_coverage_metrics(ev)
    assert met.covered_cells + met.uncovered_cells == 315
    assert 0.0 < met.count_coverage_pct < 100.0
    assert 0.0 < met.demand_weighted_coverage_pct < 100.0

    gap = analyze_coverage_gaps(ev)
    assert gap.uncovered_count == met.uncovered_cells

    impact = compute_candidate_marginal_impacts(
        ws.demand_gdf, ws.stations_gdf, ws.candidates_gdf, ev, weight_field="demand_score"
    )
    assert len(impact.impact_df) == 40
    top_3 = impact.impact_df["candidate_id"].head(3).tolist()

    comp = compare_existing_vs_proposed(
        ws.demand_gdf,
        ws.stations_gdf,
        ws.candidates_gdf,
        selected_candidate_ids=top_3,
        distance_method="haversine",
        threshold_km=2.0,
        weight_field="demand_score",
        dataset_fingerprint=ws.dataset_fingerprint,
    )
    assert comp.proposed_metrics.covered_cells >= comp.existing_metrics.covered_cells
    assert len(comp.newly_covered_cell_ids) == (
        comp.proposed_metrics.covered_cells - comp.existing_metrics.covered_cells
    )

    sens = compute_coverage_sensitivity(
        ws.demand_gdf, ws.stations_gdf, dmat_hav, thresholds_km=(0.5, 1.0, 2.0, 3.0, 5.0), weight_field="demand_score"
    )
    assert len(sens.curve_df) == 5

    area = compute_geographical_area_coverage(ws.boundary_gdf, ws.stations_gdf, radius_km=2.0, projected_crs=CRS_PROJECTED)
    assert area.available is True
    assert 0.0 < area.area_coverage_pct <= 100.0

    # Exports are non-empty & valid
    cells_csv = pd.read_csv(io.BytesIO(export_coverage_cells_csv_bytes(ev)))
    assert len(cells_csv) == 315
    assert len(pd.read_csv(io.BytesIO(export_coverage_summary_csv_bytes(met)))) > 10
    assert len(pd.read_csv(io.BytesIO(export_underserved_cells_csv_bytes(gap)))) == gap.uncovered_count
    assert len(pd.read_csv(io.BytesIO(export_scenario_comparison_csv_bytes(comp)))) >= 8
    assert len(pd.read_csv(io.BytesIO(export_candidate_impact_csv_bytes(impact)))) == 40
    assert len(pd.read_csv(io.BytesIO(export_sensitivity_csv_bytes(sens)))) == 5
    gj_gdf = gpd.read_file(io.BytesIO(export_coverage_geojson_bytes(ev)))
    assert str(gj_gdf.crs) == CRS_GEOGRAPHIC
    assert len(gj_gdf) == 315

    # Charts and maps construct cleanly
    assert build_coverage_map(ev.cell_results_gdf, ws.stations_gdf, ws.boundary_gdf, area_coverage=area, show_buffers=True) is not None
    assert build_scenario_transition_map(comp.cell_transition_gdf, ws.stations_gdf, ws.candidates_gdf, top_3, ws.boundary_gdf) is not None
    assert build_area_coverage_map(area, ws.boundary_gdf, ws.stations_gdf) is not None
    assert len(nearest_distance_histogram_chart(ev).data) >= 1
    assert len(covered_vs_uncovered_comparison_chart(met).data) == 2
    assert len(scenario_comparison_bar_chart(comp).data) == 2
    assert len(candidate_impact_ranking_chart(impact).data) == 1
    assert len(sensitivity_curve_chart(sens).data) == 1


def test_charging_coverage_streamlit_page_renders_and_updates() -> None:
    payload = collect_overview_payload()
    assert payload["routes"]["charging_coverage"].endswith("/Charging_Coverage_Analysis")

    at = AppTest.from_file(
        str(PROJECT_ROOT / "pages" / "06_Charging_Coverage_Analysis.py"),
        default_timeout=45,
    )
    at.run()
    assert not at.exception
    assert len(at.tabs) == 7
    assert len(at.metric) >= 12

    # Switch threshold preset to 3.0 km and distance method to euclidean
    at.selectbox(key="cov_threshold_preset").select("3.0 km").run()
    assert not at.exception
    at.selectbox(key="cov_distance_method").select("euclidean").run()
    assert not at.exception
    at.button(key="btn_run_coverage").click().run()
    assert not at.exception
