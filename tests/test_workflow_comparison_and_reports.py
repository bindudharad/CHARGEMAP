"""Tests for workflow scenario comparison and unified 17-artifact export/reporting."""

from __future__ import annotations

import io
import json

import geopandas as gpd
import pandas as pd

from src.utils.constants import CRS_GEOGRAPHIC
from src.visualization.integrated_map import build_integrated_workflow_map
from src.visualization.workflow_charts import (
    integrated_coverage_improvement_chart,
    scenario_runs_comparison_chart,
    workflow_stage_runtime_chart,
)
from src.workflow import (
    IntegratedWorkflowConfig,
    build_all_workflow_exports,
    build_integrated_html_report,
    build_integrated_markdown_report,
    build_integrated_pdf_bytes,
    compare_workflow_runs,
    run_integrated_workflow,
)


def test_scenario_comparison_compatible_and_incompatible() -> None:
    run_p2 = run_integrated_workflow(
        IntegratedWorkflowConfig(distance_method="haversine", coverage_threshold_km=2.0, station_budget_p=2)
    )
    run_p5 = run_integrated_workflow(
        IntegratedWorkflowConfig(distance_method="haversine", coverage_threshold_km=2.0, station_budget_p=5)
    )
    run_euc = run_integrated_workflow(
        IntegratedWorkflowConfig(distance_method="euclidean", coverage_threshold_km=2.5, station_budget_p=5)
    )

    comp_ok = compare_workflow_runs(run_p2, run_p5)
    assert comp_ok.methodology_compatible is True
    assert comp_ok.compatibility_warnings == []
    assert len(comp_ok.comparison_df) >= 7
    opt_row = comp_ok.comparison_df[comp_ok.comparison_df["metric"] == "Optimized Coverage (%)"].iloc[0]
    assert float(opt_row["scenario_b"]) >= float(opt_row["scenario_a"])

    comp_diff = compare_workflow_runs(run_p2, run_euc)
    assert comp_diff.methodology_compatible is False
    assert len(comp_diff.compatibility_warnings) >= 2


def test_all_17_workflow_exports_and_visualizations_valid() -> None:
    run = run_integrated_workflow(IntegratedWorkflowConfig(station_budget_p=4))
    exports = build_all_workflow_exports(run)

    expected_keys = {
        "01_master_analytical_dataset.csv",
        "02_distance_analysis.csv",
        "03_similarity_results.csv",
        "04_clustering_assignments.csv",
        "05_cluster_summaries.csv",
        "06_coverage_results.csv",
        "07_underserved_areas.csv",
        "08_optimization_selected_locations.csv",
        "09_optimization_coverage_improvement.csv",
        "10_final_scenario_comparison.csv",
        "11_master_gis_results.geojson",
        "12_workflow_configuration.json",
        "13_workflow_manifest.json",
        "14_final_analytical_report.pdf",
        "15_final_analytical_report.md",
        "16_final_analytical_report.html",
        "17_candidate_cell_traceability.csv",
    }
    assert set(exports.keys()) == expected_keys
    assert all(len(v) > 0 for v in exports.values())

    # Validate GeoJSON CRS & attributes
    geo = gpd.read_file(io.BytesIO(exports["11_master_gis_results.geojson"]))
    assert len(geo) == len(run.master_data.grid_demand_gdf)
    assert str(geo.crs).upper() == CRS_GEOGRAPHIC
    assert "workflow_run_id" in geo.columns

    # Validate JSON & PDF signatures
    manifest = json.loads(exports["13_workflow_manifest.json"].decode("utf-8"))
    assert manifest["workflow_run_id"] == run.workflow_run_id
    assert manifest["cross_stage_validation"]["passed"] is True
    assert exports["14_final_analytical_report.pdf"][:4] == b"%PDF"

    # Validate Markdown & HTML contain key metadata and synthetic disclaimer
    md_text = build_integrated_markdown_report(run)
    html_text = build_integrated_html_report(run)
    pdf_bytes = build_integrated_pdf_bytes(run)
    assert run.workflow_run_id in md_text
    assert "SYNTHETIC" in md_text.upper()
    assert run.workflow_run_id in html_text
    assert pdf_bytes[:4] == b"%PDF"

    # Validate Traceability CSV
    tr_df = pd.read_csv(io.StringIO(exports["17_candidate_cell_traceability.csv"].decode("utf-8")))
    assert set(tr_df["selected_candidate_id"]).issubset(set(run.optimization_result.selected_candidate_ids))

    # Validate Map & Plotly charts
    fmap = build_integrated_workflow_map(run)
    assert fmap is not None
    assert workflow_stage_runtime_chart(run) is not None
    assert integrated_coverage_improvement_chart(run) is not None
    assert scenario_runs_comparison_chart(compare_workflow_runs(run, run)) is not None
