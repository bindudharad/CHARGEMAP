"""Charging Coverage Analysis Studio — ChargeMap Milestone 7 Analytical Workspace."""

from __future__ import annotations

import logging
from pathlib import Path
import sys
from typing import Any

import numpy as np
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.coverage import (
    CoverageWorkspace,
    analyze_coverage_gaps,
    compare_existing_vs_proposed,
    compute_candidate_marginal_impacts,
    compute_cluster_coverage_summary,
    compute_coverage_distance_matrix,
    compute_coverage_metrics,
    compute_coverage_sensitivity,
    compute_distance_band_summary,
    compute_geographical_area_coverage,
    compute_route_geometry,
    compute_station_assignment_summary,
    evaluate_coverage,
    export_candidate_impact_csv_bytes,
    export_coverage_cells_csv_bytes,
    export_coverage_geojson_bytes,
    export_coverage_summary_csv_bytes,
    export_scenario_comparison_csv_bytes,
    export_sensitivity_csv_bytes,
    export_station_assignments_csv_bytes,
    export_underserved_cells_csv_bytes,
    extract_valid_cluster_labels,
    load_coverage_workspace,
)
from src.analysis.coverage.coverage_data import build_coverage_workspace, get_weight_field_label
from src.analysis.coverage.coverage_distance_service import (
    COVERAGE_DISTANCE_METHODS,
    PAIR_AVAILABLE,
)
from src.data_acquisition.data_mode_service import (
    prepare_coverage_inputs_for_mode,
    render_mode_banner_st,
    render_sidebar_mode_switcher,
)
from src.data_quality.provenance_validation import MODE_SYNTHETIC_DEMO
from src.utils.constants import APP_NAME, CRS_GEOGRAPHIC, CRS_PROJECTED
from src.visualization.coverage_charts import (
    candidate_impact_ranking_chart,
    covered_vs_uncovered_comparison_chart,
    distance_band_bar_chart,
    nearest_distance_histogram_chart,
    scenario_comparison_bar_chart,
    sensitivity_curve_chart,
    station_assignment_bar_chart,
)
from src.visualization.coverage_map import (
    build_area_coverage_map,
    build_candidate_impact_map,
    build_coverage_map,
    build_scenario_transition_map,
)

logger = logging.getLogger(__name__)

