"""End-to-end ChargeMap Optimization integration & Streamlit AppTest verification (Part 24.8 & 24.9)."""

from __future__ import annotations

import io
from pathlib import Path

import geopandas as gpd
import pandas as pd
from streamlit.testing.v1 import AppTest

from src.optimization import (
    MCLPConfig,
    build_optimization_coverage_inputs,
    execute_verified_mclp_run,
    export_optimized_coverage_geojson_bytes,
    export_selected_locations_csv_bytes,
    prepare_optimization_workspace,
    run_budget_sensitivity,
    run_threshold_sensitivity,
    solve_mclp,
)
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED
from src.visualization.optimization_charts import (
    baseline_vs_optimized_coverage_chart,
    budget_sensitivity_chart,
    candidate_contribution_chart,
    mclp_vs_greedy_chart,
    threshold_sensitivity_chart,
)
from src.visualization.optimization_map import (
    build_candidate_evaluation_map,
    build_optimized_infrastructure_map,
)
from src.visualization.overview_metrics import collect_overview_payload

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_real_chargemap_mclp_pipeline_and_verification() -> None:
    opt_ws = prepare_optimization_workspace(weight_field="demand_score")
    assert len(opt_ws.demand_gdf) == 315
    assert len(opt_ws.stations_gdf) == 12
    assert len(opt_ws.candidates_gdf) == 40
    assert opt_ws.projected_crs == CRS_PROJECTED
    # Real candidate cost data does not exist; feasibility stays UNKNOWN
    assert opt_ws.candidate_costs is None
    assert (opt_ws.candidate_eligibility_df["land_feasibility"] == "UNKNOWN").all()

    cov_in = build_optimization_coverage_inputs(
        opt_ws=opt_ws,
        threshold_km=2.0,
        distance_method="haversine",
        use_cache=False,
    )
    assert cov_in.a_matrix.shape == (315, len(opt_ws.eligible_candidate_ids))

    bundle = execute_verified_mclp_run(
        opt_ws=opt_ws,
        cov_inputs=cov_in,
        config=MCLPConfig(max_stations_p=5),
        solve_mclp_fn=solve_mclp,
        include_greedy=True,
    )
    assert bundle.model_result.is_optimal is True
    assert bundle.validation_report.passed is True
    assert bundle.scenario_comparison is not None
    assert bundle.scenario_comparison.weighted_coverage_gain_pp > 0.0
    assert len(bundle.model_result.selected_candidate_ids) == 5
    # Verify exact combinatorial selection strictly >= greedy heuristic
    assert bundle.model_result.objective_value >= bundle.greedy_comparison.objective_newly_covered_weight - 1e-4

    # Sensitivity checks on real data
    b_sens = run_budget_sensitivity(opt_ws, cov_in, budgets_p=[1, 3, 5])
    assert list(b_sens.curve_df["validation_passed"]) == [True, True, True]
    t_sens = run_threshold_sensitivity(opt_ws, thresholds_km=[1.0, 2.0, 3.0], station_budget_p=5)
    assert list(t_sens.curve_df["validation_passed"]) == [True, True, True]

    # Maps, charts, and EPSG:4326 GeoJSON exports generate cleanly
    assert len(bundle.demand_assignments_df) == 315
    sel_csv = pd.read_csv(io.StringIO(export_selected_locations_csv_bytes(bundle).decode("utf-8")))
    assert set(sel_csv["candidate_id"]) == set(bundle.model_result.selected_candidate_ids)

    geo = gpd.read_file(io.BytesIO(export_optimized_coverage_geojson_bytes(opt_ws, bundle)))
    assert len(geo) == 315
    assert str(geo.crs).upper() == CRS_GEOGRAPHIC

    assert build_candidate_evaluation_map(opt_ws, bundle.candidate_assessment_df) is not None
    assert build_optimized_infrastructure_map(opt_ws, bundle) is not None
    assert baseline_vs_optimized_coverage_chart(bundle) is not None
    assert candidate_contribution_chart(bundle) is not None
    assert mclp_vs_greedy_chart(bundle) is not None
    assert budget_sensitivity_chart(b_sens, active_p=5) is not None
    assert threshold_sensitivity_chart(t_sens) is not None


def test_overview_routes_and_optimization_streamlit_page_renders_and_updates() -> None:
    payload = collect_overview_payload()
    assert "optimal_location" in payload["routes"]
    assert payload["module_availability"]["location_optimization"] is True

    at = AppTest.from_file(str(PROJECT_ROOT / "pages" / "07_Optimal_Charging_Location.py"), default_timeout=45)
    at.run()
    assert not at.exception
    assert len(at.tabs) == 6
    assert any("OPTIMAL CHARGING LOCATION STUDIO" in m.value for m in at.markdown)
    assert len(at.dataframe) >= 4
    assert len(at.button) >= 1

    # Adjust station budget P to 3 and trigger Run Optimization button
    for s in at.slider:
        if "Station Budget" in s.label:
            s.set_value(3)
            break
    for btn in at.button:
        if btn.label == "Run Optimization":
            btn.click()
            break
    at.run()
    assert not at.exception
    assert "Optimal" in str(at.session_state["mclp_state"]["bundle"].model_result.solver_status)
    assert len(at.session_state["mclp_state"]["bundle"].model_result.selected_candidate_ids) <= 3
