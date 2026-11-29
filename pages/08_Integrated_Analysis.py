"""ChargeMap Integrated Intelligence Workspace — End-to-End Analytical Pipeline."""

from __future__ import annotations

import html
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
from src.analysis.coverage.coverage_distance_service import COVERAGE_DISTANCE_METHODS
from src.utils.constants import APP_NAME
from src.visualization.integrated_map import build_integrated_workflow_map
from src.visualization.workflow_charts import (
    integrated_coverage_improvement_chart,
    scenario_runs_comparison_chart,
    workflow_stage_runtime_chart,
)
from src.workflow import (
    STAGE_LABELS,
    STAGE_ORDER,
    STATUS_COMPLETED,
    STATUS_COMPLETED_WITH_WARNINGS,
    STATUS_NOT_STARTED,
    IntegratedWorkflowConfig,
    IntegratedWorkflowRun,
    build_all_workflow_exports,
    build_integrated_markdown_report,
    build_master_analysis_dataset,
    compare_workflow_runs,
    compute_config_fingerprint,
    detect_and_mark_stale_stages,
    list_saved_workflow_runs,
    run_integrated_workflow,
    run_selected_stage,
    save_workflow_run_artifacts,
    validate_workflow_config,
)

logger = logging.getLogger(__name__)

st.set_page_config(
    page_title=f"Integrated Analysis Workspace — {APP_NAME}",
    page_icon="🧭",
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
            border: 1px solid rgba(0, 229, 255, 0.28) !important;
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
            font-size: clamp(1.0rem, 1.5vw, 1.38rem) !important;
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
            font-size: clamp(1.30rem, 2.3vw, 1.95rem);
            font-weight: 800;
            color: #ffffff;
            letter-spacing: -0.02em;
        }
        .cm-studio-sub { margin: 0; color: #9fb4c7; font-size: 0.94rem; }
        .cm-studio-meta {
            margin-top: 9px;
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
            font-size: 0.73rem;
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
            font-size: 0.95rem;
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
        }
        .cm-studio-card p, .cm-studio-card li { color: #cbd5e1; font-size: 0.88rem; line-height: 1.55; }
        [data-testid="stExpander"] {
            background-color: #09111a !important;
            border: 1px solid rgba(0, 229, 255, 0.22) !important;
            border-radius: 10px !important;
        }
        [data-testid="stExpander"] details,
        [data-testid="stExpander"] details > summary,
        [data-testid="stExpander"] details[open] > summary,
        [data-testid="stExpander"] summary,
        [data-testid="stExpander"] summary:hover,
        [data-testid="stExpander"] summary:focus {
            background-color: #0c1724 !important;
            color: #e0f7ff !important;
        }
        [data-testid="stExpander"] summary * { color: #e0f7ff !important; }
        [data-testid="stExpander"] summary svg { fill: #7dd3fc !important; stroke: #7dd3fc !important; }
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
        .cm-dark-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 0.84rem;
            background: #09111a;
            border: 1px solid rgba(0, 229, 255, 0.24);
            border-radius: 8px;
            overflow: hidden;
        }
        .cm-dark-table th {
            background: #0c1824;
            color: #7dd3fc;
            text-align: left;
            padding: 8px 11px;
            border-bottom: 1px solid rgba(0, 229, 255, 0.24);
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
            font-size: 0.74rem;
            text-transform: uppercase;
        }
        .cm-dark-table td {
            color: #e2edf5;
            padding: 7px 11px;
            border-bottom: 1px solid rgba(0, 229, 255, 0.12);
            vertical-align: top;
        }
        .cm-dark-table-wrap {
            overflow-x: auto;
            border: 1px solid rgba(0, 229, 255, 0.24);
            border-radius: 8px;
            background: #09111a;
            margin-bottom: 10px;
        }
        .cm-dark-table-wrap .cm-dark-table {
            border: none;
            border-radius: 0;
        }
        @media (max-width: 768px) {
            .cm-studio-hero { padding: 14px; }
            .cm-studio-meta { gap: 8px; font-size: 0.68rem; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _render_dark_table(df: pd.DataFrame, max_height_px: int | None = None) -> None:
    """Render a compact summary DataFrame inside the dark cyber-cartography table theme."""
    if df is None or df.empty:
        st.info("No rows available.")
        return
    headers = "".join(f"<th>{html.escape(str(c))}</th>" for c in df.columns)
    body_rows = []
    for _, row in df.iterrows():
        cells = "".join(f"<td>{html.escape(str(row[c]))}</td>" for c in df.columns)
        body_rows.append(f"<tr>{cells}</tr>")
    style_attr = f' style="max-height:{int(max_height_px)}px; overflow-y:auto;"' if max_height_px else ""
    st.markdown(
        f'<div class="cm-dark-table-wrap"{style_attr}>'
        f'<table class="cm-dark-table"><thead><tr>{headers}</tr></thead>'
        f'<tbody>{"".join(body_rows)}</tbody></table></div>',
        unsafe_allow_html=True,
    )


@st.cache_data(show_spinner=False)
def _cached_master_probe() -> Any:
    return build_master_analysis_dataset()


def _init_placeholder_run(config: IntegratedWorkflowConfig, master: Any) -> IntegratedWorkflowRun:
    from src.workflow.workflow_models import StageExecutionMeta

    wf_id = "PENDING-EXECUTION"
    stage_meta = {
        s: StageExecutionMeta(stage_name=s, status=STATUS_NOT_STARTED, parent_workflow_run_id=wf_id)
        for s in STAGE_ORDER
    }
    stage_meta["data_validation"].status = STATUS_COMPLETED
    stage_meta["data_validation"].run_id = master.run_id
    stage_meta["data_validation"].output_fingerprint = master.dataset_fingerprint
    stage_meta["data_validation"].validation_passed = True
    return IntegratedWorkflowRun(
        workflow_run_id=wf_id,
        timestamp_utc="Not executed yet",
        config=config,
        config_fingerprint=compute_config_fingerprint(config),
        overall_status="READY (Click Run Full Workflow)",
        master_data=master,
        stage_meta=stage_meta,
    )


def main() -> None:
    _inject_studio_css()

    try:
        probe_master = _cached_master_probe()
    except AnalysisValidationError as exc:
        st.error(f"Master dataset could not be validated: {exc}")
        return
    except Exception as exc:
        logger.exception("Failed loading master dataset")
        st.error(f"Unexpected initialization error: {exc}")
        return

    avail_weights = probe_master.available_weight_fields
    avail_feats = probe_master.available_features
    max_cand = len(probe_master.candidates_gdf)

    with st.sidebar:
        st.header("Workflow Configuration")

        distance_method = st.selectbox(
            "1. Distance Method",
            options=list(COVERAGE_DISTANCE_METHODS.keys()),
            index=0,
            format_func=lambda k: COVERAGE_DISTANCE_METHODS[k],
            key="wf_distance_method",
        )
        allow_osrm = False
        if distance_method == "road_network_osrm":
            allow_osrm = st.checkbox("Allow Live OSRM Requests", value=False, key="wf_allow_osrm")

        threshold_km = float(
            st.number_input(
                "2. Coverage Threshold R (km)",
                min_value=0.1,
                max_value=25.0,
                value=2.0,
                step=0.25,
                help="Shared threshold across Coverage Analysis & MCLP Optimization. Illustrative assumption.",
                key="wf_threshold_km",
            )
        )

        equal_weights = st.checkbox("Use Equal Demand Weights (Count Mode)", value=False, key="wf_equal_weights")
        if equal_weights or not avail_weights:
            weight_field = None
        else:
            weight_field = st.selectbox(
                "3. Demand Weight Field (SYNTHETIC)",
                options=avail_weights,
                index=0,
                format_func=get_weight_field_label,
                key="wf_weight_field",
            )

        with st.expander("Similarity & Clustering Settings", expanded=False):
            sim_method = st.selectbox("Similarity Method", ["cosine", "pearson"], key="wf_sim_method")
            sim_scaling = st.selectbox("Similarity Scaling", ["none", "minmax", "zscore"], key="wf_sim_scaling")
            clu_algo = st.selectbox("Clustering Algorithm", ["K-Means", "DBSCAN", "K-Medoids (PAM)"], key="wf_clu_algo")
            clu_mode = st.selectbox("Clustering Mode", ["demand_profile", "geographical", "combined"], key="wf_clu_mode")
            clu_k = int(st.slider("Clusters K (K-Means / PAM)", 2, 10, 4, 1, key="wf_clu_k"))
            db_eps = float(st.number_input("DBSCAN eps", 0.05, 5000.0, 1.35 if clu_mode != "geographical" else 750.0, 0.1, key="wf_db_eps"))
            db_min = int(st.slider("DBSCAN min_samples", 2, 15, 5, 1, key="wf_db_min"))

        with st.expander("MCLP Optimization Settings", expanded=True):
            budget_p = int(st.slider("Station Budget P", 1, min(20, max_cand), min(5, max_cand), 1, key="wf_budget_p"))
            exact_p = st.checkbox("Require Exact P Stations", value=False, key="wf_exact_p")
            enable_sep = st.checkbox("Enforce Min Separation (km)", value=False, key="wf_sep_on")
            min_sep_km = float(st.number_input("Min Separation (km)", 0.2, 10.0, 1.0, 0.2, key="wf_sep_km")) if enable_sep else None

        cfg = IntegratedWorkflowConfig(
            weight_field=weight_field,
            equal_weights=equal_weights,
            distance_method=distance_method,
            allow_osrm_network=allow_osrm,
            coverage_threshold_km=threshold_km,
            similarity_method=sim_method,
            similarity_features=tuple(avail_feats[:5]),
            similarity_scaling=sim_scaling,
            clustering_algorithm=clu_algo,
            clustering_mode=clu_mode,
            clustering_features=tuple(avail_feats[:5]),
            clustering_k=clu_k,
            dbscan_eps=db_eps,
            dbscan_min_samples=db_min,
            dbscan_metric="euclidean",
            station_budget_p=budget_p,
            exact_station_count=exact_p,
            min_separation_km=min_sep_km,
        )

        st.divider()
        run_full_clicked = st.button("Run Full Workflow", type="primary", use_container_width=True, key="btn_wf_run_full")
        validate_clicked = st.button("Validate Master Data", use_container_width=True, key="btn_wf_validate")

        st.divider()
        st.subheader("Workspace Navigation")
        try:
            st.page_link("app.py", label="Analytical Home", icon="⚡")
            st.page_link("pages/02_Infrastructure_Map.py", label="Infrastructure Map", icon="🗺️")
            st.page_link("pages/03_EV_Demand_Analysis.py", label="EV Demand Analysis", icon="📊")
            st.page_link("pages/04_Distance_Similarity_Analysis.py", label="Distance & Similarity Studio", icon="📐")
            st.page_link("pages/05_Spatial_Clustering.py", label="Spatial Clustering Studio", icon="🧩")
            st.page_link("pages/06_Charging_Coverage_Analysis.py", label="Charging Coverage Studio", icon="📡")
            st.page_link("pages/07_Optimal_Charging_Location.py", label="Optimal Location Studio", icon="🎯")
            st.page_link("pages/08_Integrated_Analysis.py", label="Integrated Analysis Workspace", icon="🧭")
            st.page_link("pages/09_Data_Quality_And_Sources.py", label="Data Quality & Real Sources", icon="🛡️")
        except Exception:
            pass

    if "wf_run_history" not in st.session_state:
        st.session_state["wf_run_history"] = {}
    if "wf_active_run" not in st.session_state:
        st.session_state["wf_active_run"] = _init_placeholder_run(cfg, probe_master)

    if validate_clicked:
        try:
            fresh_master = build_master_analysis_dataset(weight_field=weight_field, equal_weights=equal_weights)
            st.session_state["wf_active_run"].master_data = fresh_master
            st.success(
                f"Master data validated: {len(fresh_master.grid_demand_gdf)} cells, "
                f"{len(fresh_master.stations_gdf)} stations, {len(fresh_master.candidates_gdf)} candidates "
                f"(fingerprint {fresh_master.dataset_fingerprint})."
            )
        except Exception as exc:
            st.error(f"Validation error: {exc}")

    if run_full_clicked:
        try:
            validate_workflow_config(cfg)
            prog = st.progress(0.0, text="Starting integrated ChargeMap workflow...")

            def _on_prog(stage_name: str, idx: int, total: int) -> None:
                prog.progress(idx / total, text=f"Executing {STAGE_LABELS.get(stage_name, stage_name)}...")

            wf_res = run_integrated_workflow(config=cfg, progress_callback=_on_prog)
            if wf_res.overall_status in (STATUS_COMPLETED, STATUS_COMPLETED_WITH_WARNINGS):
                save_workflow_run_artifacts(wf_res)
            st.session_state["wf_active_run"] = wf_res
            st.session_state["wf_run_history"][wf_res.workflow_run_id] = wf_res
            prog.empty()
            st.toast(f"Workflow {wf_res.workflow_run_id}: {wf_res.overall_status}", icon="🧭")
        except AnalysisValidationError as exc:
            st.error(f"Workflow blocked: {exc}")
        except Exception as exc:
            logger.exception("Workflow execution error")
            st.error(f"Workflow failed: {exc}")

    active_run: IntegratedWorkflowRun = st.session_state["wf_active_run"]
    if active_run.workflow_run_id != "PENDING-EXECUTION":
        stale_list = detect_and_mark_stale_stages(active_run, cfg)
    else:
        stale_list = []

    master = active_run.master_data or probe_master

    # Header
    st.markdown(
        f"""
        <div class="cm-studio-hero">
            <div class="cm-studio-kicker">MILESTONE 9 · END-TO-END DECISION SUPPORT PIPELINE</div>
            <h1 class="cm-studio-title">CHARGEMAP INTEGRATED INTELLIGENCE WORKSPACE</h1>
            <p class="cm-studio-sub">
                From geographical measurement to demand discovery, coverage evaluation and optimized charging infrastructure planning.
            </p>
            <div class="cm-studio-meta">
                <span>STUDY AREA: {master.study_area_name} ({master.study_area_sqkm or 0:.2f} km²)</span>
                <span>DATASET FP: {master.dataset_fingerprint}</span>
                <span>GRID / DEMAND: {len(master.grid_demand_gdf):,} CELLS</span>
                <span>STATIONS: {len(master.stations_gdf):,} (SYNTHETIC)</span>
                <span>CANDIDATES: {len(master.candidates_gdf):,} (SYNTHETIC)</span>
                <span>RUN ID: {active_run.workflow_run_id}</span>
                <span>STATUS: {active_run.overall_status}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        """
        <div class="cm-callout-warn">
            <strong>PROTOTYPE DISCLAIMER:</strong> ChargeMap is an analytical EV infrastructure planning prototype.
            EV demand, station and candidate datasets are <strong>synthetic</strong>. Recommendations depend on the selected
            distance, coverage, clustering and optimization assumptions and require real-world validation before implementation.
        </div>
        """,
        unsafe_allow_html=True,
    )

    if stale_list:
        st.warning(
            f"Configuration changed — downstream stage(s) marked STALE: {', '.join(stale_list)}. "
            "Click **Run Full Workflow** (or rerun downstream stages below) to refresh results."
        )

    t_pipe, t_insights, t_map, t_recs, t_comp, t_exp = st.tabs(
        [
            "1 · Pipeline & Config",
            "2 · Stage Insights",
            "3 · Integrated Map",
            "4 · Recommendations",
            "5 · Scenario Compare",
            "6 · Reports & Exports",
        ],
        key="page08_integrated_analysis_tabs",
        on_change="rerun",
    )

    # =========================================================================
    # TAB 1: PIPELINE & CONFIG
    # =========================================================================
    with t_pipe:
        st.subheader("End-to-End Pipeline Status & Cross-Stage Validation")

        stage_rows = []
        for s_key in STAGE_ORDER:
            meta = active_run.stage_meta.get(s_key)
            stage_rows.append(
                {
                    "Stage": STAGE_LABELS.get(s_key, s_key),
                    "Status": meta.status if meta else STATUS_NOT_STARTED,
                    "Stage Run ID": (meta.run_id or "—") if meta else "—",
                    "Runtime (s)": meta.runtime_sec if (meta and meta.runtime_sec is not None) else 0.0,
                    "Warnings": len(meta.warnings) if meta else 0,
                    "Validated": "Yes" if (meta and meta.validation_passed) else "No",
                }
            )
        _render_dark_table(pd.DataFrame(stage_rows))

        # Stage-level rerun control
        rc1, rc2, rc3 = st.columns([1.4, 1.0, 1.0])
        with rc1:
            sel_stage = st.selectbox(
                "Select Stage to Rerun",
                options=list(STAGE_ORDER),
                format_func=lambda s: STAGE_LABELS.get(s, s),
                key="wf_sel_stage_rerun",
            )
        with rc2:
            rerun_ds = st.checkbox("Also rerun downstream", value=True, key="wf_rerun_ds")
        with rc3:
            if st.button("Execute Selected Stage", use_container_width=True, key="btn_wf_run_stage"):
                if active_run.workflow_run_id == "PENDING-EXECUTION":
                    active_run = run_integrated_workflow(config=cfg)
                    if active_run.overall_status in (STATUS_COMPLETED, STATUS_COMPLETED_WITH_WARNINGS):
                        save_workflow_run_artifacts(active_run)
                else:
                    active_run = run_selected_stage(
                        active_run, sel_stage, config=cfg, rerun_downstream=rerun_ds
                    )
                    if active_run.overall_status in (STATUS_COMPLETED, STATUS_COMPLETED_WITH_WARNINGS):
                        save_workflow_run_artifacts(active_run)
                st.session_state["wf_active_run"] = active_run
                st.session_state["wf_run_history"][active_run.workflow_run_id] = active_run
                st.rerun()

        if active_run.workflow_run_id != "PENDING-EXECUTION":
            p_c1, p_c2 = st.columns(2, gap="medium")
            with p_c1:
                st.plotly_chart(
                    workflow_stage_runtime_chart(active_run),
                    use_container_width=True,
                    config={"displayModeBar": False},
                )
            with p_c2:
                if active_run.cross_validation is not None:
                    cv = active_run.cross_validation
                    st.markdown(
                        f"**Cross-Stage Consistency Checks (1–9):** "
                        f"`{'ALL PASSED' if cv.passed else 'FAILED'}`"
                    )
                    _render_dark_table(pd.DataFrame(cv.checks), max_height_px=300)

        with st.expander("Canonical Master Dataset Provenance & Active Configuration", expanded=False):
            prov_rows_html = "".join(
                f"<tr><td>{r['dataset']}</td><td>{r['provenance']}</td><td>{r['detail']}</td></tr>"
                for r in master.provenance_table
            )
            st.markdown(
                f'<table class="cm-dark-table"><thead><tr><th>Dataset</th><th>Provenance</th><th>Detail</th></tr></thead>'
                f"<tbody>{prov_rows_html}</tbody></table>",
                unsafe_allow_html=True,
            )
            st.json(cfg.to_dict())

    # =========================================================================
    # TAB 2: STAGE INSIGHTS
    # =========================================================================
    with t_insights:
        if active_run.workflow_run_id == "PENDING-EXECUTION":
            st.info("Click **Run Full Workflow** in the sidebar to execute all 5 analytical stages and populate connected insights.")
        else:
            d_res = active_run.distance_result
            s_res = active_run.similarity_result
            clu_res = active_run.clustering_result
            cov_res = active_run.coverage_result
            opt_res = active_run.optimization_result

            k_row = st.columns(4)
            k_row[0].metric(
                "Baseline Coverage",
                f"{cov_res.metrics.demand_weighted_coverage_pct:.2f}%"
                if cov_res and cov_res.metrics.demand_weighted_coverage_pct is not None
                else (f"{cov_res.metrics.count_coverage_pct:.2f}%" if cov_res else "Pending"),
                delta=f"{cov_res.metrics.covered_cells}/{cov_res.metrics.evaluated_cells} cells" if cov_res else None,
            )
            k_row[1].metric(
                "Optimized Coverage",
                f"{opt_res.recomputed_weighted_coverage_pct:.2f}%"
                if opt_res and opt_res.recomputed_weighted_coverage_pct is not None
                else (f"{opt_res.recomputed_count_coverage_pct:.2f}%" if opt_res else "Pending"),
                delta=f"+{opt_res.newly_covered_cells} cells" if opt_res else None,
            )
            k_row[2].metric(
                "Clusters Identified",
                f"{clu_res.n_clusters}" if clu_res else "Pending",
                delta=f"{clu_res.algorithm}" if clu_res else None,
            )
            k_row[3].metric(
                "MCLP Objective (Z)",
                f"{opt_res.objective_value:,.1f}" if opt_res and opt_res.objective_value is not None else "Pending",
                delta=f"{opt_res.solver_status}" if opt_res else None,
            )

            i1, i2 = st.columns(2, gap="medium")
            with i1:
                st.plotly_chart(
                    integrated_coverage_improvement_chart(active_run),
                    use_container_width=True,
                    config={"displayModeBar": False},
                )
            with i2:
                if cov_res and cov_res.cluster_coverage_df is not None:
                    st.markdown("#### Cluster-Informed Baseline Coverage")
                    _render_dark_table(cov_res.cluster_coverage_df, max_height_px=320)

            s_c1, s_c2 = st.columns(2, gap="medium")
            with s_c1:
                if d_res is not None:
                    st.markdown(f"#### Distance Analysis ({d_res.distance_method_label})")
                    st.caption(
                        f"Origin-station pairs: {d_res.demand_to_station_matrix.available_pairs:,} available | "
                        f"CRS: {d_res.crs_used} | Unit: {d_res.unit}"
                    )
                    _render_dark_table(d_res.nearest_station_df.head(8), max_height_px=260)
            with s_c2:
                if s_res is not None:
                    st.markdown(
                        f"#### Demand-Profile Similarity ({s_res.similarity_method.title()} vs. {s_res.reference_cell_id})"
                    )
                    st.caption(
                        "Profile similarity compares numerical demand indicators only and does not imply geographical proximity."
                    )
                    _render_dark_table(s_res.ranked_similar_df.head(8), max_height_px=260)

            if opt_res is not None and len(opt_res.run_bundle.selected_candidates_df) > 0:
                st.markdown("#### Selected MCLP Candidate Sites (SYNTHETIC)")
                _render_dark_table(opt_res.run_bundle.selected_candidates_df)

    # =========================================================================
    # TAB 3: INTEGRATED MAP
    # =========================================================================
    with t_map:
        st.subheader("Central Integrated Tumakuru GIS Map")
        mc1, mc2, mc3, mc4 = st.columns(4)
        with mc1:
            m_bnd = st.checkbox("Study Boundary", value=True, key="wf_map_bnd")
            m_dem = st.checkbox("Demand Heatmap Layer", value=False, key="wf_map_dem")
        with mc2:
            clu_ready = active_run.clustering_result is not None
            m_clu = st.checkbox("Spatial Clusters", value=False, disabled=not clu_ready, key="wf_map_clu")
            m_roads = st.checkbox("OSM Arterial Roads", value=False, key="wf_map_roads")
        with mc3:
            m_stn = st.checkbox("Existing Stations (SYNTHETIC)", value=True, key="wf_map_stn")
            m_cand = st.checkbox("Other Candidates (SYNTHETIC)", value=False, key="wf_map_cand")
        with mc4:
            opt_ready = active_run.optimization_result is not None
            m_opt = st.checkbox("MCLP Transitions & Selected", value=opt_ready, disabled=not opt_ready, key="wf_map_opt")
            m_cov = st.checkbox("Baseline Underserved Cells", value=not opt_ready, key="wf_map_cov")

        fc1, fc2 = st.columns(2)
        with fc1:
            focus_cell = st.selectbox(
                "Focus on Grid Cell (Optional)",
                options=["None"] + master.grid_demand_gdf["cell_id"].astype(str).tolist(),
                key="wf_map_foc_cell",
            )
        with fc2:
            focus_cand = st.selectbox(
                "Focus on Candidate Site (Optional)",
                options=["None"] + master.candidates_gdf["candidate_id"].astype(str).tolist(),
                key="wf_map_foc_cand",
            )

        int_map = build_integrated_workflow_map(
            active_run,
            show_boundary=m_bnd,
            show_demand=m_dem,
            show_clusters=m_clu,
            show_underserved=m_cov,
            show_opt_transitions=m_opt,
            show_stations=m_stn,
            show_candidates=m_cand,
            show_selected_candidates=m_opt,
            show_roads=m_roads,
            focus_cell_id=None if focus_cell == "None" else focus_cell,
            focus_candidate_id=None if focus_cand == "None" else focus_cand,
        )
        st_folium(
            int_map,
            key=f"wf_int_map_{active_run.workflow_run_id}_{m_clu}_{m_opt}_{m_dem}_{focus_cell}_{focus_cand}",
            use_container_width=True,
            height=500,
            returned_objects=[],
        )

    # =========================================================================
    # TAB 4: RECOMMENDATIONS & LINEAGE
    # =========================================================================
    with t_recs:
        st.subheader("Evidence-Based Recommendations & Candidate-to-Cell Lineage")
        if active_run.workflow_run_id == "PENDING-EXECUTION" or active_run.optimization_result is None:
            st.info("Run the integrated workflow to generate verified MCLP recommendations and cell traceability.")
        else:
            st.markdown(
                f'<div class="cm-callout-info">{active_run.recommendation_narrative}</div>',
                unsafe_allow_html=True,
            )
            if active_run.traceability_df is not None and len(active_run.traceability_df) > 0:
                st.markdown("#### Full Candidate → Demand Cell → Baseline Station Traceability")
                _render_dark_table(active_run.traceability_df, max_height_px=360)

    # =========================================================================
    # TAB 5: SCENARIO COMPARE & RUN HISTORY
    # =========================================================================
    with t_comp:
        st.subheader("Workflow Run History & Scenario Comparison")
        history_map: dict[str, IntegratedWorkflowRun] = st.session_state["wf_run_history"]
        if len(history_map) >= 2:
            run_ids = list(history_map.keys())
            sc_a, sc_b = st.columns(2)
            with sc_a:
                id_a = st.selectbox("Scenario A", options=run_ids, index=0, key="wf_cmp_a")
            with sc_b:
                id_b = st.selectbox("Scenario B", options=run_ids, index=len(run_ids) - 1, key="wf_cmp_b")

            comp = compare_workflow_runs(history_map[id_a], history_map[id_b])
            if not comp.methodology_compatible:
                st.warning("Methodology differences detected: " + " ".join(comp.compatibility_warnings))
            _render_dark_table(comp.comparison_df)
            st.plotly_chart(
                scenario_runs_comparison_chart(comp),
                use_container_width=True,
                config={"displayModeBar": False},
            )
        else:
            st.info("Run at least two workflow configurations (e.g. different P budgets or thresholds) in this session to compare scenarios side-by-side.")

        saved_disk = list_saved_workflow_runs()
        if saved_disk:
            st.markdown("#### Persisted Run Artifacts (`data/analysis_runs/`)")
            _render_dark_table(pd.DataFrame(saved_disk), max_height_px=260)

    # =========================================================================
    # TAB 6: REPORTS & EXPORTS
    # =========================================================================
    with t_exp:
        st.subheader("Unified Report & 17-Artifact Export Hub")
        if active_run.workflow_run_id == "PENDING-EXECUTION":
            st.info("Run the integrated workflow to unlock complete stage exports, GIS GeoJSON, PDF, HTML, and Markdown reports.")
        else:
            if active_run.artifact_dir:
                st.caption(f"Persisted run directory: `{active_run.artifact_dir}`")

            exports = build_all_workflow_exports(active_run)
            e_keys = sorted(exports.keys())
            cols = st.columns(2)
            for idx, fname in enumerate(e_keys):
                mime = (
                    "application/pdf"
                    if fname.endswith(".pdf")
                    else (
                        "application/geo+json"
                        if fname.endswith(".geojson")
                        else (
                            "application/json"
                            if fname.endswith(".json")
                            else ("text/html" if fname.endswith(".html") else "text/csv")
                        )
                    )
                )
                with cols[idx % 2]:
                    st.download_button(
                        label=fname,
                        data=exports[fname],
                        file_name=f"{active_run.workflow_run_id}_{fname}",
                        mime=mime,
                        use_container_width=True,
                        key=f"dl_{idx}_{fname}",
                    )

            with st.expander("Preview Integrated Markdown Report", expanded=False):
                st.markdown(build_integrated_markdown_report(active_run))


if __name__ == "__main__":
    main()
