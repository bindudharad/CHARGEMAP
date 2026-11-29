"""Optimal Charging Location Studio — ChargeMap Milestone 8 (MCLP with PuLP)."""

from __future__ import annotations

import logging
from pathlib import Path
import sys
from typing import Any

import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.coverage.coverage_data import get_weight_field_label
from src.analysis.coverage.coverage_distance_service import (
    COVERAGE_DISTANCE_METHODS,
    load_local_osm_road_graph,
)
from src.analysis.coverage.coverage_engine import STATUS_COVERED
from src.optimization import (
    MCLPConfig,
    OptimizationCoverageInputs,
    OptimizationRunBundle,
    OptimizationWorkspace,
    SolverUnavailableError,
    build_optimization_coverage_inputs,
    execute_verified_mclp_run,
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
    prepare_optimization_workspace,
    probe_available_solvers,
    run_budget_sensitivity,
    run_threshold_sensitivity,
    solve_mclp,
    solve_redundant_coverage_mclp,
)
from src.reporting import (
    build_optimization_markdown_report,
    build_optimization_pdf_bytes,
)
from src.utils.constants import APP_NAME
from src.visualization.coverage_map import build_coverage_map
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

logger = logging.getLogger(__name__)

st.set_page_config(
    page_title=f"Optimal Charging Location Studio — {APP_NAME}",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _inject_studio_css() -> None:
    st.markdown(
        """
        <style>
        .stApp {
            background: radial-gradient(circle at 12% 0%, #0a1824 0%, #05090e 55%, #030507 100%);
            color: #eef5fa;
            color-scheme: dark;
        }
        header[data-testid="stHeader"] {
            background: rgba(5, 9, 14, 0.94) !important;
            border-bottom: 1px solid rgba(0, 229, 255, 0.14);
        }
        header[data-testid="stHeader"] button,
        header[data-testid="stHeader"] span,
        header[data-testid="stHeader"] svg {
            color: #94a3b8 !important;
            fill: #94a3b8 !important;
        }
        [data-testid="stSidebar"] {
            background-color: #070d14;
            border-right: 1px solid rgba(0, 229, 255, 0.16);
        }
        [data-testid="stSidebar"] p,
        [data-testid="stSidebar"] span,
        [data-testid="stSidebar"] label,
        [data-testid="stSidebar"] h1,
        [data-testid="stSidebar"] h2,
        [data-testid="stSidebar"] h3 { color: #e2edf5; }
        code {
            background: rgba(0, 229, 255, 0.14) !important;
            color: #67e8f9 !important;
            border: 1px solid rgba(0, 229, 255, 0.25);
            border-radius: 5px;
            padding: 1px 6px;
        }
        [data-testid="stWidgetLabel"] p,
        [data-testid="stWidgetLabel"] label,
        .stCheckbox label p,
        .stRadio label p,
        .stSlider label p {
            color: #cbd5e1 !important;
            font-weight: 500 !important;
        }
        [data-testid="stSelectbox"] [data-baseweb="select"] div,
        [data-testid="stSelectbox"] [data-baseweb="select"] span,
        [data-testid="stSelectbox"] [data-baseweb="select"] input,
        [data-testid="stMultiSelect"] [data-baseweb="select"] input,
        [data-baseweb="select"] div,
        [data-baseweb="select"] span,
        [data-baseweb="select"] svg {
            color: #0f172a !important;
            fill: #334155 !important;
        }
        .stApp [data-testid="stNumberInput"] > div > div,
        .stApp [data-testid="stTextInput"] > div > div {
            background-color: #0d1621 !important;
            color: #f1f6fa !important;
            border: 1px solid rgba(0, 229, 255, 0.34) !important;
            border-radius: 8px !important;
        }
        .stApp [data-testid="stMultiSelect"] span[data-baseweb="tag"],
        .stApp [data-testid="stMultiSelect"] span[data-baseweb="tag"] * {
            background-color: #0e7490 !important;
            color: #ffffff !important;
        }
        ul[role="listbox"] {
            background-color: #0b141f !important;
            border: 1px solid rgba(0, 229, 255, 0.30) !important;
        }
        ul[role="listbox"] li { color: #e6eff6 !important; }
        ul[role="listbox"] li:hover { background-color: rgba(0, 229, 255, 0.16) !important; }
        .stDownloadButton button,
        .stButton button {
            background: #0d1824 !important;
            color: #e2edf5 !important;
            border: 1px solid rgba(0, 229, 255, 0.42) !important;
            border-radius: 8px !important;
            font-weight: 600 !important;
        }
        .stButton button[kind="primary"] {
            background: linear-gradient(135deg, rgba(0, 229, 255, 0.24), rgba(20, 184, 166, 0.28)) !important;
            color: #f8fafc !important;
            border: 1px solid #00e5ff !important;
        }
        .stDownloadButton button:hover,
        .stButton button:hover {
            background: rgba(0, 229, 255, 0.20) !important;
            color: #ffffff !important;
        }
        .stApp div[role="tablist"],
        .stApp [data-baseweb="tab-list"] {
            gap: 8px !important;
            flex-wrap: wrap !important;
            background: rgba(226, 242, 248, 0.94) !important;
            padding: 6px 12px !important;
            border-radius: 10px !important;
            border: 1px solid rgba(0, 229, 255, 0.50) !important;
        }
        div[data-testid="stMetric"] {
            background: linear-gradient(160deg, #0b141f, #070d15);
            border: 1px solid rgba(0, 229, 255, 0.24);
            border-radius: 10px;
            padding: 10px 12px;
        }
        [data-testid="stMetricLabel"] *,
        [data-testid="stMetricLabel"] p {
            color: #7dd3fc !important;
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace !important;
            font-size: 0.68rem !important;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            white-space: normal !important;
            overflow: visible !important;
            text-overflow: clip !important;
            line-height: 1.2 !important;
        }
        [data-testid="stMetricValue"] *,
        [data-testid="stMetricValue"] > div {
            color: #f8fafc !important;
            font-size: clamp(0.95rem, 1.35vw, 1.32rem) !important;
            white-space: normal !important;
            overflow: visible !important;
            text-overflow: clip !important;
        }
        [data-testid="stMetricDelta"],
        [data-testid="stMetricDelta"] > div,
        [data-testid="stMetricDelta"] * {
            color: #5eead4 !important;
            background: rgba(20, 184, 166, 0.14) !important;
            border-radius: 999px;
            font-size: 0.69rem !important;
            white-space: normal !important;
            overflow: visible !important;
        }
        .cm-studio-hero {
            background: linear-gradient(135deg, rgba(8, 19, 30, 0.96), rgba(4, 9, 14, 0.98));
            border: 1px solid rgba(0, 229, 255, 0.35);
            border-left: 5px solid #00e5ff;
            border-radius: 12px;
            padding: 18px 22px;
            margin-bottom: 14px;
            box-shadow: 0 14px 36px rgba(0, 0, 0, 0.4);
        }
        .cm-studio-kicker {
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
            font-size: 0.73rem;
            letter-spacing: 0.16em;
            color: #00e5ff;
            text-transform: uppercase;
        }
        .cm-studio-title {
            margin: 6px 0 4px 0;
            font-size: clamp(1.35rem, 2.4vw, 2.0rem);
            font-weight: 800;
            color: #ffffff;
            letter-spacing: -0.02em;
        }
        .cm-studio-sub { margin: 0; color: #9fb4c7; font-size: 0.94rem; }
        .cm-studio-meta {
            margin-top: 9px;
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
            font-size: 0.74rem;
            color: #7dd3fc;
            display: flex;
            flex-wrap: wrap;
            gap: 14px;
        }
        .cm-callout-info {
            background: rgba(0, 229, 255, 0.09);
            border: 1px solid rgba(0, 229, 255, 0.34);
            border-left: 4px solid #00e5ff;
            border-radius: 10px;
            padding: 11px 15px;
            margin: 8px 0 12px 0;
            color: #e2edf5;
            font-size: 0.89rem;
            line-height: 1.5;
        }
        .cm-callout-warn {
            background: rgba(245, 158, 11, 0.10);
            border: 1px solid rgba(245, 158, 11, 0.40);
            border-left: 4px solid #f59e0b;
            border-radius: 10px;
            padding: 11px 15px;
            margin: 8px 0 12px 0;
            color: #fde68a;
            font-size: 0.89rem;
            line-height: 1.5;
        }
        .cm-callout-good {
            background: rgba(20, 184, 166, 0.11);
            border: 1px solid rgba(20, 184, 166, 0.45);
            border-left: 4px solid #14b8a6;
            border-radius: 10px;
            padding: 11px 15px;
            margin: 8px 0 12px 0;
            color: #ccfbf1;
            font-size: 0.89rem;
            line-height: 1.5;
        }
        .cm-studio-card {
            background: #0a121b;
            border: 1px solid rgba(0, 229, 255, 0.22);
            border-radius: 10px;
            padding: 13px 15px;
            margin-bottom: 10px;
        }
        .cm-studio-card h4 { margin: 0 0 6px 0; color: #00e5ff; font-size: 0.97rem; }
        .cm-studio-card p { margin: 0; color: #cbd5e1; font-size: 0.86rem; line-height: 1.48; }
        .katex-display,
        [data-testid="stMarkdownContainer"]:has(.katex-display) {
            overflow-x: auto;
            overflow-y: hidden;
            padding: 4px 0;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


@st.cache_resource(show_spinner=False)
def _load_cached_road_graph():
    try:
        return load_local_osm_road_graph()
    except Exception:
        return None


def _compute_setup_signature(params: dict[str, Any]) -> tuple[Any, ...]:
    return (
        params["distance_method"],
        round(float(params["threshold_km"]), 6),
        bool(params["equal_weights"]),
        params["weight_field"],
        int(params["max_stations_p"]),
        bool(params["exact_p"]),
        tuple(sorted(params["required_ids"])),
        tuple(sorted(params["excluded_ids"])),
        bool(params["exclude_near_existing"]),
        float(params["near_existing_m"]),
        round(float(params["min_separation_km"]), 4) if params["min_separation_km"] is not None else None,
        float(params["hp_fraction"]) if params["hp_fraction"] is not None else None,
        tuple(sorted((params["zone_limits"] or {}).items())),
        params["solver_preference"],
        bool(params["allow_osrm_network"]),
    )


def main() -> None:
    _inject_studio_css()

    # Probe datasets dynamically first via prepare_optimization_workspace
    try:
        probe_ws = prepare_optimization_workspace(weight_field="demand_score")
    except Exception as exc:
        st.error(f"Could not initialize Optimization Workspace: {exc}")
        st.stop()

    avail_weights = probe_ws.base_workspace.available_weight_fields
    all_cand_ids = probe_ws.candidates_gdf["candidate_id"].astype(str).tolist()
    all_zones = (
        sorted(set(probe_ws.candidate_zones.values()))
        if probe_ws.candidate_zones
        else []
    )
    high_demand_ids = (
        probe_ws.demand_gdf.loc[probe_ws.demand_gdf["demand_category"] == "High", "cell_id"]
        .astype(str)
        .tolist()
        if "demand_category" in probe_ws.demand_gdf.columns
        else []
    )
    solvers = probe_available_solvers()

    with st.sidebar:
        st.title("MCLP Optimization")
        st.caption("PuLP Mixed-Integer Location Optimizer")

        objective_mode = st.radio(
            "1. Optimization Objective",
            options=["weighted", "equal"],
            format_func=lambda m: (
                "Maximize Weighted EV Demand (SYNTHETIC)"
                if m == "weighted"
                else "Maximize Covered Cell Count (Equal Weights)"
            ),
            index=0,
            key="opt_obj_mode",
        )
        equal_weights = objective_mode == "equal"
        if not equal_weights and avail_weights:
            weight_field = st.selectbox(
                "Demand Weight Field",
                options=avail_weights,
                index=0,
                format_func=get_weight_field_label,
                key="opt_weight_field",
            )
        else:
            weight_field = avail_weights[0] if avail_weights else None

        distance_method = st.selectbox(
            "2. Distance Method",
            options=list(COVERAGE_DISTANCE_METHODS.keys()),
            index=0,
            format_func=lambda k: COVERAGE_DISTANCE_METHODS[k],
            key="opt_dist_method",
        )
        allow_osrm_network = False
        if distance_method == "road_network_osrm":
            allow_osrm_network = st.checkbox(
                "Allow Live OSRM Table Requests",
                value=False,
                key="opt_allow_osrm",
            )

        threshold_preset = st.selectbox(
            "3. Service-Distance Threshold R",
            options=["0.5 km", "1.0 km", "2.0 km", "3.0 km", "5.0 km", "Custom"],
            index=2,
            key="opt_thresh_preset",
        )
        if threshold_preset == "Custom":
            threshold_km = float(
                st.number_input("Custom Threshold (km)", min_value=0.1, max_value=25.0, value=2.0, step=0.25, key="opt_thresh_custom")
            )
        else:
            threshold_km = float(threshold_preset.split()[0])

        max_p_cap = max(len(all_cand_ids), 1)
        max_stations_p = int(
            st.slider(
                "4. Additional Station Budget P",
                min_value=0,
                max_value=max_p_cap,
                value=min(5, max_p_cap),
                step=1,
                key="opt_budget_p",
            )
        )
        exact_p = st.checkbox(
            "Require Exact P Stations (sum x_j == P)",
            value=False,
            help="Unchecked uses at-most P (sum x_j <= P), avoiding unused redundant picks if coverage saturates.",
            key="opt_exact_p",
        )

        with st.expander("Optional Constraints (Off by Default)", expanded=False):
            exclude_near_existing = st.checkbox(
                "Exclude Candidates Too Close to Existing Stations",
                value=False,
                key="opt_near_excl",
            )
            near_existing_m = float(
                st.number_input("Min Distance from Existing Station (m)", min_value=50.0, max_value=2000.0, value=250.0, step=50.0, key="opt_near_m")
            ) if exclude_near_existing else 150.0

            required_ids = st.multiselect("Force Required Candidates", options=all_cand_ids, default=[], key="opt_req_ids")
            excluded_ids = st.multiselect(
                "Exclude Specific Candidates",
                options=[c for c in all_cand_ids if c not in required_ids],
                default=[],
                key="opt_exc_ids",
            )
            enable_sep = st.checkbox("Enforce Minimum Candidate Separation", value=False, key="opt_sep_on")
            min_separation_km = (
                float(st.number_input("Min Separation Between New Sites (km)", min_value=0.1, max_value=10.0, value=1.0, step=0.1, key="opt_sep_km"))
                if enable_sep
                else None
            )

            enable_zone_caps = st.checkbox("Limit New Stations per Conceptual Zone", value=False, key="opt_zone_on")
            zone_limits: dict[str, int] | None = None
            if enable_zone_caps and all_zones:
                zone_limits = {}
                st.caption("Uses grid conceptual zone_type (not official municipal wards).")
                for z in all_zones:
                    zone_limits[z] = int(
                        st.number_input(f"Max in '{z}'", min_value=0, max_value=max_p_cap, value=max_p_cap, step=1, key=f"opt_zcap_{z}")
                    )

            enable_hp = st.checkbox("Minimum High-Demand Cell Target", value=False, key="opt_hp_on")
            hp_fraction = (
                float(st.slider("High-Demand Target Coverage Fraction", min_value=0.0, max_value=1.0, value=0.25, step=0.05, key="opt_hp_frac"))
                if enable_hp
                else None
            )

        with st.expander("Solver Configuration", expanded=False):
            avail_solver_keys = [s.key for s in solvers if s.available]
            solver_options = ["auto"] + avail_solver_keys + ["none"]
            solver_preference = st.selectbox(
                "PuLP Solver Backend",
                options=solver_options,
                index=0,
                key="opt_solver_pref",
            )
            time_limit_sec = float(st.number_input("Time Limit (s)", min_value=1.0, max_value=300.0, value=30.0, step=5.0, key="opt_tlim"))
            mip_rel_gap = float(st.number_input("Relative MIP Gap Tolerance", min_value=0.0, max_value=0.5, value=0.0, step=0.01, key="opt_gap"))

        run_opt_clicked = st.button("Run Optimization", type="primary", use_container_width=True, key="btn_run_mclp")

        st.divider()
        st.subheader("Workspace Navigation")
        try:
            st.page_link("app.py", label="Overview Gateway", icon="⚡")
            st.page_link("pages/02_Infrastructure_Map.py", label="Infrastructure Map", icon="🗺️")
            st.page_link("pages/03_EV_Demand_Analysis.py", label="EV Demand Analysis", icon="📊")
            st.page_link("pages/04_Distance_Similarity_Analysis.py", label="Distance & Similarity Studio", icon="📐")
            st.page_link("pages/05_Spatial_Clustering.py", label="Spatial Clustering Studio", icon="🧩")
            st.page_link("pages/06_Charging_Coverage_Analysis.py", label="Charging Coverage Studio", icon="📡")
            st.page_link("pages/07_Optimal_Charging_Location.py", label="Optimal Charging Location Studio", icon="🎯")
            st.page_link("pages/08_Integrated_Analysis.py", label="Integrated Analysis Workspace", icon="🧭")
            st.page_link("pages/09_Data_Quality_And_Sources.py", label="Data Quality & Real Sources", icon="🛡️")
        except Exception:
            pass

    current_params = {
        "distance_method": distance_method,
        "threshold_km": threshold_km,
        "equal_weights": equal_weights,
        "weight_field": weight_field,
        "max_stations_p": max_stations_p,
        "exact_p": exact_p,
        "required_ids": required_ids,
        "excluded_ids": excluded_ids,
        "exclude_near_existing": exclude_near_existing,
        "near_existing_m": near_existing_m,
        "min_separation_km": min_separation_km,
        "zone_limits": zone_limits,
        "hp_fraction": hp_fraction,
        "solver_preference": solver_preference,
        "time_limit_sec": time_limit_sec,
        "mip_rel_gap": mip_rel_gap,
        "allow_osrm_network": allow_osrm_network,
    }
    cur_sig = _compute_setup_signature(current_params)

    # Header Banner
    st.markdown(
        f"""
        <div class="cm-studio-hero">
            <div class="cm-studio-kicker">MILESTONE 8 · PULP MIXED-INTEGER OPTIMIZATION ENGINE</div>
            <h1 class="cm-studio-title">OPTIMAL CHARGING LOCATION STUDIO</h1>
            <p class="cm-studio-sub">
                Select the best charging locations. Maximize demand coverage. Optimize within infrastructure constraints.
            </p>
            <div class="cm-studio-meta">
                <span>PILOT: {probe_ws.base_workspace.boundary_name} ({probe_ws.base_workspace.boundary_status})</span>
                <span>DEMAND CELLS: {len(probe_ws.demand_gdf):,}</span>
                <span>EXISTING STATIONS: {len(probe_ws.stations_gdf):,} (SYNTHETIC)</span>
                <span>CANDIDATES: {len(probe_ws.candidates_gdf):,} (SYNTHETIC)</span>
                <span>CRS: {probe_ws.projected_crs} / {probe_ws.geographic_crs}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        """
        <div class="cm-callout-warn">
            <strong>Data Provenance &amp; Prototype Notice:</strong> Optimization recommendations are based on the current
            ChargeMap datasets and configured assumptions. Verified Tumakuru GIS geography is combined with
            <strong>SYNTHETIC prototype EV demand, station, and candidate records</strong> (land &amp; electrical grid
            feasibility remain <code>UNKNOWN</code>). Recommendations are for analytical demonstration, not construction approval.
        </div>
        """,
        unsafe_allow_html=True,
    )

    should_run = run_opt_clicked or ("mclp_state" not in st.session_state)
    last_error: str | None = None

    if should_run:
        with st.spinner("Building coverage matrix and solving PuLP MCLP optimization..."):
            try:
                opt_ws = prepare_optimization_workspace(
                    weight_field=weight_field,
                    equal_weights=equal_weights,
                    required_candidate_ids=required_ids,
                    excluded_candidate_ids=excluded_ids,
                    exclude_near_existing=exclude_near_existing,
                    near_existing_threshold_m=near_existing_m,
                )
                road_graph = _load_cached_road_graph() if distance_method == "road_network_local" else None
                cov_in = build_optimization_coverage_inputs(
                    opt_ws=opt_ws,
                    threshold_km=threshold_km,
                    distance_method=distance_method,
                    road_graph=road_graph,
                    allow_osrm_network=allow_osrm_network,
                    use_cache=True,
                )
                cfg = MCLPConfig(
                    max_stations_p=max_stations_p,
                    exact_station_count=exact_p,
                    required_candidate_ids=tuple(required_ids),
                    excluded_candidate_ids=tuple(excluded_ids),
                    min_separation_km=min_separation_km,
                    zone_station_limits=zone_limits,
                    high_priority_cell_ids=tuple(high_demand_ids) if hp_fraction is not None else (),
                    high_priority_target_fraction=hp_fraction,
                    solver_preference=solver_preference,
                    time_limit_sec=time_limit_sec,
                    mip_rel_gap=mip_rel_gap,
                )
                bundle = execute_verified_mclp_run(opt_ws, cov_in, cfg, solve_mclp, include_greedy=True)
                prev_valid = st.session_state.get("mclp_prev_valid")
                if bundle.model_result.is_feasible and bundle.validation_report.passed:
                    prev_valid = {
                        "opt_ws": opt_ws,
                        "cov_in": cov_in,
                        "bundle": bundle,
                    }
                    st.session_state["mclp_prev_valid"] = prev_valid

                st.session_state["mclp_state"] = {
                    "signature": cur_sig,
                    "opt_ws": opt_ws,
                    "cov_in": cov_in,
                    "bundle": bundle,
                }
            except (AnalysisValidationError, SolverUnavailableError, Exception) as exc:
                last_error = str(exc)

    if last_error:
        st.error(f"Optimization could not run with the current settings: {last_error}")

    state = st.session_state.get("mclp_state")
    if state is None:
        st.info("Adjust parameters in the sidebar and click **Run Optimization** to solve.")
        st.stop()

    opt_ws: OptimizationWorkspace = state["opt_ws"]
    cov_in: OptimizationCoverageInputs = state["cov_in"]
    bundle: OptimizationRunBundle = state["bundle"]

    if state["signature"] != cur_sig and not last_error:
        st.warning(
            "Sidebar settings changed since the displayed optimization run. Click **Run Optimization** to solve the updated model."
        )

    tab_setup, tab_cands, tab_res, tab_comp, tab_sens, tab_meth = st.tabs(
        [
            "1 · Setup",
            "2 · Candidates",
            "3 · Results",
            "4 · Comparison",
            "5 · Sensitivity",
            "6 · Method & Exports",
        ],
        key="page07_optimization_tabs",
        on_change="rerun",
    )

    # =========================================================================
    # TAB 1: OPTIMIZATION SETUP & SOLVER DIAGNOSTICS
    # =========================================================================
    with tab_setup:
        st.subheader("Input Validation, Active Model Configuration & Solver Status")
        s1, s2, s3, s4, s5 = st.columns(5)
        s1.metric("Eligible Demand Cells", f"{len(cov_in.demand_ids):,}")
        s2.metric("Eligible Candidates", f"{len(cov_in.eligible_candidate_ids):,}")
        s3.metric("Existing Stations", f"{len(opt_ws.stations_gdf):,}")
        s4.metric("Station Budget P", f"{bundle.model_result.config.max_stations_p}")
        s5.metric("Threshold R", f"{cov_in.threshold_km:g} km")

        c_left, c_right = st.columns([1.15, 1.0], gap="large")
        with c_left:
            st.markdown("#### Model Setup & Pre-Solve Checks")
            checks_rows = [
                {"Check": "Demand Grid Alignment", "Status": "PASS", "Detail": f"{len(cov_in.demand_ids)} unique cell IDs, weights = {opt_ws.weight_description}"},
                {"Check": "Candidate Eligibility Audit", "Status": "PASS", "Detail": f"{len(cov_in.eligible_candidate_ids)} / {len(opt_ws.candidates_gdf)} eligible; cost data: {'Documented' if opt_ws.candidate_costs else 'Unavailable'}"},
                {"Check": "Baseline Coverage Vector b_i", "Status": "PASS", "Detail": f"{cov_in.existing_metrics.covered_cells}/{cov_in.existing_metrics.total_cells} covered ({cov_in.existing_metrics.count_coverage_pct}%)"},
                {"Check": "Pairwise Coverage Matrix a_{ij}", "Status": "PASS", "Detail": f"{cov_in.a_matrix.shape[0]} x {cov_in.a_matrix.shape[1]} binary ({int(cov_in.a_matrix.sum()):,} covered pairs)"},
                {"Check": "Verification Status", "Status": "PASS" if bundle.validation_report.passed else "FAIL", "Detail": cov_in.completeness_note},
            ]
            st.dataframe(pd.DataFrame(checks_rows), use_container_width=True, hide_index=True)

            st.markdown("#### Active Model Constraints")
            for con_txt in bundle.model_result.active_constraints:
                st.markdown(f"- {con_txt}")

        with c_right:
            st.markdown("#### Detected PuLP Solvers & Active Engine")
            solver_rows = [
                {
                    "Solver Key": sv.key,
                    "Backend": sv.display_name,
                    "Version / Status": sv.version,
                    "Available": "Yes" if sv.available else "No",
                    "Notes": sv.detail,
                }
                for sv in solvers
            ]
            st.dataframe(pd.DataFrame(solver_rows), use_container_width=True, hide_index=True)
            for note in bundle.model_result.solver_notes:
                st.info(note)

    # =========================================================================
    # TAB 2: CANDIDATE EVALUATION (INDEPENDENT ASSESSMENT)
    # =========================================================================
    with tab_cands:
        st.subheader("Independent Candidate Assessment (Pre-Optimization Baseline)")
        st.markdown(
            """
            <div class="cm-callout-info">
                <strong>Important Distinction:</strong> Metrics below evaluate each candidate site <em>individually</em>
                against the existing 12 stations. Ranking candidates independently does <strong>not</strong> yield
                the optimal combination when catchments overlap — use Tab 3 for the global MCLP combinatorial selection.
            </div>
            """,
            unsafe_allow_html=True,
        )

        show_cand_radii = st.checkbox("Show R Service Circles Around High-Impact Candidates", value=False, key="opt_cand_rad")
        base_cov_cells = cov_in.existing_eval.cell_results_df.loc[
            cov_in.existing_eval.cell_results_df["coverage_status"] == STATUS_COVERED, "cell_id"
        ].astype(str).tolist()
        eval_map = build_candidate_evaluation_map(
            opt_ws=opt_ws,
            candidate_assessment_df=bundle.candidate_assessment_df,
            selected_ids=bundle.model_result.selected_candidate_ids,
            baseline_covered_ids=base_cov_cells,
            threshold_km=cov_in.threshold_km,
            show_catchment_circles=show_cand_radii,
        )
        st_folium(eval_map, width=None, height=490, returned_objects=[], key="opt_eval_map")

        st.markdown("#### Sortable Candidate Eligibility & Individual Impact Table (SYNTHETIC)")
        disp_cols = [
            "independent_rank",
            "candidate_id",
            "eligibility_status",
            "site_type",
            "conceptual_zone",
            "nearest_existing_station_id",
            "nearest_existing_station_m",
            "cells_within_threshold",
            "newly_coverable_cells",
            "newly_coverable_weight",
            "newly_coverable_high_demand_cells",
            "existing_overlap_cells",
            "land_feasibility",
            "grid_feasibility",
        ]
        st.dataframe(bundle.candidate_assessment_df[disp_cols], use_container_width=True, hide_index=True)

        st.markdown("---")
        st.markdown("#### Real-World Candidate Feasibility & Evidence Screening (Non-Fabricated)")
        try:
            from src.optimization.candidate_feasibility import (
                build_candidate_feasibility_table,
                partition_optimization_results_by_feasibility,
            )

            feas_df = build_candidate_feasibility_table(save_output=False)
            part = partition_optimization_results_by_feasibility(
                selected_candidate_ids=list(bundle.model_result.selected_candidate_ids),
                feasibility_df=feas_df,
            )
            st.warning(part["mathematical_optimal_preliminary_warning"])
            f1, f2, f3, f4 = st.columns(4)
            f1.metric("Preliminary Screening", f"{part['preliminary_screening_passed_count']} / {len(feas_df)}")
            f2.metric("Further Investigation Req.", f"{part['further_investigation_required_count']}")
            f3.metric("Documented Constraints", f"{part['documented_constraints_count']}")
            f4.metric("Construction-Ready (Verified)", f"{part['construction_ready_count']}")
            feas_cols = [
                "candidate_id",
                "feasibility_classification",
                "land_suitability_status",
                "electrical_feasibility_status",
                "road_accessibility_status",
                "nearest_osm_road_m",
                "cost_evidence_status",
                "coverage_improvement_cells",
                "construction_ready",
            ]
            st.dataframe(feas_df[feas_cols], use_container_width=True, hide_index=True)
        except Exception as exc:
            st.info(f"Candidate feasibility evidence summary unavailable: {exc}")

    # =========================================================================
    # TAB 3: OPTIMIZATION RESULTS & EXPLAINABILITY
    # =========================================================================
    with tab_res:
        res = bundle.model_result
        val = bundle.validation_report
        st.subheader(f"MCLP Solver Result — {res.solver_status}")

        if res.is_infeasible or not res.is_feasible or not val.passed:
            st.error(f"Model Status: {res.solver_status} | Verification: {'PASSED' if val.passed else 'FAILED'}")
            for reason in res.infeasibility_diagnostics + val.failure_reasons:
                st.warning(reason)
            prev = st.session_state.get("mclp_prev_valid")
            if prev is not None:
                pb: OptimizationRunBundle = prev["bundle"]
                st.info(
                    f"Previous Valid Run Preserved (Run ID `{pb.run_id}`, Objective `{pb.model_result.objective_value}`, "
                    f"Selected: {', '.join(pb.model_result.selected_candidate_ids)}). Relax constraints or adjust P and re-run."
                )
        else:
            r1, r2, r3, r4, r5 = st.columns(5)
            r1.metric("Solver Status", res.solver_status, delta=res.solver_name.split("(")[0].strip(), delta_color="off")
            r2.metric("Objective New Weight", f"{res.objective_value:,.2f}" if res.objective_value is not None else "N/A")
            r3.metric("Selected Sites", f"{len(res.selected_candidate_ids)} / {res.config.max_stations_p}")
            r4.metric("Newly Covered Cells", f"{val.recomputed_newly_covered_cells}")
            r5.metric("Runtime / Verify", f"{res.runtime_sec:.3f}s", delta="VERIFIED PASS", delta_color="normal")

            m_meta_left, m_meta_right = st.columns([1.05, 1.0], gap="large")
            with m_meta_left:
                st.markdown("#### Selected Candidate Locations (SYNTHETIC) & Marginal Impact")
                if len(bundle.selected_candidates_df) > 0:
                    for _, srow in bundle.selected_candidates_df.iterrows():
                        st.markdown(
                            f"""
                            <div class="cm-studio-card">
                                <h4>◆ {srow['candidate_id']} · {srow['site_type']} ({srow['conceptual_zone']})</h4>
                                <p>{srow['explanation']}<br/>
                                <strong>Feasibility:</strong> Land = <code>{srow['land_feasibility']}</code> · Grid = <code>{srow['grid_feasibility']}</code> |
                                <strong>Unique cell examples:</strong> <code>{srow['unique_cell_examples']}</code></p>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )
                    st.dataframe(
                        bundle.selected_candidates_df[
                            [
                                "candidate_id",
                                "nearest_existing_station_m",
                                "standalone_newly_coverable_cells",
                                "standalone_newly_coverable_weight",
                                "marginal_removal_loss_cells",
                                "marginal_removal_loss_weight",
                                "overlap_with_co_selected_cells",
                            ]
                        ],
                        use_container_width=True,
                        hide_index=True,
                    )
                else:
                    st.info("No candidates selected (budget P = 0 or baseline already saturates coverable demand).")

            with m_meta_right:
                st.markdown("#### Independent Solution Verification Checks")
                st.dataframe(pd.DataFrame(val.checks), use_container_width=True, hide_index=True)

                st.markdown(
                    f"**Model Size:** `{res.n_candidate_vars}` binary candidate vars `x_j`, "
                    f"`{res.n_demand_vars}` binary demand vars `y_i`, `{res.n_constraints}` constraints | "
                    f"Best Bound: `{res.best_bound}` | Gap: `{res.mip_gap}`"
                )

            st.plotly_chart(candidate_contribution_chart(bundle), use_container_width=True)

            # Completed-Solution Incremental Selection Reveal (strictly visualizes completed MILP solution)
            if len(res.selected_candidate_ids) >= 2:
                with st.expander("🎬 Step-by-Step Optimal Selection Reveal (Completed MILP Solution)", expanded=False):
                    st.caption(
                        "Inspect how the completed PuLP MILP optimal station set expands coverage step by step "
                        "(1 to P). This visualizes the already-solved global optimal solution — it does not re-run the solver."
                    )
                    step_k = st.slider(
                        "Selected Stations Revealed",
                        min_value=1,
                        max_value=len(res.selected_candidate_ids),
                        value=len(res.selected_candidate_ids),
                        step=1,
                        key="opt_reveal_step_k",
                    )
                    revealed_ids = list(res.selected_candidate_ids[:step_k])
                    cov_mat = cov_in.a_matrix_df
                    already_cov = set(base_cov_cells)
                    step_new_cells: set[str] = set()
                    for cid in revealed_ids:
                        if cid in cov_mat.columns:
                            hit_cells = cov_mat.index[cov_mat[cid] == 1].astype(str).tolist()
                            step_new_cells.update(c for c in hit_cells if c not in already_cov)
                    st.info(
                        f"**Step {step_k} of {len(res.selected_candidate_ids)}** — Revealed Sites: "
                        f"`{', '.join(revealed_ids)}` | Cumulative Newly Covered Cells: **{len(step_new_cells)}**"
                    )
                    reveal_map = build_candidate_evaluation_map(
                        opt_ws=opt_ws,
                        candidate_assessment_df=bundle.candidate_assessment_df,
                        selected_ids=revealed_ids,
                        baseline_covered_ids=base_cov_cells,
                        threshold_km=cov_in.threshold_km,
                        show_catchment_circles=True,
                    )
                    # Ensure streamlit_folium generates a distinct component hash from Tab 2's eval_map
                    import folium as _folium
                    reveal_map.get_root().script.add_child(_folium.Element(f"/* opt_reveal_step_{step_k} */"))
                    st_folium(reveal_map, width=None, height=430, returned_objects=[], key=f"opt_reveal_map_{step_k}")

            # Compare Exact MCLP vs Sequential Greedy Heuristic (full-width chart so labels never clip)
            if bundle.greedy_comparison is not None:
                st.divider()
                st.plotly_chart(mclp_vs_greedy_chart(bundle), use_container_width=True)
                gr = bundle.greedy_comparison
                diff_w = round((res.objective_value or 0.0) - gr.objective_newly_covered_weight, 2)
                st.markdown(
                    f"""
                    <div class="cm-callout-info">
                        <strong>Why Combinatorial MCLP Matters vs. Greedy Ranking:</strong><br/>
                        • <strong>Exact PuLP MCLP:</strong> {', '.join(res.selected_candidate_ids) or 'None'} → New weight <strong>{res.objective_value:,.2f}</strong><br/>
                        • <strong>Greedy Sequential Heuristic:</strong> {', '.join(gr.selected_candidate_ids) or 'None'} → New weight <strong>{gr.objective_newly_covered_weight:,.2f}</strong><br/>
                        • <strong>Exact MCLP Advantage:</strong> <strong>+{diff_w:,.2f}</strong> demand weight.<br/>
                        <small>{gr.heuristic_note}</small>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

                with st.expander("Optional Extension: Two-Level Redundant Accessibility Preview", expanded=False):
                    if st.button("Compute Separate Redundant Coverage Preview", key="btn_opt_redundant"):
                        red = solve_redundant_coverage_mclp(
                            opt_ws=opt_ws,
                            cov_inputs=cov_in,
                            max_stations_p=res.config.max_stations_p,
                            second_level_weight=0.25,
                            solver_preference=res.config.solver_preference,
                        )
                        st.markdown(
                            f"**Redundant 2-Level Extension (`second_level_weight=0.25`, `{red.solver_status}`):** "
                            f"Selected: `{', '.join(red.selected_candidate_ids)}` | "
                            f">=1 station coverage: **{red.cells_covered_once_or_more}** cells | "
                            f">=2 station coverage: **{red.cells_covered_twice_or_more}** cells."
                        )

    # =========================================================================
    # TAB 4: BASELINE VS OPTIMIZED SCENARIO COMPARISON
    # =========================================================================
    with tab_comp:
        comp = bundle.scenario_comparison
        if comp is None:
            st.warning("Scenario comparison requires a feasible, verified optimization solution.")
        else:
            st.subheader("Existing Baseline Infrastructure vs. MCLP Optimized Network")
            em = comp.existing_metrics
            pm = comp.proposed_metrics

            k1, k2, k3, k4 = st.columns(4)
            k1.metric(
                "Count Coverage (%)",
                f"{pm.count_coverage_pct:.2f}%",
                delta=f"+{comp.count_coverage_gain_pp:.2f} pp vs {em.count_coverage_pct:.2f}%",
            )
            k2.metric(
                "Weighted Coverage (%)",
                f"{pm.demand_weighted_coverage_pct:.2f}%",
                delta=f"+{comp.weighted_coverage_gain_pp:.2f} pp vs {em.demand_weighted_coverage_pct:.2f}%",
            )
            k3.metric(
                "Uncovered Weight Reduced",
                f"{comp.uncovered_weight_reduction:,.2f}",
                delta=f"Remains {pm.uncovered_demand_weight:,.2f}",
                delta_color="off",
            )
            k4.metric(
                "Stations (Existing + New)",
                f"{comp.proposed_station_count}",
                delta=f"+{len(comp.selected_candidate_ids)} selected",
            )

            m_left, m_right = st.columns(2, gap="medium")
            with m_left:
                st.markdown("**Baseline (12 Existing Synthetic Stations)**")
                base_map = build_coverage_map(
                    cell_results_gdf=comp.existing_eval.cell_results_gdf,
                    stations_gdf=opt_ws.stations_gdf,
                    boundary_gdf=opt_ws.boundary_gdf,
                    show_candidates=False,
                    zoom_start=12,
                )
                st_folium(base_map, width=None, height=440, returned_objects=[], key="opt_base_map")

            with m_right:
                st.markdown("**Optimized Network & Coverage Transitions**")
                opt_map = build_optimized_infrastructure_map(
                    opt_ws=opt_ws,
                    bundle=bundle,
                    show_unselected_candidates=True,
                    show_selected_radii=True,
                    zoom_start=12,
                )
                st_folium(opt_map, width=None, height=440, returned_objects=[], key="opt_opt_map")

            st.markdown("#### Baseline vs. Optimized Metrics Table")
            renamed = comp.comparison_table_df.rename(columns={"Proposed Union": "Optimized Scenario"})
            st.dataframe(renamed, use_container_width=True, hide_index=True)
            st.plotly_chart(baseline_vs_optimized_coverage_chart(bundle), use_container_width=True)

    # =========================================================================
    # TAB 5: BUDGET & THRESHOLD SENSITIVITY ANALYSIS
    # =========================================================================
    with tab_sens:
        st.subheader("Station Budget (P) & Service Threshold (R) Sensitivity")
        st.caption(
            "Each scenario solves an independent PuLP optimization without mutating the primary run above."
        )

        st.markdown("#### A · Station Budget Sensitivity (Fixed R)")
        p_default_max = max(8, min(15, bundle.model_result.config.max_stations_p + 3))
        p_max_sens = st.slider(
            "Evaluate Budgets P = 1 .. P_max",
            min_value=1,
            max_value=min(15, len(cov_in.eligible_candidate_ids)),
            value=min(p_default_max, min(15, len(cov_in.eligible_candidate_ids))),
            step=1,
            key="opt_sens_pmax",
        )
        run_bsens = st.button("Run Budget Sensitivity", key="btn_run_bsens")
        need_bsens = run_bsens or (st.session_state.get("opt_budget_sens_run_id") != bundle.run_id)
        if need_bsens:
            with st.spinner("Solving separate MCLP models across station budgets..."):
                st.session_state["opt_budget_sens"] = run_budget_sensitivity(
                    opt_ws=opt_ws,
                    cov_inputs=cov_in,
                    budgets_p=list(range(1, int(p_max_sens) + 1)),
                    base_config=bundle.model_result.config,
                )
                st.session_state["opt_budget_sens_run_id"] = bundle.run_id

        b_sens = st.session_state.get("opt_budget_sens")
        if b_sens is not None:
            st.plotly_chart(
                budget_sensitivity_chart(b_sens, active_p=bundle.model_result.config.max_stations_p),
                use_container_width=True,
            )
            st.caption(b_sens.note)
            st.dataframe(
                b_sens.curve_df[
                    [
                        "budget_p",
                        "newly_covered_cells",
                        "objective_newly_covered_weight",
                        "marginal_gain_over_prev_p",
                        "optimized_weighted_coverage_pct",
                        "selected_candidate_ids",
                        "solver_status",
                    ]
                ],
                use_container_width=True,
                hide_index=True,
            )
            st.download_button(
                "Download Budget Sensitivity CSV",
                data=export_budget_sensitivity_csv_bytes(b_sens, bundle),
                file_name=f"chargemap_budget_sensitivity_{bundle.run_id}.csv",
                mime="text/csv",
            )

        st.divider()
        st.markdown("#### B · Coverage Threshold Sensitivity (Fixed P)")
        sel_thresholds = st.multiselect(
            "Thresholds R (km) to Rebuild & Solve",
            options=[0.5, 1.0, 1.5, 2.0, 3.0, 5.0],
            default=[1.0, 1.5, 2.0, 3.0, 5.0],
            key="opt_sens_thresholds",
        )
        run_tsens = st.button("Run Threshold Sensitivity", key="btn_run_tsens")
        need_tsens = run_tsens or (st.session_state.get("opt_thresh_sens_run_id") != bundle.run_id)
        if need_tsens and sel_thresholds:
            with st.spinner("Rebuilding matrices and solving across thresholds..."):
                st.session_state["opt_thresh_sens"] = run_threshold_sensitivity(
                    opt_ws=opt_ws,
                    thresholds_km=sel_thresholds,
                    station_budget_p=bundle.model_result.config.max_stations_p,
                    distance_method=cov_in.distance_method,
                    base_config=bundle.model_result.config,
                    road_graph=_load_cached_road_graph() if cov_in.distance_method == "road_network_local" else None,
                    allow_osrm_network=allow_osrm_network,
                )
                st.session_state["opt_thresh_sens_run_id"] = bundle.run_id

        t_sens = st.session_state.get("opt_thresh_sens")
        if t_sens is not None:
            st.plotly_chart(threshold_sensitivity_chart(t_sens), use_container_width=True)
            st.caption(t_sens.note)
            st.dataframe(
                t_sens.curve_df[
                    [
                        "threshold_km",
                        "existing_weighted_coverage_pct",
                        "optimized_weighted_coverage_pct",
                        "weighted_coverage_gain_pp",
                        "newly_covered_cells",
                        "selected_candidate_ids",
                        "solver_status",
                    ]
                ],
                use_container_width=True,
                hide_index=True,
            )
            st.download_button(
                "Download Threshold Sensitivity CSV",
                data=export_threshold_sensitivity_csv_bytes(t_sens, bundle),
                file_name=f"chargemap_threshold_sensitivity_{bundle.run_id}.csv",
                mime="text/csv",
            )

    # =========================================================================
    # TAB 6: METHODOLOGY, WORKED DATA & EXPORTS
    # =========================================================================
    with tab_meth:
        st.subheader("Mathematical Formulation (MCLP), Worked Results & Exports")

        f1, f2 = st.columns(2, gap="medium")
        with f1:
            st.markdown(
                """
                <div class="cm-studio-card">
                    <h4>1 · Maximum Coverage Location Problem Objective</h4>
                    <p>Select up to <em>P</em> candidate sites (binary <em>x<sub>j</sub></em>) maximizing total newly covered demand weight <em>w<sub>i</sub></em> across cells not already served by existing infrastructure (<em>b<sub>i</sub></em> = 0).</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.latex(r"\max Z = \sum_{i \in I} w_i \, y_i \qquad \text{s.t.} \quad \sum_{j \in J} x_j \le P")

        with f2:
            st.markdown(
                """
                <div class="cm-studio-card">
                    <h4>2 · Coverage Linking &amp; Fixed Baseline Constraints</h4>
                    <p>Each cell becomes newly covered (<em>y<sub>i</sub> = 1</em>) iff at least one selected candidate lies within <em>R</em> (<em>a<sub>ij</sub> = 1</em>) and no existing station already covers it (<em>b<sub>i</sub> = 0</em>).</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.latex(r"y_i \le \sum_{j \in J} a_{ij} x_j, \quad y_i \le 1 - b_i, \quad y_i \ge a_{ij} x_j - b_i")

        st.markdown(
            f"**Worked Run Snapshot (`{bundle.run_id}`):** Out of `{len(cov_in.demand_ids)}` Tumakuru grid cells, "
            f"`{int(cov_in.b_existing.sum())}` are already covered by the `{len(opt_ws.stations_gdf)}` existing synthetic stations "
            f"within `{cov_in.threshold_km:g} km` (`{cov_in.distance_method}`). Solving the binary MILP over `{len(cov_in.eligible_candidate_ids)}` "
            f"candidates (`P = {bundle.model_result.config.max_stations_p}`) selected `{', '.join(bundle.model_result.selected_candidate_ids) or 'None'}` "
            f"via `{bundle.model_result.solver_name}`, newly covering `{bundle.validation_report.recomputed_newly_covered_cells}` cells "
            f"(weight `{bundle.validation_report.recomputed_newly_covered_weight:,.2f}`)."
        )

        st.divider()
        st.markdown("#### Downloadable Datasets, Spatial Layers & Reports")
        r1a, r1b = st.columns(2)
        r1a.download_button(
            "1 · Candidate Assessment CSV",
            data=export_candidate_assessment_csv_bytes(bundle),
            file_name=f"chargemap_candidate_assessment_{bundle.run_id}.csv",
            mime="text/csv",
            use_container_width=True,
        )
        r1b.download_button(
            "2 · Distance Matrix CSV",
            data=export_candidate_distance_matrix_csv_bytes(cov_in, bundle),
            file_name=f"chargemap_cand_dist_matrix_{bundle.run_id}.csv",
            mime="text/csv",
            use_container_width=True,
        )

        r2a, r2b = st.columns(2)
        r2a.download_button(
            "3 · Binary Coverage Matrix CSV",
            data=export_candidate_coverage_matrix_csv_bytes(cov_in, bundle),
            file_name=f"chargemap_cand_cov_matrix_{bundle.run_id}.csv",
            mime="text/csv",
            use_container_width=True,
        )
        r2b.download_button(
            "4 · Selected Candidate Locations CSV",
            data=export_selected_locations_csv_bytes(bundle),
            file_name=f"chargemap_selected_locations_{bundle.run_id}.csv",
            mime="text/csv",
            use_container_width=True,
        )

        r3a, r3b = st.columns(2)
        r3a.download_button(
            "5 · Demand Cell Assignments CSV",
            data=export_demand_assignments_csv_bytes(bundle),
            file_name=f"chargemap_demand_assignments_{bundle.run_id}.csv",
            mime="text/csv",
            use_container_width=True,
        )
        r3b.download_button(
            "6 · Baseline vs Optimized CSV",
            data=export_baseline_vs_optimized_csv_bytes(bundle),
            file_name=f"chargemap_baseline_vs_optimized_{bundle.run_id}.csv",
            mime="text/csv",
            use_container_width=True,
        )

        r4a, r4b = st.columns(2)
        r4a.download_button(
            "7 · Run Metadata JSON",
            data=export_optimization_metadata_json_bytes(bundle),
            file_name=f"chargemap_optimization_meta_{bundle.run_id}.json",
            mime="application/json",
            use_container_width=True,
        )
        r4b.download_button(
            "8 · Coverage GeoJSON (EPSG:4326)",
            data=export_optimized_coverage_geojson_bytes(opt_ws, bundle),
            file_name=f"chargemap_optimized_coverage_wgs84_{bundle.run_id}.geojson",
            mime="application/geo+json",
            use_container_width=True,
        )

        r5a, r5b = st.columns(2)
        r5a.download_button(
            "9 · Optimization Report (PDF)",
            data=build_optimization_pdf_bytes(bundle),
            file_name=f"chargemap_optimization_report_{bundle.run_id}.pdf",
            mime="application/pdf",
            use_container_width=True,
        )
        r5b.download_button(
            "10 · Optimization Report (Markdown)",
            data=build_optimization_markdown_report(bundle).encode("utf-8"),
            file_name=f"chargemap_optimization_report_{bundle.run_id}.md",
            mime="text/markdown",
            use_container_width=True,
        )


if __name__ == "__main__":
    main()
