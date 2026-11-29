"""Spatial Clustering Studio — Milestone 6 (K-Means, DBSCAN, PAM K-Medoids)."""

from __future__ import annotations

import json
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
from src.analysis.clustering.cluster_interpretation import summarize_and_interpret_clusters
from src.analysis.clustering.clustering_comparison import run_algorithm_comparison
from src.analysis.clustering.clustering_data import ClusteringDataset, load_clustering_dataset
from src.analysis.clustering.clustering_export import (
    build_assignment_dataframe,
    create_run_metadata,
    export_assignments_csv_bytes,
    export_cluster_geojson_bytes,
    export_cluster_summary_csv_bytes,
    export_metadata_json_bytes,
)
from src.analysis.clustering.clustering_preprocessing import prepare_clustering_inputs
from src.analysis.clustering.dbscan_service import compute_k_distance_curve
from src.analysis.clustering.kmeans_service import (
    compute_pca_projection,
    run_kmeans_k_diagnostics,
)
from src.analysis.clustering.kmedoids_service import run_kmedoids_k_diagnostics
from src.analysis.feature_preprocessing import FEATURE_LABELS
from src.utils.constants import APP_NAME, CRS_GEOGRAPHIC, CRS_PROJECTED
from src.visualization.clustering_charts import (
    cluster_distribution_chart,
    cluster_profile_heatmap,
    cluster_spatial_scatter,
    cross_algorithm_overlap_heatmap,
    dbscan_k_distance_chart,
    dbscan_noise_breakdown_chart,
    educational_medoid_vs_centroid_chart,
    kmeans_elbow_chart,
    kmeans_silhouette_chart,
    kmedoids_objective_chart,
    pca_projection_scatter,
)
from src.visualization.clustering_map import build_cluster_map