st.set_page_config(
    page_title=f"Charging Coverage Analysis — {APP_NAME}",
    page_icon="📡",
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
        [data-testid="stSidebar"] * { color: #e2edf5; }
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
        [data-baseweb="select"] * {
            background-color: transparent !important;
            color: #f1f6fa !important;
        }
        [data-baseweb="select"] > div,
        [data-testid="stSidebar"] input,
        .stMain input {
            background-color: #0c1622 !important;
            color: #f1f6fa !important;
            border: 1px solid rgba(0, 229, 255, 0.28) !important;
        }
        [data-baseweb="select"] svg { fill: #7dd3fc !important; color: #7dd3fc !important; }
        [data-baseweb="tag"] {
            background-color: rgba(0, 229, 255, 0.18) !important;
            border: 1px solid rgba(0, 229, 255, 0.45) !important;
            color: #e0f7ff !important;
        }
        div[data-baseweb="popover"],
        div[data-baseweb="popover"] ul,
        div[data-baseweb="popover"] li {
            background-color: #0b131d !important;
            color: #f1f6fa !important;
        }
        .stTabs [data-baseweb="tab-list"] {
            gap: 8px;
            background: rgba(11, 19, 29, 0.9);
            padding: 6px;
            border-radius: 10px;
            border: 1px solid rgba(0, 229, 255, 0.18);
            flex-wrap: wrap;
        }
        .stTabs [data-baseweb="tab"] {
            color: #94a3b8 !important;
            background: transparent !important;
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
            font-size: 0.80rem;
            border-radius: 7px;
            padding: 8px 12px;
        }
        .stTabs [aria-selected="true"] {
            background: rgba(0, 229, 255, 0.15) !important;
            color: #00e5ff !important;
            border: 1px solid rgba(0, 229, 255, 0.45) !important;
        }
        .stTabs [data-baseweb="tab-list"] button[aria-hidden="true"],
        .stTabs button[kind="icon"] {
            background-color: #0c1622 !important;
            color: #00e5ff !important;
            border: 1px solid rgba(0, 229, 255, 0.25) !important;
        }
        .cm-dark-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 0.86rem;
            background: #09111a;
            border: 1px solid rgba(0, 229, 255, 0.24);
            border-radius: 8px;
            overflow: hidden;
        }
        .cm-dark-table th {
            background: #0c1824;
            color: #7dd3fc;
            text-align: left;
            padding: 9px 12px;
            border-bottom: 1px solid rgba(0, 229, 255, 0.24);
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
            font-size: 0.76rem;
            text-transform: uppercase;
        }
        .cm-dark-table td {
            color: #e2edf5;
            padding: 8px 12px;
            border-bottom: 1px solid rgba(0, 229, 255, 0.12);
        }
        div[data-testid="stMetric"] {
            background: linear-gradient(160deg, #0b141f, #070d15);
            border: 1px solid rgba(0, 229, 255, 0.24);
            border-radius: 10px;
            padding: 11px 13px;
        }
        [data-testid="stMetricLabel"] * {
            color: #7dd3fc !important;
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace !important;
            font-size: 0.70rem !important;
            text-transform: uppercase;
            letter-spacing: 0.05em;
        }
        [data-testid="stMetricValue"] * {
            color: #f8fafc !important;
            font-size: clamp(1.02rem, 1.55vw, 1.40rem) !important;
        }
        [data-testid="stMetricDelta"],
        [data-testid="stMetricDelta"] > div {
            color: #5eead4 !important;
            background: rgba(15, 118, 110, 0.28) !important;
            border: 1px solid rgba(20, 184, 166, 0.45);
            border-radius: 999px;
            padding: 2px 8px !important;
            font-size: 0.72rem !important;
        }
        [data-testid="stMetricDelta"] *,
        [data-testid="stMetricDelta"] svg {
            color: #5eead4 !important;
            fill: #5eead4 !important;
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
        .cm-studio-card {
            background: #0a121b;
            border: 1px solid rgba(0, 229, 255, 0.22);
            border-radius: 10px;
            padding: 14px 16px;
            margin-bottom: 10px;
        }
        .cm-studio-card h4 {
            margin: 0 0 6px 0;
            color: #00e5ff;
            font-size: 0.96rem;
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
        }
        .cm-studio-card p, .cm-studio-card li { color: #cbd5e1; font-size: 0.88rem; line-height: 1.55; }
        [data-testid="stExpander"] {
            background-color: #09111a !important;
            border: 1px solid rgba(0, 229, 255, 0.22) !important;
            border-radius: 10px !important;
        }
        [data-testid="stExpander"] summary * { color: #e0f7ff !important; }
        .stButton > button, .stDownloadButton > button {
            background: rgba(0, 229, 255, 0.12) !important;
            color: #e0f7ff !important;
            border: 1px solid rgba(0, 229, 255, 0.45) !important;
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
        }
        .stButton > button:hover, .stDownloadButton > button:hover {
            background: rgba(0, 229, 255, 0.24) !important;
            border-color: #00e5ff !important;
        }
        @media (max-width: 768px) {
            .cm-studio-hero { padding: 14px; }
            .cm-studio-meta { gap: 8px; font-size: 0.68rem; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


@st.cache_data(show_spinner=False)
def _load_cached_workspace(weight_field: str | None, data_mode: str = MODE_SYNTHETIC_DEMO) -> CoverageWorkspace:
    if data_mode == MODE_SYNTHETIC_DEMO or data_mode == "COMPARATIVE_EVALUATION":
        return load_coverage_workspace(weight_field=weight_field)
    inputs = prepare_coverage_inputs_for_mode(data_mode)
    w_resolved = weight_field if weight_field in inputs["demand_df"].columns else inputs["recommended_weight"]
    ws = build_coverage_workspace(
        grid_gdf=inputs["grid_gdf"],
        demand_df=inputs["demand_df"],
        stations_df=inputs["stations_df"],
        candidates_df=inputs["candidates_df"],
        boundary_gdf=inputs["boundary_gdf"],
        roads_gdf=inputs["roads_gdf"],
        weight_field=w_resolved,
        boundary_name="Tumkur City Corporation",
        boundary_status="VERIFIED_OFFICIAL_GIS",
        boundary_area_sqkm=64.1212,
    )
    ws.provenance_summary["ev_demand"] = (
        "WorldPop 2020 + OSM Road Accessibility (VERIFIED_REAL)"
        if data_mode == "VERIFIED_REAL_DATA"
        else "MODELLED_POTENTIAL_DEMAND_PROXY (WorldPop 2020 + OSM)"
    )
    ws.provenance_summary["existing_stations"] = "BEE Oct 2025 Public Snapshot (18 Tumkur CC sites; status listed_status_unknown)"
    ws.provenance_summary["candidate_locations"] = "NONE (Real verified municipal parcel candidates not fabricated)"
    return ws


def _parse_float_list(raw_text: str, default_vals: list[float]) -> tuple[list[float], str | None]:
    try:
        vals = [float(p.strip()) for p in raw_text.split(",") if p.strip()]
        if not vals:
            return default_vals, "Empty input; reverted to defaults."
        if any(not np.isfinite(v) or v <= 0.0 for v in vals):
            return default_vals, "All values must be finite positive numbers > 0; reverted to defaults."
        vals = sorted(set(vals))
        return vals, None
    except ValueError:
        return default_vals, "Could not parse comma-separated numbers; reverted to defaults."


def main() -> None:
    _inject_studio_css()

    with st.sidebar:
        cov_mode = render_sidebar_mode_switcher(st.sidebar, key="cov_data_mode", default_mode=MODE_SYNTHETIC_DEMO)
        st.divider()

    try:
        ws_init = _load_cached_workspace(None, cov_mode)
    except AnalysisValidationError as exc:
        st.error(f"Coverage workspace unavailable: {exc}")
        return
    except Exception as exc:
        logger.exception("Unexpected error loading coverage workspace")
        st.error(f"Could not initialize Coverage Analysis Studio: {exc}")
        return

    avail_weights = ws_init.available_weight_fields
    default_weight_idx = 0

    with st.sidebar:
        st.header("Coverage Controls")

        distance_method = st.selectbox(
            "1. Distance Measurement Method",
            options=list(COVERAGE_DISTANCE_METHODS.keys()),
            index=0,
            format_func=lambda k: COVERAGE_DISTANCE_METHODS[k],
            key="cov_distance_method",
        )

        allow_osrm_network = False
        if distance_method == "road_network_osrm":
            allow_osrm_network = st.checkbox(
                "Allow Live OSRM Table Requests",
                value=False,
                help="Disabled by default to prevent unintended network calls. Uses bounded batching & caching.",
                key="cov_allow_osrm",
            )

        threshold_preset = st.selectbox(
            "2. Coverage Threshold Preset",
            options=["0.5 km", "1.0 km", "2.0 km", "3.0 km", "5.0 km", "Custom"],
            index=2,
            key="cov_threshold_preset",
        )
        if threshold_preset == "Custom":
            threshold_km = float(
                st.number_input(
                    "Custom Threshold (km)",
                    min_value=0.05,
                    max_value=50.0,
                    value=2.0,
                    step=0.25,
                    key="cov_threshold_custom",
                )
            )
        else:
            threshold_km = float(threshold_preset.split()[0])

        st.caption(
            "Illustrative prototype threshold — configurable by the user; "
            "not an official Indian EV charging accessibility standard."
        )

        if avail_weights:
            weight_field: str | None = st.selectbox(
                "3. Demand Weighting Proxy (SYNTHETIC)",
                options=avail_weights,
                index=default_weight_idx,
                format_func=get_weight_field_label,
                key="cov_weight_field",
            )
        else:
            weight_field = None
            st.warning("No valid non-negative demand weight columns found; showing count coverage only.")

        run_clicked = st.button(
            "Run Coverage Analysis",
            type="primary",
            use_container_width=True,
            key="btn_run_coverage",
        )

        st.divider()
        st.subheader("Map Layers (Tab 1)")
        show_boundary = st.checkbox("Tumakuru Study Boundary", value=True, key="cov_lyr_bnd")
        show_covered = st.checkbox("Covered Demand Cells", value=True, key="cov_lyr_cov")
        show_uncovered = st.checkbox("Uncovered / Underserved Cells", value=True, key="cov_lyr_unc")
        show_stations = st.checkbox("Existing Stations (SYNTHETIC)", value=True, key="cov_lyr_stn")
        show_candidates = st.checkbox("Candidate Locations (SYNTHETIC)", value=False, key="cov_lyr_cand")
        show_buffers = st.checkbox("Straight-Line Service Buffers", value=False, key="cov_lyr_buf")
        show_roads = st.checkbox("OSM Road Network", value=False, key="cov_lyr_road")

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

    ws = _load_cached_workspace(weight_field, cov_mode)
    if cov_mode != MODE_SYNTHETIC_DEMO:
        render_mode_banner_st(st, cov_mode)
    n_cells = len(ws.demand_gdf)
    n_stations = len(ws.stations_gdf)
    n_candidates = len(ws.candidates_gdf) if ws.candidates_gdf is not None else 0

    # Header Banner
    st_badge = "SYNTHETIC" if cov_mode == MODE_SYNTHETIC_DEMO else "VERIFIED REAL BEE OCT 2025"
    cand_badge = "SYNTHETIC" if cov_mode == MODE_SYNTHETIC_DEMO else "REAL MODE — NONE FABRICATED"
    st.markdown(
        f"""
        <div class="cm-studio-hero">
            <div class="cm-studio-kicker">MILESTONE 7 · SPATIAL ACCESSIBILITY &amp; GAP STUDIO</div>
            <h1 class="cm-studio-title">CHARGING COVERAGE ANALYSIS</h1>
            <p class="cm-studio-sub">
                Measure accessibility. Identify underserved demand areas. Evaluate proposed infrastructure coverage.
            </p>
            <div class="cm-studio-meta">
                <span>PILOT: {ws.boundary_name}</span>
                <span>BOUNDARY: {ws.boundary_status} ({ws.boundary_area_sqkm or 0:.2f} km²)</span>
                <span>GRID: {n_cells:,} CELLS ({ws.grid_size_m} m · {ws.projected_crs})</span>
                <span>EXISTING STATIONS: {n_stations:,} ({st_badge})</span>
                <span>CANDIDATES: {n_candidates:,} ({cand_badge})</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if cov_mode == MODE_SYNTHETIC_DEMO:
        st.markdown(
            """
            <div class="cm-callout-warn">
                <strong>SYNTHETIC PROTOTYPE DATA NOTICE:</strong> While the Tumakuru municipal boundary and OpenStreetMap
                street geometries are real GIS references, all EV demand proxies, existing charging stations, and candidate
                locations are <strong>SYNTHETIC</strong> demonstration datasets. Proximity coverage indicates spatial distance
                accessibility only — it does <strong>not</strong> prove sufficient charger capacity, power availability, or live utilization.
            </div>
            """,
            unsafe_allow_html=True,
        )

    if ws.validation_notes:
        with st.expander("Data Validation & Representative-Point Notes", expanded=False):
            for note in ws.validation_notes:
                st.markdown(f"- {note}")

    # Compute baseline distance matrix & coverage evaluation
    # For OSRM, avoid firing automatically unless user explicitly enables network & clicks Run or switches
    try:
        with st.spinner("Computing spatial coverage metrics..."):
            dist_mat = compute_coverage_distance_matrix(
                origins_df=ws.demand_gdf,
                stations_df=ws.stations_gdf,
                method=distance_method,
                origin_id_col="cell_id",
                station_id_col="station_id",
                projected_crs=ws.projected_crs,
                dataset_fingerprint=ws.dataset_fingerprint,
                allow_osrm_network=allow_osrm_network,
            )
            stn_labels = dict(
                zip(ws.stations_gdf["station_id"].astype(str), ws.stations_gdf["station_name"].astype(str))
            )
            evaluation = evaluate_coverage(
                demand_gdf=ws.demand_gdf,
                stations_df=ws.stations_gdf,
                distance_matrix=dist_mat,
                threshold_km=threshold_km,
                weight_field=weight_field,
                station_labels=stn_labels,
            )
            metrics = compute_coverage_metrics(evaluation)
            stn_assignments = compute_station_assignment_summary(evaluation, ws.stations_gdf)
            area_cov = (
                compute_geographical_area_coverage(
                    boundary_gdf=ws.boundary_gdf,
                    stations_df_or_gdf=ws.stations_gdf,
                    radius_km=threshold_km,
                    projected_crs=ws.projected_crs,
                )
                if ws.boundary_gdf is not None
                else None
            )
    except AnalysisValidationError as exc:
        st.error(f"Coverage validation error: {exc}")
        return
    except Exception as exc:
        logger.exception("Coverage calculation error")
        st.error(f"Coverage calculation failed: {exc}")
        return

    if run_clicked:
        st.toast(
            f"Coverage updated: {dist_mat.method_label} @ R = {threshold_km:g} km",
            icon="📡",
        )

    if dist_mat.overall_status != "COMPLETE":
        st.markdown(
            f'<div class="cm-callout-warn"><strong>Distance Routing Status ({dist_mat.overall_status}):</strong> '
            f"{dist_mat.status_message}</div>",
            unsafe_allow_html=True,
        )

    tab_ov, tab_acc, tab_gap, tab_scen, tab_cand, tab_sens, tab_meth = st.tabs(
        [
            "1 · Overview",
            "2 · Accessibility",
            "3 · Gaps",
            "4 · Scenarios",
            "5 · Candidates",
            "6 · Sensitivity",
            "7 · Methodology",
        ],
        key="page06_charging_coverage_tabs",
        on_change="rerun",
    )

    # =========================================================================
    # TAB 1: COVERAGE OVERVIEW
    # =========================================================================
    with tab_ov:
        st.subheader(f"Baseline Coverage Overview — R = {threshold_km:g} km ({dist_mat.method_label})")

        r1 = st.columns(4)
        r1[0].metric("Eligible Cells", f"{metrics.total_cells:,}")
        r1[1].metric("Covered Cells", f"{metrics.covered_cells:,}")
        r1[2].metric("Uncovered Cells", f"{metrics.uncovered_cells:,}")
        r1[3].metric(
            "Count Coverage",
            f"{metrics.count_coverage_pct:.2f}%" if metrics.count_coverage_pct is not None else "Unavailable",
            delta="Partial" if metrics.is_partial_result else f"{metrics.covered_cells}/{metrics.evaluated_cells} cells",
        )

        r2 = st.columns(4)
        r2[0].metric(
            "Weighted Coverage",
            f"{metrics.demand_weighted_coverage_pct:.2f}%"
            if metrics.weighted_coverage_available and metrics.demand_weighted_coverage_pct is not None
            else "Unavailable",
            delta="SYNTHETIC proxy" if metrics.weighted_coverage_available else "No weights",
        )
        r2[1].metric(
            "Total Demand Weight",
            f"{metrics.total_demand_weight:,.1f}" if metrics.total_demand_weight is not None else "Unavailable",
        )
        r2[2].metric(
            "Covered Weight",
            f"{metrics.covered_demand_weight:,.1f}" if metrics.covered_demand_weight is not None else "Unavailable",
        )
        r2[3].metric(
            "Uncovered Weight",
            f"{metrics.uncovered_demand_weight:,.1f}" if metrics.uncovered_demand_weight is not None else "Unavailable",
            delta=f"{metrics.uncovered_demand_pct:.1f}% uncovered" if metrics.uncovered_demand_pct is not None else None,
        )

        r3 = st.columns(4)
        r3[0].metric(
            "Mean Nearest Dist",
            f"{metrics.mean_nearest_km:.3f} km" if metrics.mean_nearest_km is not None else "Unavailable",
        )
        r3[1].metric(
            "Median Nearest Dist",
            f"{metrics.median_nearest_km:.3f} km" if metrics.median_nearest_km is not None else "Unavailable",
        )
        r3[2].metric(
            "P90 / Max Nearest",
            f"{metrics.p90_nearest_km:.2f} / {metrics.max_nearest_km:.2f} km"
            if metrics.p90_nearest_km is not None and metrics.max_nearest_km is not None
            else "Unavailable",
        )
        r3[3].metric(
            "Area Coverage",
            f"{area_cov.area_coverage_pct:.2f}%"
            if area_cov is not None and area_cov.available and area_cov.area_coverage_pct is not None
            else "Unavailable",
            delta=f"Buffer ({ws.projected_crs})",
        )

        with st.expander("Method & Provenance Audit Metadata", expanded=False):
            meta_df = pd.DataFrame(
                [{"property": str(k), "value": str(v)} for k, v in metrics.metadata.items()]
            )
            st.dataframe(meta_df, use_container_width=True, hide_index=True)

        cov_map = build_coverage_map(
            cell_results_gdf=evaluation.cell_results_gdf,
            stations_gdf=ws.stations_gdf,
            boundary_gdf=ws.boundary_gdf,
            roads_gdf=ws.roads_gdf,
            candidates_gdf=ws.candidates_gdf,
            area_coverage=area_cov,
            station_assignments_df=stn_assignments,
            show_boundary=show_boundary,
            show_covered=show_covered,
            show_uncovered=show_uncovered,
            show_stations=show_stations,
            show_candidates=show_candidates,
            show_buffers=show_buffers,
            show_roads=show_roads,
        )
        st_folium(
            cov_map,
            key=f"cov_overview_map_{distance_method}_{threshold_km}_{show_buffers}_{show_candidates}_{show_roads}",
            use_container_width=True,
            height=480,
            returned_objects=[],
        )

        c_ov1, c_ov2 = st.columns(2, gap="medium")
        with c_ov1:
            st.plotly_chart(
                covered_vs_uncovered_comparison_chart(metrics),
                use_container_width=True,
                config={"displayModeBar": False},
            )
        with c_ov2:
            st.plotly_chart(
                nearest_distance_histogram_chart(evaluation),
                use_container_width=True,
                config={"displayModeBar": False},
            )

        # Geographical Area Coverage Section
        with st.expander("Geographical Area Coverage (Projected Circular Buffer Union)", expanded=False):
            if area_cov is not None and area_cov.available:
                st.markdown(f'<div class="cm-callout-info">{area_cov.disclaimer}</div>', unsafe_allow_html=True)
                ac1, ac2, ac3, ac4 = st.columns(4)
                ac1.metric("Study Area", f"{area_cov.study_area_sqkm:.2f} km²")
                ac2.metric("Buffer Union", f"{area_cov.covered_area_sqkm:.2f} km²")
                ac3.metric("Uncovered Land", f"{area_cov.uncovered_area_sqkm:.2f} km²")
                ac4.metric("Area Coverage", f"{area_cov.area_coverage_pct:.2f}%")
                area_map = build_area_coverage_map(area_cov, ws.boundary_gdf, ws.stations_gdf)
                st_folium(
                    area_map,
                    key=f"cov_area_map_{threshold_km}",
                    use_container_width=True,
                    height=390,
                    returned_objects=[],
                )
            else:
                st.info(area_cov.message if area_cov else "Study-area boundary unavailable for area coverage.")

        # Optional Cluster-Informed Coverage Analysis
        with st.expander("Cluster-Informed Coverage Breakdown (Optional Spatial Clustering Link)", expanded=False):
            clu_algo = st.selectbox(
                "Clustering Algorithm (from active Spatial Clustering session)",
                options=["K-Means", "DBSCAN", "K-Medoids (PAM)"],
                key="cov_cluster_algo",
            )
            cluster_info = extract_valid_cluster_labels(st.session_state, ws.demand_gdf, algorithm=clu_algo)
            if cluster_info.get("available"):
                st.caption(cluster_info["message"])
                clu_sum = compute_cluster_coverage_summary(evaluation, cluster_info)
                if clu_sum is not None:
                    st.dataframe(clu_sum, use_container_width=True, hide_index=True)
            else:
                st.info("Cluster-based coverage analysis is unavailable until a valid clustering run is generated.")

        st.markdown("#### Download Baseline Coverage Outputs")
        d1, d2, d3 = st.columns(3)
        d1.download_button(
            "Cell Coverage Results CSV",
            data=export_coverage_cells_csv_bytes(evaluation),
            file_name=f"chargemap_coverage_cells_{distance_method}_{threshold_km}km.csv",
            mime="text/csv",
            use_container_width=True,
        )
        d2.download_button(
            "Coverage Metrics & Metadata CSV",
            data=export_coverage_summary_csv_bytes(metrics),
            file_name=f"chargemap_coverage_summary_{distance_method}_{threshold_km}km.csv",
            mime="text/csv",
            use_container_width=True,
        )
        d3.download_button(
            "Coverage Polygons GeoJSON (EPSG:4326)",
            data=export_coverage_geojson_bytes(evaluation),
            file_name=f"chargemap_coverage_{distance_method}_{threshold_km}km.geojson",
            mime="application/geo+json",
            use_container_width=True,
        )

    # =========================================================================
    # TAB 2: ACCESSIBILITY EXPLORER
    # =========================================================================
    with tab_acc:
        st.subheader("Nearest-Station Accessibility & Distance Bands")

        band_raw = st.text_input(
            "Distance Band Upper Cutoffs (km, comma-separated, strictly increasing)",
            value="1.0, 2.0, 3.0, 5.0",
            key="cov_band_cutoffs",
        )
        cutoffs, band_warn = _parse_float_list(band_raw, [1.0, 2.0, 3.0, 5.0])
        if band_warn:
            st.warning(band_warn)

        band_df, cells_with_band_df = compute_distance_band_summary(evaluation, cutoffs_km=cutoffs)
        b_col1, b_col2 = st.columns(2, gap="medium")
        with b_col1:
            st.plotly_chart(
                distance_band_bar_chart(band_df, metric_mode="cells"),
                use_container_width=True,
                config={"displayModeBar": False},
            )
        with b_col2:
            st.plotly_chart(
                distance_band_bar_chart(band_df, metric_mode="weight"),
                use_container_width=True,
                config={"displayModeBar": False},
            )

        st.markdown("#### Non-Overlapping Distance Band Summary")
        st.dataframe(band_df, use_container_width=True, hide_index=True)

        st.divider()
        st.markdown("#### Interactive Cell & Nearest-Station Inspector")
        ic1, ic2 = st.columns([1.0, 1.3], gap="medium")
        with ic1:
            sel_cell_id = st.selectbox(
                "Inspect Demand Grid Cell",
                options=evaluation.cell_results_df["cell_id"].tolist(),
                index=0,
                key="cov_insp_cell",
            )
            c_row = cells_with_band_df[cells_with_band_df["cell_id"] == sel_cell_id].iloc[0]
            route_geom = None
            nearest_sid = str(c_row["nearest_station_id"])
            if distance_method in ("road_network_local", "road_network_osrm") and nearest_sid in ws.stations_gdf["station_id"].astype(str).values:
                s_row = ws.stations_gdf[ws.stations_gdf["station_id"].astype(str) == nearest_sid].iloc[0]
                route_geom = compute_route_geometry(
                    float(c_row["latitude"]),
                    float(c_row["longitude"]),
                    float(s_row["latitude"]),
                    float(s_row["longitude"]),
                    method=distance_method,
                    projected_crs=ws.projected_crs,
                    allow_osrm_network=allow_osrm_network,
                )

            dist_disp = f"{c_row['nearest_distance_km']:.3f} km" if pd.notna(c_row["nearest_distance_km"]) else str(c_row["coverage_status"])
            sec_disp = f"{c_row['second_nearest_station_id']} ({c_row['second_nearest_distance_km']:.3f} km)" if pd.notna(c_row["second_nearest_distance_km"]) else "N/A"
            st.markdown(
                f"""
                <div class="cm-studio-card">
                    <h4>Cell {sel_cell_id}</h4>
                    <p><strong>Status (R = {threshold_km:g} km):</strong> <code>{c_row['coverage_status']}</code> · Band: {c_row['distance_band']}</p>
                    <p><strong>Representative Point ({c_row['rep_point_method']}):</strong> ({c_row['latitude']:.6f}, {c_row['longitude']:.6f})</p>
                    <p><strong>Zone &amp; Demand (SYNTHETIC):</strong> {c_row['zone_type']} · Weight ({c_row['weight_field']}): {c_row['demand_weight']}</p>
                    <p><strong>Nearest Station (SYNTHETIC):</strong> {nearest_sid} · Distance: {dist_disp}</p>
                    <p><strong>2nd Nearest Station:</strong> {sec_disp} (Δ = {c_row['first_second_diff_km']} km)</p>
                    <p><strong>Stations within R:</strong> {int(c_row['covering_station_count'])} · Provenance: {c_row['data_provenance']}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if route_geom is not None:
                st.caption(f"Road route check: {route_geom.message}")

        with ic2:
            cell_map = build_coverage_map(
                cell_results_gdf=evaluation.cell_results_gdf,
                stations_gdf=ws.stations_gdf,
                boundary_gdf=ws.boundary_gdf,
                roads_gdf=ws.roads_gdf,
                station_assignments_df=stn_assignments,
                show_boundary=True,
                show_covered=True,
                show_uncovered=True,
                show_stations=True,
                show_roads=(distance_method in ("road_network_local", "road_network_osrm")),
                selected_cell_id=sel_cell_id,
                selected_station_id=nearest_sid if nearest_sid in ws.stations_gdf["station_id"].astype(str).values else None,
                route_geometry=route_geom,
                focus_lat=float(c_row["latitude"]),
                focus_lon=float(c_row["longitude"]),
                zoom_start=13,
            )
            st_folium(
                cell_map,
                key=f"cov_cell_insp_map_{sel_cell_id}_{distance_method}_{threshold_km}",
                use_container_width=True,
                height=390,
                returned_objects=[],
            )

        st.markdown("#### Nearest-Station Accessibility Ranking (All Demand Cells)")
        rank_cols = [
            "cell_id",
            "nearest_station_id",
            "nearest_distance_km",
            "second_nearest_station_id",
            "second_nearest_distance_km",
            "first_second_diff_km",
            "demand_weight",
            "coverage_status",
            "distance_band",
        ]
        st.dataframe(
            cells_with_band_df[rank_cols].sort_values("nearest_distance_km", ascending=True, na_position="last"),
            use_container_width=True,
            height=300,
            hide_index=True,
        )

        st.divider()
        st.markdown("#### Nearest-Station Spatial Demand Association (SYNTHETIC)")
        st.caption(
            "Estimated nearest-station spatial association only. Does NOT represent actual charging sessions, "
            "station utilization, charger capacity, or energy consumption."
        )
        st.plotly_chart(
            station_assignment_bar_chart(stn_assignments),
            use_container_width=True,
            config={"displayModeBar": False},
        )
        st.dataframe(stn_assignments, use_container_width=True, hide_index=True)
        st.download_button(
            "Download Station Spatial Assignments CSV",
            data=export_station_assignments_csv_bytes(stn_assignments),
            file_name=f"chargemap_station_assignments_{distance_method}_{threshold_km}km.csv",
            mime="text/csv",
        )

    # =========================================================================
    # TAB 3: COVERAGE GAPS
    # =========================================================================
    with tab_gap:
        st.subheader("Underserved Area Identification & Gap Prioritization")

        g_ctrl1, g_ctrl2, g_ctrl3, g_ctrl4 = st.columns(4)
        with g_ctrl1:
            gap_sort_by = st.selectbox(
                "Ranking Basis",
                options=[
                    "uncovered_demand_weight",
                    "nearest_distance_km",
                    "ev_demand_proxy",
                    "illustrative_priority_index",
                ],
                format_func=lambda k: {
                    "uncovered_demand_weight": "Uncovered Demand Weight",
                    "nearest_distance_km": "Nearest-Station Distance (km)",
                    "ev_demand_proxy": "EV Demand Proxy (SYNTHETIC)",
                    "illustrative_priority_index": "Illustrative Weighted Priority Index",
                }[k],
                key="cov_gap_sort",
            )
        with g_ctrl2:
            long_mult = float(
                st.slider("Long-Distance Multiplier (× R)", 1.1, 3.0, 1.5, 0.1, key="cov_gap_mult")
            )
        with g_ctrl3:
            w_dem_p = float(st.slider("Priority Weight: Demand", 0.0, 1.0, 0.6, 0.05, key="cov_gap_wdem"))
        with g_ctrl4:
            w_dst_p = float(st.slider("Priority Weight: Distance", 0.0, 1.0, 0.4, 0.05, key="cov_gap_wdst"))

        if (w_dem_p + w_dst_p) <= 0.0:
            w_dem_p, w_dst_p = 0.6, 0.4
            st.warning("Both priority weights were 0; reverted to 0.60 / 0.40.")

        gap_res = analyze_coverage_gaps(
            evaluation=evaluation,
            sort_by=gap_sort_by,
            long_distance_multiplier=long_mult,
            demand_priority_weight=w_dem_p,
            distance_priority_weight=w_dst_p,
        )

        gk1, gk2, gk3, gk4 = st.columns(4)
        gk1.metric("Uncovered Grid Cells", f"{gap_res.uncovered_count:,}")
        gk2.metric(
            "Uncovered % of Evaluated",
            f"{gap_res.uncovered_pct_of_evaluated:.2f}%" if gap_res.uncovered_pct_of_evaluated is not None else "Unavailable",
        )
        gk3.metric(
            "Uncovered Demand Weight",
            f"{gap_res.uncovered_demand_weight:,.1f}" if gap_res.uncovered_demand_weight is not None else "Unavailable",
        )
        gk4.metric("Long-Distance Cutoff", f"> {gap_res.long_distance_cutoff_km:.2f} km")

        st.markdown(f'<div class="cm-callout-info">{gap_res.priority_formula_note}</div>', unsafe_allow_html=True)

        if gap_res.uncovered_count == 0:
            st.success(f"All evaluated cells lie within R = {threshold_km:g} km under {dist_mat.method_label}.")
        else:
            gap_tbl_cols = [
                c
                for c in (
                    "gap_rank",
                    "cell_id",
                    "latitude",
                    "longitude",
                    "zone_type",
                    "ev_demand_proxy",
                    "demand_weight",
                    "nearest_station_id",
                    "nearest_distance_km",
                    "threshold_km",
                    "gap_classification",
                    "illustrative_priority_index",
                    "data_provenance",
                )
                if c in gap_res.uncovered_df.columns
            ]
            st.dataframe(gap_res.uncovered_df[gap_tbl_cols], use_container_width=True, height=320, hide_index=True)

            gc1, gc2 = st.columns([1.0, 1.4], gap="medium")
            with gc1:
                focus_gap_cell = st.selectbox(
                    "Focus Map on Underserved Cell",
                    options=gap_res.uncovered_df["cell_id"].tolist(),
                    index=0,
                    key="cov_gap_focus_cell",
                )
                g_row = gap_res.uncovered_df[gap_res.uncovered_df["cell_id"] == focus_gap_cell].iloc[0]
                st.markdown(
                    f"""
                    <div class="cm-studio-card">
                        <h4>Rank #{int(g_row['gap_rank'])} · {focus_gap_cell}</h4>
                        <p><strong>Classification:</strong> {g_row['gap_classification']}</p>
                        <p><strong>Coordinates:</strong> ({g_row['latitude']:.6f}, {g_row['longitude']:.6f})</p>
                        <p><strong>Nearest Station:</strong> {g_row['nearest_station_id']} ({g_row['nearest_distance_km']} km vs R = {threshold_km:g} km)</p>
                        <p><strong>Demand Weight ({ws.active_weight_field}):</strong> {g_row['demand_weight']}</p>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if gap_res.classification_counts:
                    st.markdown("**Gap Classification Breakdown:**")
                    st.dataframe(
                        pd.DataFrame(
                            [{"classification": k, "cells": v} for k, v in gap_res.classification_counts.items()]
                        ),
                        use_container_width=True,
                        hide_index=True,
                    )
            with gc2:
                gap_map = build_coverage_map(
                    cell_results_gdf=evaluation.cell_results_gdf,
                    stations_gdf=ws.stations_gdf,
                    boundary_gdf=ws.boundary_gdf,
                    candidates_gdf=ws.candidates_gdf,
                    show_boundary=True,
                    show_covered=False,
                    show_uncovered=True,
                    show_stations=True,
                    show_candidates=True,
                    selected_cell_id=focus_gap_cell,
                    focus_lat=float(g_row["latitude"]),
                    focus_lon=float(g_row["longitude"]),
                    zoom_start=13,
                )
                st_folium(
                    gap_map,
                    key=f"cov_gap_map_{focus_gap_cell}_{threshold_km}_{distance_method}",
                    use_container_width=True,
                    height=410,
                    returned_objects=[],
                )

            st.download_button(
                "Download Underserved Areas CSV",
                data=export_underserved_cells_csv_bytes(gap_res),
                file_name=f"chargemap_underserved_areas_{distance_method}_{threshold_km}km.csv",
                mime="text/csv",
            )

    # Compute candidate impacts once so Tabs 4 & 5 can reference them cleanly
    cand_impact = None
    if ws.candidates_gdf is not None and len(ws.candidates_gdf) > 0:
        cand_impact = compute_candidate_marginal_impacts(
            demand_gdf=ws.demand_gdf,
            existing_stations_df=ws.stations_gdf,
            candidates_df=ws.candidates_gdf,
            existing_eval=evaluation,
            threshold_km=threshold_km,
            distance_method=distance_method,
            weight_field=weight_field,
            projected_crs=ws.projected_crs,
            dataset_fingerprint=ws.dataset_fingerprint,
            allow_osrm_network=allow_osrm_network,
        )

    # =========================================================================
    # TAB 4: EXISTING VS PROPOSED
    # =========================================================================
    with tab_scen:
        st.subheader("Existing Infrastructure vs. Hypothetical Proposed Scenario")
        st.markdown(
            """
            <div class="cm-callout-info">
                Select hypothetical candidate charging locations to form <code>S_proposed = S_existing ∪ S_selected</code>.
                All metrics recompute on the union so overlapping stations never double-count demand cells.
                Selected candidates are hypothetical scenario inputs — not optimized, approved, or construction-ready sites.
            </div>
            """,
            unsafe_allow_html=True,
        )

        if ws.candidates_gdf is None or len(ws.candidates_gdf) == 0:
            st.warning("Candidate locations dataset is unavailable.")
        else:
            all_cand_ids = ws.candidates_gdf["candidate_id"].astype(str).tolist()
            cand_label_map = {
                str(r["candidate_id"]): f"{r['candidate_id']} · {r['site_type']} (Cell {r['associated_cell_id']})"
                for _, r in ws.candidates_gdf.iterrows()
            }

            sc_ctrl1, sc_ctrl2 = st.columns([1.0, 2.0])
            with sc_ctrl1:
                budget_opt = st.selectbox(
                    "Scenario Candidate Budget (Control Limit)",
                    options=[1, 2, 3, 5, 10, len(all_cand_ids)],
                    index=2,
                    format_func=lambda v: f"Up to {v} candidate(s)" if v < len(all_cand_ids) else f"All ({v})",
                    key="cov_scen_budget",
                )
            default_cands = (
                cand_impact.impact_df["candidate_id"].head(min(3, budget_opt)).tolist()
                if cand_impact is not None and len(cand_impact.impact_df) > 0
                else all_cand_ids[: min(3, budget_opt)]
            )
            if "cov_scen_selected_cands" not in st.session_state:
                st.session_state["cov_scen_selected_cands"] = default_cands

            with sc_ctrl2:
                selected_cands = st.multiselect(
                    "Select Hypothetical Candidate Locations (SYNTHETIC)",
                    options=all_cand_ids,
                    max_selections=int(budget_opt),
                    format_func=lambda cid: cand_label_map.get(cid, cid),
                    key="cov_scen_selected_cands",
                )

            try:
                scen_comp = compare_existing_vs_proposed(
                    demand_gdf=ws.demand_gdf,
                    existing_stations_df=ws.stations_gdf,
                    candidates_df=ws.candidates_gdf,
                    selected_candidate_ids=selected_cands,
                    distance_method=distance_method,
                    threshold_km=threshold_km,
                    weight_field=weight_field,
                    projected_crs=ws.projected_crs,
                    dataset_fingerprint=ws.dataset_fingerprint,
                    existing_distance_matrix=dist_mat,
                    allow_osrm_network=allow_osrm_network,
                    max_candidate_budget=int(budget_opt),
                )
            except AnalysisValidationError as exc:
                st.error(f"Scenario error: {exc}")
                scen_comp = None

            if scen_comp is not None:
                sk1, sk2, sk3, sk4, sk5 = st.columns(5)
                sk1.metric(
                    "Proposed Stations",
                    f"{scen_comp.proposed_station_count:,}",
                    delta=f"+{len(scen_comp.selected_candidate_ids)} candidate(s)",
                )
                sk2.metric(
                    "Newly Covered Cells",
                    f"{len(scen_comp.newly_covered_cell_ids):,}",
                    delta=f"{len(scen_comp.still_uncovered_cell_ids)} remain uncovered",
                )
                sk3.metric(
                    "Count Coverage Gain",
                    f"{scen_comp.proposed_metrics.count_coverage_pct:.2f}%"
                    if scen_comp.proposed_metrics.count_coverage_pct is not None
                    else "Unavailable",
                    delta=f"+{scen_comp.count_coverage_gain_pp:.2f} pp"
                    if scen_comp.count_coverage_gain_pp is not None
                    else None,
                )
                sk4.metric(
                    "Weighted Coverage Gain",
                    f"{scen_comp.proposed_metrics.demand_weighted_coverage_pct:.2f}%"
                    if scen_comp.proposed_metrics.demand_weighted_coverage_pct is not None
                    else "Unavailable",
                    delta=f"+{scen_comp.weighted_coverage_gain_pp:.2f} pp"
                    if scen_comp.weighted_coverage_gain_pp is not None
                    else None,
                )
                sk5.metric(
                    "Uncovered Weight Reduction",
                    f"{scen_comp.uncovered_weight_reduction:,.1f}"
                    if scen_comp.uncovered_weight_reduction is not None
                    else "Unavailable",
                )

                st.dataframe(scen_comp.comparison_table_df, use_container_width=True, hide_index=True)

                sc_v1, sc_v2 = st.columns([1.0, 1.3], gap="medium")
                with sc_v1:
                    st.plotly_chart(
                        scenario_comparison_bar_chart(scen_comp),
                        use_container_width=True,
                        config={"displayModeBar": False},
                    )
                with sc_v2:
                    map_view_mode = st.radio(
                        "Scenario Map View",
                        options=["Transition Highlight (Newly Covered)", "Side-by-Side (Existing vs Proposed)"],
                        horizontal=True,
                        key="cov_scen_map_mode",
                    )
                    if map_view_mode == "Transition Highlight (Newly Covered)":
                        t_map = build_scenario_transition_map(
                            transition_gdf=scen_comp.cell_transition_gdf,
                            existing_stations_gdf=ws.stations_gdf,
                            candidates_gdf=ws.candidates_gdf,
                            selected_candidate_ids=scen_comp.selected_candidate_ids,
                            boundary_gdf=ws.boundary_gdf,
                        )
                        st_folium(
                            t_map,
                            key=f"cov_trans_map_{'_'.join(selected_cands)}_{threshold_km}_{distance_method}",
                            use_container_width=True,
                            height=400,
                            returned_objects=[],
                        )

                if map_view_mode == "Side-by-Side (Existing vs Proposed)":
                    sm1, sm2 = st.columns(2, gap="medium")
                    with sm1:
                        st.caption("Map A — Existing Stations (SYNTHETIC)")
                        ex_map = build_coverage_map(
                            cell_results_gdf=scen_comp.existing_eval.cell_results_gdf,
                            stations_gdf=ws.stations_gdf,
                            boundary_gdf=ws.boundary_gdf,
                            show_boundary=True,
                            show_covered=True,
                            show_uncovered=True,
                            show_stations=True,
                        )
                        st_folium(
                            ex_map,
                            key=f"cov_sbs_ex_{threshold_km}_{distance_method}",
                            use_container_width=True,
                            height=380,
                            returned_objects=[],
                        )
                    with sm2:
                        st.caption("Map B — Proposed Union (Existing + Selected Candidates)")
                        pr_map = build_coverage_map(
                            cell_results_gdf=scen_comp.proposed_eval.cell_results_gdf,
                            stations_gdf=ws.stations_gdf,
                            candidates_gdf=ws.candidates_gdf,
                            selected_candidate_ids=scen_comp.selected_candidate_ids,
                            boundary_gdf=ws.boundary_gdf,
                            show_boundary=True,
                            show_covered=True,
                            show_uncovered=True,
                            show_stations=True,
                            show_candidates=False,
                        )
                        st_folium(
                            pr_map,
                            key=f"cov_sbs_pr_{'_'.join(selected_cands)}_{threshold_km}_{distance_method}",
                            use_container_width=True,
                            height=380,
                            returned_objects=[],
                        )

                st.download_button(
                    "Download Scenario Comparison CSV",
                    data=export_scenario_comparison_csv_bytes(scen_comp),
                    file_name=f"chargemap_scenario_comparison_{distance_method}_{threshold_km}km.csv",
                    mime="text/csv",
                )

    # =========================================================================
    # TAB 5: CANDIDATE IMPACT
    # =========================================================================
    with tab_cand:
        st.subheader("Individual Candidate Marginal Impact Analysis")
        if cand_impact is None or len(cand_impact.impact_df) == 0:
            st.warning("Candidate locations dataset is unavailable.")
        else:
            st.markdown(f'<div class="cm-callout-warn">{cand_impact.limitation_note}</div>', unsafe_allow_html=True)

            ci_c1, ci_c2 = st.columns([1.2, 1.0])
            with ci_c1:
                rank_basis = st.selectbox(
                    "Rank Candidates By",
                    options=[
                        "additional_covered_weight",
                        "newly_covered_cells",
                        "distance_to_nearest_existing_km",
                    ],
                    format_func=lambda k: {
                        "additional_covered_weight": "Additional Covered Demand Weight (SYNTHETIC)",
                        "newly_covered_cells": "Newly Covered Grid Cells",
                        "distance_to_nearest_existing_km": "Distance from Nearest Existing Station (km)",
                    }[k],
                    key="cov_cand_rank_basis",
                )
            with ci_c2:
                top_n_show = int(st.slider("Top Candidates in Chart", 5, min(40, len(ws.candidates_gdf)), min(15, len(ws.candidates_gdf)), 1, key="cov_cand_topn"))

            cand_ranked = compute_candidate_marginal_impacts(
                demand_gdf=ws.demand_gdf,
                existing_stations_df=ws.stations_gdf,
                candidates_df=ws.candidates_gdf,
                existing_eval=evaluation,
                threshold_km=threshold_km,
                distance_method=distance_method,
                weight_field=weight_field,
                projected_crs=ws.projected_crs,
                dataset_fingerprint=ws.dataset_fingerprint,
                allow_osrm_network=allow_osrm_network,
                sort_by=rank_basis,
            )

            cm1, cm2 = st.columns([1.05, 1.15], gap="medium")
            with cm1:
                st.plotly_chart(
                    candidate_impact_ranking_chart(cand_ranked, top_n=top_n_show),
                    use_container_width=True,
                    config={"displayModeBar": False},
                )
            with cm2:
                imp_map = build_candidate_impact_map(
                    cell_results_gdf=evaluation.cell_results_gdf,
                    stations_gdf=ws.stations_gdf,
                    impact_df=cand_ranked.impact_df,
                    boundary_gdf=ws.boundary_gdf,
                    top_highlight_n=5,
                )
                st_folium(
                    imp_map,
                    key=f"cov_cand_impact_map_{rank_basis}_{threshold_km}_{distance_method}",
                    use_container_width=True,
                    height=430,
                    returned_objects=[],
                )

            st.dataframe(cand_ranked.impact_df, use_container_width=True, height=320, hide_index=True)
            st.download_button(
                "Download Candidate Marginal Impact CSV",
                data=export_candidate_impact_csv_bytes(cand_ranked),
                file_name=f"chargemap_candidate_impact_{distance_method}_{threshold_km}km.csv",
                mime="text/csv",
            )

    # =========================================================================
    # TAB 6: SENSITIVITY ANALYSIS
    # =========================================================================
    with tab_sens:
        st.subheader("Coverage Sensitivity Across Distance Thresholds")

        sens_raw = st.text_input(
            "Thresholds to Evaluate (km, comma-separated)",
            value="0.5, 1.0, 2.0, 3.0, 5.0",
            key="cov_sens_radii",
        )
        sens_radii, sens_warn = _parse_float_list(sens_raw, [0.5, 1.0, 2.0, 3.0, 5.0])
        if sens_warn:
            st.warning(sens_warn)

        include_proposed_sens = st.checkbox(
            "Overlay Currently Selected Proposed Scenario (from Tab 4)",
            value=bool(st.session_state.get("cov_scen_selected_cands")),
            key="cov_sens_overlay_prop",
        )

        prop_stations_for_sens = None
        prop_mat_for_sens = None
        if include_proposed_sens and ws.candidates_gdf is not None and st.session_state.get("cov_scen_selected_cands"):
            try:
                tmp_comp = compare_existing_vs_proposed(
                    demand_gdf=ws.demand_gdf,
                    existing_stations_df=ws.stations_gdf,
                    candidates_df=ws.candidates_gdf,
                    selected_candidate_ids=st.session_state["cov_scen_selected_cands"],
                    distance_method=distance_method,
                    threshold_km=threshold_km,
                    weight_field=weight_field,
                    projected_crs=ws.projected_crs,
                    dataset_fingerprint=ws.dataset_fingerprint,
                    existing_distance_matrix=dist_mat,
                    allow_osrm_network=allow_osrm_network,
                )
                prop_stations_for_sens = tmp_comp.proposed_stations_df
                prop_mat_for_sens = compute_coverage_distance_matrix(
                    origins_df=ws.demand_gdf,
                    stations_df=prop_stations_for_sens,
                    method=distance_method,
                    origin_id_col="cell_id",
                    station_id_col="station_id",
                    projected_crs=ws.projected_crs,
                    dataset_fingerprint=f"{ws.dataset_fingerprint}_{','.join(tmp_comp.selected_candidate_ids)}",
                    allow_osrm_network=allow_osrm_network,
                )
            except AnalysisValidationError:
                prop_stations_for_sens = None
                prop_mat_for_sens = None

        sens_res = compute_coverage_sensitivity(
            demand_gdf=ws.demand_gdf,
            existing_stations_df=ws.stations_gdf,
            existing_distance_matrix=dist_mat,
            thresholds_km=sens_radii,
            weight_field=weight_field,
            proposed_stations_df=prop_stations_for_sens,
            proposed_distance_matrix=prop_mat_for_sens,
        )

        sc_p1, sc_p2 = st.columns(2, gap="medium")
        with sc_p1:
            st.plotly_chart(
                sensitivity_curve_chart(sens_res, metric_col="count_coverage_pct"),
                use_container_width=True,
                config={"displayModeBar": False},
            )
        with sc_p2:
            st.plotly_chart(
                sensitivity_curve_chart(sens_res, metric_col="demand_weighted_coverage_pct"),
                use_container_width=True,
                config={"displayModeBar": False},
            )

        st.dataframe(sens_res.curve_df, use_container_width=True, hide_index=True)
        st.markdown(
            """
            <div class="cm-callout-info">
                <strong>Sensitivity Interpretation:</strong> For a complete fixed distance matrix, coverage C(R) is
                monotonically non-decreasing as the threshold R increases. Demand-weighted coverage rises faster than
                count-based coverage when stations are located near higher-demand clusters, and slower when outer
                high-demand zones lie beyond the threshold. This curve illustrates threshold sensitivity — it is not
                an optimization output and does not imply that a larger radius proves adequate service.
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.download_button(
            "Download Sensitivity Curve CSV",
            data=export_sensitivity_csv_bytes(sens_res),
            file_name=f"chargemap_coverage_sensitivity_{distance_method}.csv",
            mime="text/csv",
        )

    # =========================================================================
    # TAB 7: METHODOLOGY
    # =========================================================================
    with tab_meth:
        st.subheader("Mathematical Foundations, CRS, Provenance & Limitations")

        m1, m2 = st.columns(2, gap="medium")
        with m1:
            st.markdown(
                """
                <div class="cm-studio-card">
                    <h4>1 · Nearest-Station &amp; Binary Coverage</h4>
                    <p>Each grid cell <i>i</i> is represented in projected <code>EPSG:32643</code> by its centroid when covered by the cell polygon, or by Shapely's guaranteed interior <code>representative_point()</code> for irregular clipped edge cells.</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.latex(r"D_i = \min_j \, d(p_i, s_j)")
            st.latex(r"c_i(R) = \begin{cases} 1 & D_i \le R \\ 0 & D_i > R \end{cases}")
            st.latex(r"C_{\text{count}} = \frac{\sum_i c_i}{N}\times 100")

        with m2:
            st.markdown(
                """
                <div class="cm-studio-card">
                    <h4>2 · Demand-Weighted &amp; Area Coverage</h4>
                    <p>Demand-weighted coverage weights each cell by its non-negative synthetic EV demand proxy <i>w<sub>i</sub></i>. Geographical area coverage unions projected circular buffers before intersecting the verified boundary to prevent double counting.</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.latex(r"C_{\text{weighted}} = \frac{\sum_i w_i c_i}{\sum_i w_i}\times 100")
            st.latex(r"W_{\text{uncov}} = \sum_i w_i(1 - c_i)")
            st.latex(r"C_{\text{area}} = \frac{\text{Area}(A \cap U_R)}{\text{Area}(A)}\times 100, \quad U_R = \bigcup_j B(s_j, R)")

        st.markdown("#### 3 · Data Provenance & Active Prototype Boundaries")
        prov_rows = [
            {"Component": "Study Boundary", "Source / Provenance": ws.provenance_summary["study_boundary"], "Status": "Real GIS Reference"},
            {"Component": "Road Network", "Source / Provenance": ws.provenance_summary["road_data"], "Status": "Real OSM Extract (local DiGraph + optional OSRM)"},
            {"Component": "Spatial Grid", "Source / Provenance": ws.provenance_summary["spatial_grid"], "Status": "Derived Metric Tessellation"},
            {"Component": "EV Demand Records", "Source / Provenance": ws.provenance_summary["ev_demand"], "Status": "SYNTHETIC Prototype Proxy (0–100 scale)"},
            {"Component": "Existing Stations", "Source / Provenance": ws.provenance_summary["existing_stations"], "Status": "SYNTHETIC Prototype Stations"},
            {"Component": "Candidate Sites", "Source / Provenance": ws.provenance_summary["candidate_locations"], "Status": "SYNTHETIC Hypothetical Candidates"},
        ]
        prov_html_rows = "".join(
            f"<tr><td>{r['Component']}</td><td>{r['Source / Provenance']}</td><td>{r['Status']}</td></tr>"
            for r in prov_rows
        )
        st.markdown(
            f'<table class="cm-dark-table"><thead><tr><th>Component</th><th>Source / Provenance</th><th>Status</th></tr></thead>'
            f"<tbody>{prov_html_rows}</tbody></table>",
            unsafe_allow_html=True,
        )

        st.markdown(
            """
            <div class="cm-callout-warn">
                <strong>Explicit Limitations:</strong>
                <ul>
                    <li>Proximity coverage measures spatial distance from a single interior representative point per cell — it does not prove every point in a cell has equal access.</li>
                    <li>Straight-line methods (Haversine, Euclidean) and circular buffers ignore street topology, one-way restrictions, and barriers.</li>
                    <li>Nearest-station assignments represent spatial proximity associations only — NOT actual charger capacity, queuing, power-grid feasibility, charging sessions, or traffic travel time.</li>
                    <li>Proposed scenarios and single-candidate rankings are exploratory demonstrations, not globally optimized or construction-approved recommendations.</li>
                </ul>
            </div>
            """,
            unsafe_allow_html=True,
        )


if __name__ == "__main__":
    main()
