"""Scenario comparison, sensitivity curves, redundant extension, and exports tests (Part 24.5 & 24.7)."""

from __future__ import annotations

import io
import json

import geopandas as gpd
import pandas as pd
import pytest

from src.optimization.coverage_matrix import build_optimization_coverage_inputs
from src.optimization.mclp_model import MCLPConfig, solve_mclp, solve_redundant_coverage_mclp
from src.optimization.optimization_data import prepare_optimization_workspace
from src.optimization.optimization_export import (
    export_baseline_vs_optimized_csv_bytes,
    export_budget_sensitivity_csv_bytes,
    export_candidate_assessment_csv_bytes,
    export_candidate_coverage_matrix_csv_bytes,
    export_candidate_distance_matrix_csv_bytes,
    export_demand_assignments_csv_bytes,
    export_optimization_metadata_json_bytes,
    export_optimized_coverage_geojson_bytes,
    export_selected_locations_csv_bytes,
    export_threshold_sensitivity_csv_bytes,
)
from src.optimization.sensitivity_service import run_budget_sensitivity, run_threshold_sensitivity
from src.optimization.solution_validator import execute_verified_mclp_run
from src.reporting.optimization_report import build_optimization_markdown_report, build_optimization_pdf_bytes
from src.utils.constants import CRS_GEOGRAPHIC
from tests.test_optimization_math import _make_tiny_workspace


def test_sensitivity_redundancy_and_all_ten_exports_plus_reports() -> None:
    ws = _make_tiny_workspace()
    opt_ws = prepare_optimization_workspace(ws, weight_field="demand_score")
    cov_in = build_optimization_coverage_inputs(opt_ws, threshold_km=1.0, distance_method="euclidean", use_cache=False)

    bundle = execute_verified_mclp_run(opt_ws, cov_in, MCLPConfig(max_stations_p=2), solve_mclp)
    assert bundle.scenario_comparison is not None
    assert bundle.scenario_comparison.proposed_metrics.covered_cells == 3
    assert bundle.scenario_comparison.count_coverage_gain_pp == pytest.approx(100.0)
    assert bundle.scenario_comparison.weighted_coverage_gain_pp == pytest.approx(100.0)

    # Budget sensitivity P=0,1,2,3 -> non-decreasing coverage
    b_sens = run_budget_sensitivity(opt_ws, cov_in, budgets_p=[0, 1, 2, 3])
    objs = b_sens.curve_df["objective_newly_covered_weight"].tolist()
    assert objs == sorted(objs)
    assert b_sens.curve_df["validation_passed"].all()

    # Threshold sensitivity R=0.5, 1.0, 2.0 -> coverage improves with threshold
    t_sens = run_threshold_sensitivity(opt_ws, thresholds_km=[0.5, 1.0, 2.0], station_budget_p=1, distance_method="euclidean")
    t_covs = t_sens.curve_df["optimized_weighted_coverage_pct"].tolist()
    assert t_covs[0] <= t_covs[1] <= t_covs[2]
    assert t_sens.curve_df["validation_passed"].all()

    # Redundant 2-level coverage model runs distinctly
    red = solve_redundant_coverage_mclp(opt_ws, cov_in, max_stations_p=2, second_level_weight=0.25)
    assert red.is_optimal is True
    assert red.cells_covered_twice_or_more >= 1

    # Verify all 10 downloads & both reports
    for csv_bytes in (
        export_candidate_assessment_csv_bytes(bundle),
        export_candidate_distance_matrix_csv_bytes(cov_in, bundle),
        export_candidate_coverage_matrix_csv_bytes(cov_in, bundle),
        export_selected_locations_csv_bytes(bundle),
        export_demand_assignments_csv_bytes(bundle),
        export_baseline_vs_optimized_csv_bytes(bundle),
        export_budget_sensitivity_csv_bytes(b_sens, bundle),
        export_threshold_sensitivity_csv_bytes(t_sens, bundle),
    ):
        df = pd.read_csv(io.StringIO(csv_bytes.decode("utf-8")))
        assert len(df) >= 1
        assert df["run_id"].iloc[0] == bundle.run_id
        assert "SYNTHETIC" in str(df["data_provenance"].iloc[0])

    meta_obj = json.loads(export_optimization_metadata_json_bytes(bundle).decode("utf-8"))
    assert meta_obj["run_id"] == bundle.run_id
    assert meta_obj["validation_report"]["passed"] is True

    geo_gdf = gpd.read_file(io.BytesIO(export_optimized_coverage_geojson_bytes(opt_ws, bundle)))
    assert str(geo_gdf.crs).upper() == CRS_GEOGRAPHIC
    assert len(geo_gdf) == 3

    md_rep = build_optimization_markdown_report(bundle)
    assert bundle.run_id in md_rep
    assert "SYNTHETIC prototype data" in md_rep

    pdf_bytes = build_optimization_pdf_bytes(bundle)
    assert pdf_bytes.startswith(b"%PDF")