st.set_page_config(
    page_title=f"Spatial Clustering Studio — {APP_NAME}",
    page_icon="🧩",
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
            font-size: 0.81rem;
            border-radius: 7px;
            padding: 8px 13px;
        }
        .stTabs [aria-selected="true"] {
            background: rgba(0, 229, 255, 0.15) !important;
            color: #00e5ff !important;
            border: 1px solid rgba(0, 229, 255, 0.45) !important;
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
            font-size: 0.75rem;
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
            font-size: 0.9rem;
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
            font-size: 0.9rem;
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
            font-size: 0.98rem;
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
        .katex-display,
        [data-testid="stMarkdownContainer"]:has(.katex-display) {
            overflow-x: auto;
            overflow-y: hidden;
            padding: 4px 0;
        }
        @media (max-width: 768px) {
            .cm-studio-hero { padding: 14px 16px; }
            .stTabs [data-baseweb="tab"] { padding: 6px 9px; font-size: 0.74rem; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


@st.cache_data(show_spinner=False)
def _cached_clustering_dataset() -> ClusteringDataset:
    return load_clustering_dataset()


def _render_interpretations(summary_bundle: dict[str, Any]) -> None:
    st.markdown("#### Cluster Interpretations (Rule-Based on Original-Scale Statistics)")
    st.caption(summary_bundle["tier_thresholds"]["note"])
    for item in summary_bundle["interpretations"]:
        st.markdown(
            f"""
            <div class="cm-studio-card">
                <h4>{item['cluster_label']} · <span style="color:#5eead4;">{item['relative_tier']}</span></h4>
                <p>{item['statement']}</p>
            </div>
            """,
            unsafe_allow_html=True,
        )


def _execute_clustering_pipeline(ds: ClusteringDataset, cfg: dict[str, Any]) -> dict[str, Any]:
    """Execute full preprocessing, K-Means, DBSCAN, K-Medoids, diagnostics, and exports."""
    prep = prepare_clustering_inputs(
        merged_gdf=ds.merged_gdf,
        mode=cfg["mode"],
        selected_features=cfg["selected_features"],
        scaling_method=cfg["scaling_method"],
        missing_policy=cfg["missing_policy"],
        feature_weights=cfg["feature_weights"],
        combined_spatial_weight=cfg["combined_spatial_weight"],
        projected_crs=ds.projected_crs,
    )

    comp = run_algorithm_comparison(
        prepared=prep,
        kmeans_k=cfg["kmeans_k"],
        dbscan_eps=cfg["dbscan_eps"],
        dbscan_min_samples=cfg["dbscan_min_samples"],
        dbscan_metric=cfg["dbscan_metric"],
        kmedoids_k=cfg["kmedoids_k"],
        kmedoids_metric=cfg["kmedoids_metric"],
        kmedoids_init=cfg["kmedoids_init"],
        random_seed=cfg["random_seed"],
    )

    km_diag = run_kmeans_k_diagnostics(prep, k_min=2, k_max=10, random_seed=cfg["random_seed"])
    kmed_diag = run_kmedoids_k_diagnostics(
        prep,
        k_min=2,
        k_max=8,
        metric=cfg["kmedoids_metric"],
        init_method=cfg["kmedoids_init"],
        random_seed=cfg["random_seed"],
    )
    kdist_df = compute_k_distance_curve(
        prep, min_samples=cfg["dbscan_min_samples"], metric=cfg["dbscan_metric"]
    )
    pca_bundle = compute_pca_projection(prep, centroids_transformed=comp.kmeans_result.centroids_transformed)

    # Reproducible metadata & exports for all 3 algorithms
    meta_km = create_run_metadata(
        "K-Means",
        prep,
        comp.kmeans_result.parameters,
        comp.kmeans_eval,
        ds.dataset_fingerprint,
        ds.projected_crs,
        comp.kmeans_result.runtime_sec,
        random_seed=cfg["random_seed"],
        data_provenance=ds.data_provenance,
    )
    meta_db = create_run_metadata(
        "DBSCAN",
        prep,
        comp.dbscan_result.parameters,
        comp.dbscan_eval,
        ds.dataset_fingerprint,
        ds.projected_crs,
        comp.dbscan_result.runtime_sec,
        random_seed=None,
        data_provenance=ds.data_provenance,
    )
    meta_kmed = create_run_metadata(
        "K-Medoids (PAM)",
        prep,
        comp.kmedoids_result.parameters,
        comp.kmedoids_eval,
        ds.dataset_fingerprint,
        ds.projected_crs,
        comp.kmedoids_result.runtime_sec,
        random_seed=cfg["random_seed"],
        data_provenance=ds.data_provenance,
    )

    assign_km = build_assignment_dataframe(
        prep,
        comp.kmeans_result.labels,
        meta_km,
        distances_to_rep=comp.kmeans_result.distances_to_centroid,
        rep_distance_col="distance_to_centroid",
    )
    assign_db = build_assignment_dataframe(
        prep,
        comp.dbscan_result.labels,
        meta_db,
        point_roles=comp.dbscan_result.point_roles,
    )
    assign_kmed = build_assignment_dataframe(
        prep,
        comp.kmedoids_result.labels,
        meta_kmed,
        distances_to_rep=comp.kmedoids_result.distances_to_medoid,
        rep_distance_col="distance_to_medoid",
        medoid_cell_ids=comp.kmedoids_result.medoid_cell_ids,
    )

    return {
        "cfg": cfg,
        "cfg_signature": json.dumps(cfg, sort_keys=True),
        "prep": prep,
        "comp": comp,
        "km_diag": km_diag,
        "kmed_diag": kmed_diag,
        "kdist_df": kdist_df,
        "pca_bundle": pca_bundle,
        "meta": {"K-Means": meta_km, "DBSCAN": meta_db, "K-Medoids (PAM)": meta_kmed},
        "assignments": {"K-Means": assign_km, "DBSCAN": assign_db, "K-Medoids (PAM)": assign_kmed},
    }


def main() -> None:
    _inject_studio_css()

    try:
        ds = _cached_clustering_dataset()
    except AnalysisValidationError as exc:
        st.error(f"Clustering dataset unavailable: {exc}")
        return

    n_cells = len(ds.merged_gdf)
    n_stn = len(ds.stations_gdf) if ds.stations_gdf is not None else 0
    n_cand = len(ds.candidates_gdf) if ds.candidates_gdf is not None else 0
    avail_feats = ds.feature_report.available_features

    st.markdown(
        f"""
        <div class="cm-studio-hero">
            <div class="cm-studio-kicker">CHARGEMAP SPATIAL INTELLIGENCE · MILESTONE 6</div>
            <h1 class="cm-studio-title">SPATIAL CLUSTERING STUDIO</h1>
            <p class="cm-studio-sub">
                Discover geographical concentration. Group similar demand profiles. Compare spatial intelligence algorithms.
            </p>
            <div class="cm-studio-meta">
                <span>GRID CELLS: {n_cells:,} ({ds.grid_size_m} m · {ds.projected_crs})</span>
                <span>DEMAND FEATURES: {len(avail_feats)} DISCOVERED</span>
                <span>STATIONS: {n_stn} (SYNTHETIC) · CANDIDATES: {n_cand} (SYNTHETIC)</span>
                <span>FINGERPRINT: {ds.dataset_fingerprint}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.sidebar:
        st.header("Clustering Configuration")
        mode_choice = st.selectbox(
            "1. Clustering Mode",
            options=["demand_profile", "geographical", "combined"],
            index=0,
            format_func=lambda m: {
                "demand_profile": "Demand-Profile Clustering",
                "geographical": "Geographical Clustering (EPSG:32643)",
                "combined": "Combined Spatial-Demand (Weighted)",
            }[m],
            key="clu_mode",
        )

        if mode_choice in ("demand_profile", "combined"):
            selected_feats = st.multiselect(
                "2. Demand Features (from ev_demand.csv)",
                options=avail_feats,
                default=avail_feats[:5] if len(avail_feats) >= 5 else avail_feats,
                format_func=lambda f: FEATURE_LABELS.get(f, f),
                key="clu_feats",
            )
            scaling_choice = st.selectbox(
                "3. Feature Scaling",
                options=["standard", "minmax", "none"],
                index=0,
                format_func=lambda s: {
                    "standard": "StandardScaler (Z-Score)",
                    "minmax": "MinMaxScaler [0, 1]",
                    "none": "No Scaling (Raw Values)",
                }[s],
                key="clu_scaler",
            )
            missing_choice = st.selectbox(
                "Missing Data Policy",
                options=["exclude", "median_impute"],
                format_func=lambda k: "Exclude Incomplete Cells" if k == "exclude" else "Median Imputation",
                key="clu_missing",
            )

            feature_weights: dict[str, float] = {}
            with st.expander("Optional Feature Importance Weights", expanded=False):
                st.caption("Default is equal contribution. Weights are normalized to sum to 1.0.")
                for feat in selected_feats:
                    feature_weights[feat] = float(
                        st.slider(FEATURE_LABELS.get(feat, feat), 0.0, 2.0, 1.0, 0.25, key=f"w_{feat}")
                    )

            combined_sw = (
                float(st.slider("Spatial Weight vs Demand Weight", 0.05, 0.95, 0.35, 0.05, key="clu_sw"))
                if mode_choice == "combined"
                else 0.35
            )
        else:
            selected_feats = []
            scaling_choice = "none"
            missing_choice = "exclude"
            feature_weights = {}
            combined_sw = 1.0

        st.divider()
        st.subheader("Algorithm Parameters")
        random_seed = int(st.number_input("Random Seed", 0, 999_999, 42, 1, key="clu_seed"))

        kmeans_k = int(st.slider("K-Means Clusters (K)", 2, min(12, max(2, n_cells - 1)), 4, 1, key="km_k"))

        if mode_choice == "geographical":
            db_metric = st.selectbox("DBSCAN Metric", ["euclidean", "haversine"], key="db_metric_geo")
            if db_metric == "euclidean":
                db_eps = float(st.number_input("DBSCAN Epsilon (metres, EPSG:32643)", 50.0, 10000.0, 750.0, 50.0, key="db_eps_m"))
            else:
                db_eps = float(st.number_input("DBSCAN Epsilon (km, Haversine)", 0.05, 10.0, 0.75, 0.05, key="db_eps_km"))
        else:
            db_metric = st.selectbox("DBSCAN Metric", ["euclidean", "manhattan"], key="db_metric_feat")
            default_eps = 1.35 if scaling_choice == "standard" else (0.28 if scaling_choice == "minmax" else 18.0)
            db_eps = float(st.number_input("DBSCAN Epsilon (feature space)", 0.05, 200.0, default_eps, 0.1, key="db_eps_feat"))

        db_min_samples = int(st.slider("DBSCAN min_samples", 2, 20, 5, 1, key="db_ms"))

        kmed_k = int(st.slider("K-Medoids Clusters (K)", 2, min(10, max(2, n_cells - 1)), 4, 1, key="kmed_k"))
        kmed_metric = st.selectbox("K-Medoids Distance Metric", ["euclidean", "manhattan"], key="kmed_metric")
        kmed_init = st.selectbox("K-Medoids Initialization", ["build", "random"], key="kmed_init")

        st.divider()
        st.subheader("Map Overlays")
        show_extents = st.checkbox("Approximate Cluster Extents (Non-Official)", value=False, key="clu_extents")
        show_stations = st.checkbox("Existing Stations (SYNTHETIC)", value=True, key="clu_show_stn")
        show_candidates = st.checkbox("Candidate Sites (SYNTHETIC)", value=False, key="clu_show_cand")
        show_spokes = st.checkbox("Medoid-to-Cell Spokes (K-Medoids)", value=False, key="clu_spokes")

        run_clicked = st.button("Run Clustering Analysis", type="primary", use_container_width=True, key="btn_run_clustering")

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

    current_cfg: dict[str, Any] = {
        "mode": mode_choice,
        "selected_features": list(selected_feats),
        "scaling_method": scaling_choice,
        "missing_policy": missing_choice,
        "feature_weights": feature_weights,
        "combined_spatial_weight": combined_sw,
        "random_seed": random_seed,
        "kmeans_k": kmeans_k,
        "dbscan_metric": db_metric,
        "dbscan_eps": db_eps,
        "dbscan_min_samples": db_min_samples,
        "kmedoids_k": kmed_k,
        "kmedoids_metric": kmed_metric,
        "kmedoids_init": kmed_init,
    }
    current_sig = json.dumps(current_cfg, sort_keys=True)

    if "clustering_run_state" not in st.session_state:
        try:
            st.session_state["clustering_run_state"] = _execute_clustering_pipeline(ds, current_cfg)
            st.session_state["clustering_error"] = None
        except AnalysisValidationError as exc:
            st.session_state["clustering_run_state"] = None
            st.session_state["clustering_error"] = str(exc)
    elif run_clicked:
        with st.spinner("Executing K-Means, DBSCAN, and PAM K-Medoids on Tumakuru grid..."):
            try:
                st.session_state["clustering_run_state"] = _execute_clustering_pipeline(ds, current_cfg)
                st.session_state["clustering_error"] = None
            except AnalysisValidationError as exc:
                st.session_state["clustering_error"] = str(exc)

    if st.session_state.get("clustering_error"):
        st.error(f"Clustering validation issue: {st.session_state['clustering_error']}")

    run_state = st.session_state.get("clustering_run_state")
    if run_state is None:
        st.warning("Configure valid clustering features/parameters in the sidebar and click **Run Clustering Analysis**.")
        return

    prep = run_state["prep"]
    comp = run_state["comp"]
    active_meta_km = run_state["meta"]["K-Means"]

    if run_state["cfg_signature"] != current_sig:
        st.markdown(
            f"""
            <div class="cm-callout-warn">
                <strong>Parameters Modified:</strong> Displayed results reflect Run ID <code>{active_meta_km['run_id']}</code>
                (Mode: <code>{prep.mode}</code>). Click <strong>Run Clustering Analysis</strong> in the sidebar to recompute with your updated controls.
            </div>
            """,
            unsafe_allow_html=True,
        )

    if prep.scale_warning:
        st.markdown(f'<div class="cm-callout-warn">{prep.scale_warning}</div>', unsafe_allow_html=True)

    # Feature Discovery & Preprocessing Audit Strip
    with st.expander("Feature Discovery, Preprocessing & Run Metadata", expanded=False):
        fc1, fc2 = st.columns(2)
        with fc1:
            st.markdown("**Discovered Numerical Demand Features:**")
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "feature": c,
                            "label": FEATURE_LABELS.get(c, c),
                            "min": ds.feature_report.feature_ranges[c][0],
                            "max": ds.feature_report.feature_ranges[c][1],
                            "missing": ds.feature_report.missing_counts[c],
                        }
                        for c in avail_feats
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )
        with fc2:
            st.markdown("**Excluded Metadata / Coordinate Columns & Run Audit:**")
            st.dataframe(pd.DataFrame(ds.feature_report.excluded_columns), use_container_width=True, hide_index=True)
            st.caption(
                f"Active Mode: `{prep.mode}` | Scaling: `{prep.scaling_method}` | "
                f"Missing Policy: `{prep.missing_policy}` (Removed: {prep.removed_count}, Imputed: {len(prep.imputed_records)})"
            )

    tab_km, tab_db, tab_kmed, tab_comp, tab_exp, tab_lab = st.tabs(
        [
            "1 · K-Means Studio",
            "2 · DBSCAN Studio",
            "3 · K-Medoids (PAM)",
            "4 · Algorithm Comparison",
            "5 · Inspector & Exports",
            "6 · Method Lab",
        ],
        key="page05_spatial_clustering_tabs",
        on_change="rerun",
    )

    # Helper to attach cluster columns to eligible_gdf for mapping
    def _clustered_gdf(assign_df: pd.DataFrame):
        return prep.eligible_gdf.merge(
            assign_df[["cell_id", "cluster_id", "cluster_label"]], on="cell_id", how="left"
        )

    # =========================================================================
    # TAB 1: K-MEANS STUDIO
    # =========================================================================
    with tab_km:
        km_res = comp.kmeans_result
        km_eval = comp.kmeans_eval
        km_assign = run_state["assignments"]["K-Means"]

        st.subheader(f"K-Means Clustering ({prep.mode.replace('_', ' ').title()} · K = {km_res.k})")
        mk1, mk2, mk3, mk4, mk5 = st.columns(5)
        mk1.metric("Clusters (K)", f"{km_res.k}")
        if km_res.inertia >= 1_000_000:
            mk2.metric("Inertia (SSE)", f"{km_res.inertia / 1_000_000:,.2f}M", delta=f"{km_res.inertia:,.0f} exact", delta_color="off")
        else:
            mk2.metric("Inertia (SSE)", f"{km_res.inertia:,.2f}")
        mk3.metric("Silhouette Score", f"{km_eval.silhouette_score:.4f}" if km_eval.silhouette_score is not None else "Unavailable")
        mk4.metric("Davies–Bouldin", f"{km_eval.davies_bouldin_index:.4f}" if km_eval.davies_bouldin_index is not None else "Unavailable")
        mk5.metric("Calinski–Harabasz", f"{km_eval.calinski_harabasz_index:,.1f}" if km_eval.calinski_harabasz_index is not None else "Unavailable")

        km_filter_opts = ["All Clusters"] + [f"Cluster {i}" for i in range(km_res.k)]
        km_sel_lbl = st.selectbox("Highlight Cluster on Map", options=km_filter_opts, key="km_map_filter")
        km_sel_cid = None if km_sel_lbl == "All Clusters" else int(km_sel_lbl.split()[-1])

        km_map_col, km_dist_col = st.columns([1.25, 1.0], gap="medium")
        with km_map_col:
            fmap_km = build_cluster_map(
                clustered_gdf=_clustered_gdf(km_assign),
                algorithm_name=f"K-Means (K={km_res.k})",
                boundary_gdf=ds.boundary_gdf,
                stations_gdf=ds.stations_gdf,
                candidates_gdf=ds.candidates_gdf,
                centroids_df=km_res.centroids_original_df,
                show_cluster_extents=show_extents,
                show_stations=show_stations,
                show_candidates=show_candidates,
                selected_cluster_id=km_sel_cid,
            )
            st_folium(fmap_km, key=f"km_map_{active_meta_km['run_id']}_{km_sel_lbl}", use_container_width=True, height=480, returned_objects=[])
            st.caption(
                "Note: Mathematical centroids (white-bordered diamonds) represent cluster means, not observed grid cells or recommended charger sites."
            )

        with km_dist_col:
            st.plotly_chart(
                cluster_distribution_chart(comp.kmeans_summary["summary_df"], "K-Means"),
                use_container_width=True,
                config={"displayModeBar": False},
            )
            st.plotly_chart(
                cluster_spatial_scatter(km_assign, "K-Means", centroids_df=km_res.centroids_original_df),
                use_container_width=True,
                config={"displayModeBar": False},
            )

        st.plotly_chart(
            cluster_profile_heatmap(comp.kmeans_summary["summary_df"], avail_feats, "K-Means"),
            use_container_width=True,
            config={"displayModeBar": False},
        )

        kd1, kd2 = st.columns(2, gap="medium")
        with kd1:
            st.plotly_chart(kmeans_elbow_chart(run_state["km_diag"], km_res.k), use_container_width=True, config={"displayModeBar": False})
            st.caption("Inertia always decreases as K grows; the 'elbow' is a heuristic guide, not a guaranteed optimum.")
        with kd2:
            st.plotly_chart(kmeans_silhouette_chart(run_state["km_diag"], km_res.k), use_container_width=True, config={"displayModeBar": False})
            st.caption("Higher Silhouette indicates stronger cohesion vs. separation; near 0 means overlapping clusters.")

        if run_state["pca_bundle"] is not None:
            st.plotly_chart(
                pca_projection_scatter(run_state["pca_bundle"], km_res.labels, prep.cell_ids, "K-Means"),
                use_container_width=True,
                config={"displayModeBar": False},
            )
            st.caption(
                "PCA is a 2D visualization projection of the transformed feature space; K-Means was fitted on the full selected feature set."
            )

        _render_interpretations(comp.kmeans_summary)

    # =========================================================================
    # TAB 2: DBSCAN STUDIO
    # =========================================================================
    with tab_db:
        db_res = comp.dbscan_result
        db_eval = comp.dbscan_eval
        db_assign = run_state["assignments"]["DBSCAN"]

        st.subheader(f"DBSCAN Density Clustering ({prep.mode.replace('_', ' ').title()})")
        db1, db2, db3, db4, db5 = st.columns(5)
        db1.metric("Detected Clusters", f"{db_res.n_clusters}")
        db2.metric("Noise Points (-1)", f"{db_res.n_noise}", f"{db_res.noise_pct:.1f}% of cells")
        db3.metric("Clustered Cells", f"{db_res.n_clustered}")
        db4.metric(
            "Silhouette (Non-Noise)",
            f"{db_eval.silhouette_score:.4f}" if db_eval.silhouette_score is not None else "Unavailable",
            f"n = {db_eval.evaluated_samples}",
        )
        db5.metric("Epsilon / MinPts", f"{db_res.eps_input}", f"min_samples = {db_res.min_samples}")

        if db_eval.unavailable_reason:
            st.markdown(f'<div class="cm-callout-warn">{db_eval.unavailable_reason}</div>', unsafe_allow_html=True)

        db_map_col, db_chart_col = st.columns([1.25, 1.0], gap="medium")
        with db_map_col:
            fmap_db = build_cluster_map(
                clustered_gdf=_clustered_gdf(db_assign),
                algorithm_name=f"DBSCAN (eps={db_res.eps_input})",
                boundary_gdf=ds.boundary_gdf,
                stations_gdf=ds.stations_gdf,
                candidates_gdf=ds.candidates_gdf,
                show_cluster_extents=show_extents,
                show_stations=show_stations,
                show_candidates=show_candidates,
            )
            st_folium(fmap_db, key=f"db_map_{run_state['meta']['DBSCAN']['run_id']}", use_container_width=True, height=480, returned_objects=[])
            st.caption("DBSCAN noise observations (-1) are shown distinctly with dashed coral borders and are never merged into demand clusters.")

        with db_chart_col:
            st.plotly_chart(
                dbscan_k_distance_chart(run_state["kdist_df"], db_res.eps_input),
                use_container_width=True,
                config={"displayModeBar": False},
            )
            st.plotly_chart(
                dbscan_noise_breakdown_chart(db_res),
                use_container_width=True,
                config={"displayModeBar": False},
            )

        dc1, dc2 = st.columns(2, gap="medium")
        with dc1:
            st.plotly_chart(
                cluster_distribution_chart(comp.dbscan_summary["summary_df"], "DBSCAN"),
                use_container_width=True,
                config={"displayModeBar": False},
            )
        with dc2:
            st.plotly_chart(
                cluster_profile_heatmap(comp.dbscan_summary["summary_df"], avail_feats, "DBSCAN"),
                use_container_width=True,
                config={"displayModeBar": False},
            )

        _render_interpretations(comp.dbscan_summary)

    # =========================================================================
    # TAB 3: K-MEDOIDS (PAM) STUDIO
    # =========================================================================
    with tab_kmed:
        kmed_res = comp.kmedoids_result
        kmed_eval = comp.kmedoids_eval
        kmed_assign = run_state["assignments"]["K-Medoids (PAM)"]

        st.subheader(f"K-Medoids (PAM) Clustering ({kmed_res.metric.title()} · K = {kmed_res.k})")
        km1, km2, km3, km4, km5 = st.columns(5)
        km1.metric("Clusters (K)", f"{kmed_res.k}")
        km2.metric(f"Medoid Cost ({kmed_res.metric})", f"{kmed_res.objective_cost:,.2f}")
        km3.metric("Silhouette Score", f"{kmed_eval.silhouette_score:.4f}" if kmed_eval.silhouette_score is not None else "Unavailable")
        km4.metric("PAM Swap Passes", f"{kmed_res.n_iter}", "Converged" if kmed_res.converged else "Max iter")
        km5.metric("Matrix RAM Est.", f"{kmed_res.estimated_matrix_mb:.2f} MB")

        kmed_map_col, kmed_right_col = st.columns([1.25, 1.0], gap="medium")
        with kmed_map_col:
            fmap_kmed = build_cluster_map(
                clustered_gdf=_clustered_gdf(kmed_assign),
                algorithm_name=f"K-Medoids PAM (K={kmed_res.k})",
                boundary_gdf=ds.boundary_gdf,
                stations_gdf=ds.stations_gdf,
                candidates_gdf=ds.candidates_gdf,
                medoids_df=kmed_res.medoids_df,
                show_medoid_spokes=show_spokes,
                show_cluster_extents=show_extents,
                show_stations=show_stations,
                show_candidates=show_candidates,
            )
            st_folium(fmap_kmed, key=f"kmed_map_{run_state['meta']['K-Medoids (PAM)']['run_id']}_{show_spokes}", use_container_width=True, height=480, returned_objects=[])
            st.caption("Observed Medoids (white-ringed circles) are actual Tumakuru grid cells, distinct from mathematical centroids and recommended charger sites.")

        with kmed_right_col:
            st.markdown("#### Observed Cluster Medoid Cells")
            st.dataframe(kmed_res.medoids_df, use_container_width=True, hide_index=True)
            st.plotly_chart(
                kmedoids_objective_chart(run_state["kmed_diag"], kmed_res.k),
                use_container_width=True,
                config={"displayModeBar": False},
            )

        kp1, kp2 = st.columns(2, gap="medium")
        with kp1:
            st.plotly_chart(
                cluster_distribution_chart(comp.kmedoids_summary["summary_df"], "K-Medoids (PAM)"),
                use_container_width=True,
                config={"displayModeBar": False},
            )
        with kp2:
            st.plotly_chart(
                cluster_profile_heatmap(comp.kmedoids_summary["summary_df"], avail_feats, "K-Medoids (PAM)"),
                use_container_width=True,
                config={"displayModeBar": False},
            )

        _render_interpretations(comp.kmedoids_summary)

    # =========================================================================
    # TAB 4: SIDE-BY-SIDE ALGORITHM COMPARISON
    # =========================================================================
    with tab_comp:
        st.subheader("Side-by-Side Comparison: K-Means vs. DBSCAN vs. K-Medoids (PAM)")
        st.markdown(
            """
            <div class="cm-callout-info">
                All three algorithms ran on the exact same eligible grid-cell snapshot and preprocessing configuration.
                Note that cluster IDs across algorithms are arbitrary, and the highest internal score alone does not prove
                infrastructure optimality.
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.dataframe(comp.comparison_table_df, use_container_width=True, hide_index=True)

        cm1, cm2, cm3 = st.columns(3, gap="small")
        with cm1:
            st.markdown("##### 1. K-Means")
            st_folium(
                build_cluster_map(
                    clustered_gdf=_clustered_gdf(run_state["assignments"]["K-Means"]),
                    algorithm_name=f"K-Means (K={comp.kmeans_result.k})",
                    boundary_gdf=ds.boundary_gdf,
                    centroids_df=comp.kmeans_result.centroids_original_df,
                ),
                key=f"cmp_km_{active_meta_km['run_id']}",
                use_container_width=True,
                height=370,
                returned_objects=[],
            )
        with cm2:
            st.markdown("##### 2. DBSCAN")
            st_folium(
                build_cluster_map(
                    clustered_gdf=_clustered_gdf(run_state["assignments"]["DBSCAN"]),
                    algorithm_name=f"DBSCAN ({comp.dbscan_result.n_clusters} clusters)",
                    boundary_gdf=ds.boundary_gdf,
                ),
                key=f"cmp_db_{run_state['meta']['DBSCAN']['run_id']}",
                use_container_width=True,
                height=370,
                returned_objects=[],
            )
        with cm3:
            st.markdown("##### 3. K-Medoids (PAM)")
            st_folium(
                build_cluster_map(
                    clustered_gdf=_clustered_gdf(run_state["assignments"]["K-Medoids (PAM)"]),
                    algorithm_name=f"K-Medoids (K={comp.kmedoids_result.k})",
                    boundary_gdf=ds.boundary_gdf,
                    medoids_df=comp.kmedoids_result.medoids_df,
                ),
                key=f"cmp_kmed_{run_state['meta']['K-Medoids (PAM)']['run_id']}",
                use_container_width=True,
                height=370,
                returned_objects=[],
            )

        ov1, ov2 = st.columns(2, gap="medium")
        with ov1:
            st.plotly_chart(
                cross_algorithm_overlap_heatmap(comp.kmeans_vs_kmedoids_crosstab, "Overlap Matrix: K-Means vs. K-Medoids"),
                use_container_width=True,
                config={"displayModeBar": False},
            )
        with ov2:
            st.plotly_chart(
                cross_algorithm_overlap_heatmap(comp.kmeans_vs_dbscan_crosstab, "Overlap Matrix: K-Means vs. DBSCAN"),
                use_container_width=True,
                config={"displayModeBar": False},
            )

        st.markdown("#### Adjusted Rand Index (Label-Invariant Partition Agreement)")
        st.dataframe(comp.ari_matrix_df, use_container_width=True)

        st.markdown("#### Comparison Interpretation")
        for line in comp.interpretations:
            st.markdown(f"- {line}")

    # =========================================================================
    # TAB 5: CLUSTER INSPECTOR & DOWNLOADS
    # =========================================================================
    with tab_exp:
        st.subheader("Interactive Cluster Assignment Table, Cell Inspector & Downloads")

        insp_algo = st.selectbox("Select Algorithm Results to Inspect & Summarize", ["K-Means", "DBSCAN", "K-Medoids (PAM)"], key="insp_algo")
        active_assign = run_state["assignments"][insp_algo].copy()
        active_meta = run_state["meta"][insp_algo]
        active_summary = (
            comp.kmeans_summary if insp_algo == "K-Means"
            else (comp.dbscan_summary if insp_algo == "DBSCAN" else comp.kmedoids_summary)
        )

        f1, f2, f3, f4 = st.columns([1.0, 1.0, 1.0, 1.1])
        with f1:
            cluster_opts = sorted(active_assign["cluster_label"].unique().tolist())
            sel_clusters = st.multiselect("Filter by Cluster", options=cluster_opts, default=cluster_opts, key="insp_clu_filter")
        with f2:
            cat_opts = sorted(active_assign["demand_category"].unique().tolist())
            sel_cats = st.multiselect("Filter by Demand Tier", options=cat_opts, default=cat_opts, key="insp_cat_filter")
        with f3:
            search_cell = st.text_input("Search Cell ID", value="", placeholder="e.g. TMK_500_R012", key="insp_search").strip()
        with f4:
            insp_cell_id = st.selectbox(
                "Inspect Specific Grid Cell",
                options=active_assign["cell_id"].tolist(),
                index=0,
                key="insp_single_cell",
            )

        filtered_tbl = active_assign[
            active_assign["cluster_label"].isin(sel_clusters) & active_assign["demand_category"].isin(sel_cats)
        ]
        if search_cell:
            filtered_tbl = filtered_tbl[filtered_tbl["cell_id"].str.contains(search_cell, case=False, na=False)]

        st.dataframe(filtered_tbl, use_container_width=True, height=340, hide_index=True)

        # Selected single-cell detail + synchronized map highlight
        cell_row = active_assign[active_assign["cell_id"] == insp_cell_id].iloc[0]
        ic1, ic2 = st.columns([1.0, 1.2], gap="medium")
        with ic1:
            st.markdown(
                f"""
                <div class="cm-studio-card">
                    <h4>Cell Inspector: {cell_row['cell_id']}</h4>
                    <p><strong>Assigned Cluster ({insp_algo}):</strong> {cell_row['cluster_label']}</p>
                    <p><strong>Coordinates:</strong> ({cell_row['latitude']:.6f}, {cell_row['longitude']:.6f}) | UTM: ({cell_row['proj_x_m']:,.1f}, {cell_row['proj_y_m']:,.1f}) m</p>
                    <p><strong>Zone / Demand (SYNTHETIC):</strong> {cell_row['zone_type']} · Score {cell_row['demand_score']:.2f} ({cell_row['demand_category']})</p>
                    <p><strong>Clustering Features:</strong> <code>{', '.join(prep.feature_columns)}</code> ({prep.scaling_method} scaling)</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.markdown("#### Cluster Summary Table")
            st.dataframe(active_summary["summary_df"], use_container_width=True, hide_index=True)
        with ic2:
            fmap_insp = build_cluster_map(
                clustered_gdf=_clustered_gdf(active_assign),
                algorithm_name=f"{insp_algo} · Selected {insp_cell_id}",
                boundary_gdf=ds.boundary_gdf,
                selected_cell_id=insp_cell_id,
                centroids_df=comp.kmeans_result.centroids_original_df if insp_algo == "K-Means" else None,
                medoids_df=comp.kmedoids_result.medoids_df if insp_algo == "K-Medoids (PAM)" else None,
            )
            st_folium(fmap_insp, key=f"insp_map_{active_meta['run_id']}_{insp_cell_id}", use_container_width=True, height=400, returned_objects=[])

        st.divider()
        st.markdown("#### Download Reproducible Clustering Exports")
        e1, e2, e3, e4 = st.columns(4)
        e1.download_button(
            "K-Means Assignments CSV",
            data=export_assignments_csv_bytes(run_state["assignments"]["K-Means"]),
            file_name="chargemap_kmeans_clusters.csv",
            mime="text/csv",
            use_container_width=True,
        )
        e2.download_button(
            "DBSCAN Assignments CSV",
            data=export_assignments_csv_bytes(run_state["assignments"]["DBSCAN"]),
            file_name="chargemap_dbscan_clusters.csv",
            mime="text/csv",
            use_container_width=True,
        )
        e3.download_button(
            "K-Medoids Assignments CSV",
            data=export_assignments_csv_bytes(run_state["assignments"]["K-Medoids (PAM)"]),
            file_name="chargemap_kmedoids_clusters.csv",
            mime="text/csv",
            use_container_width=True,
        )
        e4.download_button(
            "Cluster Summary CSV",
            data=export_cluster_summary_csv_bytes(active_summary["summary_df"], active_meta),
            file_name="chargemap_cluster_summary.csv",
            mime="text/csv",
            use_container_width=True,
        )

        e5, e6, e7 = st.columns(3)
        e5.download_button(
            "Algorithm Comparison CSV",
            data=comp.comparison_table_df.to_csv(index=False).encode("utf-8"),
            file_name="chargemap_clustering_comparison.csv",
            mime="text/csv",
            use_container_width=True,
        )
        e6.download_button(
            "Run Metadata JSON",
            data=export_metadata_json_bytes(active_meta),
            file_name="chargemap_clustering_metadata.json",
            mime="application/json",
            use_container_width=True,
        )
        e7.download_button(
            f"{insp_algo} Cluster Geometry GeoJSON (EPSG:4326)",
            data=export_cluster_geojson_bytes(prep, active_assign),
            file_name="chargemap_clusters_wgs84.geojson",
            mime="application/geo+json",
            use_container_width=True,
        )

    # =========================================================================
    # TAB 6: ALGORITHM-SPECIFIC EDUCATIONAL LAB
    # =========================================================================
    with tab_lab:
        st.subheader("Spatial Clustering Method Lab (Mathematical Foundations)")

        l1, l2, l3 = st.columns(3, gap="medium")
        with l1:
            st.markdown(
                """
                <div class="cm-studio-card">
                    <h4>1 · K-Means</h4>
                    <p>Partitions observations into K spherical clusters by iteratively assigning points to their nearest centroid and updating centroids to cluster means.</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.latex(r"J = \sum_{k=1}^{K}\sum_{x_i \in C_k} \|x_i - \mu_k\|^2")
            st.markdown(
                """
                <div class="cm-studio-card">
                    <p><strong>Strengths:</strong> Fast, deterministic with fixed seed, clear variance-minimizing objective.</p>
                    <p><strong>Limitations:</strong> Requires choosing K upfront, sensitive to outliers, centroids are mathematical averages rather than real locations.</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with l2:
            st.markdown(
                """
                <div class="cm-studio-card">
                    <h4>2 · DBSCAN</h4>
                    <p>Groups densely packed observations within radius <em>eps</em> having at least <em>min_samples</em> neighbours, separating sparse points as Noise (-1).</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.latex(r"|N_{\varepsilon}(p)| \ge \text{minPts}")
            st.markdown(
                """
                <div class="cm-studio-card">
                    <p><strong>Roles:</strong> <em>Core</em> (dense interior), <em>Border</em> (within eps of a core point), <em>Noise</em> (isolated).</p>
                    <p><strong>Limitations:</strong> Sensitive to eps/min_samples and varying cluster densities; geographical Haversine eps uses radians.</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with l3:
            st.markdown(
                """
                <div class="cm-studio-card">
                    <h4>3 · K-Medoids (PAM)</h4>
                    <p>Partitions observations around K actual observed grid cells (medoids) via PAM BUILD + SWAP search to minimize total dissimilarity.</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.latex(r"J = \sum_{k=1}^{K}\sum_{x_i \in C_k} d(x_i, m_k)")
            st.markdown(
                """
                <div class="cm-studio-card">
                    <p><strong>Strengths:</strong> Robust to outliers, supports Euclidean & Manhattan, every representative is a real cell.</p>
                    <p><strong>Limitations:</strong> O(n²) pairwise distance memory; medoids are cluster representatives, not recommended charger sites.</p>
                </div>
                """,
                unsafe_allow_html=True,
            )

        st.plotly_chart(educational_medoid_vs_centroid_chart(), use_container_width=True, config={"displayModeBar": False})
        st.caption(
            "Educational Illustration Only (Not Tumakuru Data): Notice how a single outlier pulls the K-Means centroid away from the dense group, whereas the K-Medoids medoid stays anchored on an actual observed core point."
        )


if __name__ == "__main__":
    main()
