"""Distance & Similarity Analysis Studio — ChargeMap Analytical Workspace."""

from __future__ import annotations

import io
import os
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
from src.analysis.distance_matrix_service import (
    MAX_ROAD_MATRIX_PAIRS,
    build_distance_matrix,
    extract_nearest_targets_from_matrix,
)
from src.analysis.distance_similarity_service import (
    MEASURE_EXPLANATIONS,
    DistanceSimilarityWorkspace,
    analyze_distance_pair,
    analyze_similarity_pair,
    build_manual_location_record,
    find_nearest_targets_for_cell,
    load_analysis_workspace,
)
from src.analysis.feature_preprocessing import FEATURE_LABELS
from src.analysis.similarity_engine import find_analytical_similarity_cases
from src.analysis.similarity_matrix_service import (
    build_most_similar_areas_ranking,
    build_similarity_matrix,
)
from src.utils.constants import APP_NAME, CRS_GEOGRAPHIC, CRS_PROJECTED
from src.visualization.distance_similarity_charts import (
    distance_comparison_bar_chart,
    distance_matrix_heatmap,
    pearson_feature_pair_scatter,
    similarity_matrix_heatmap,
    similarity_profile_comparison_chart,
    similarity_vs_distance_scatter,
)
from src.visualization.distance_similarity_map import (
    build_distance_pair_map,
    build_similarity_profile_map,
)

st.set_page_config(
    page_title=f"Distance & Similarity Studio — {APP_NAME}",
    page_icon="📐",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _is_running_under_pytest() -> bool:
    return "PYTEST_CURRENT_TEST" in os.environ


def _inject_dark_cyan_studio_css() -> None:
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
        [data-testid="stSidebar"] * {
            color: #e2edf5;
        }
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
        [data-testid="stSidebar"] input,
        [data-testid="stSidebar"] [data-baseweb="select"] > div,
        .stMain [data-baseweb="select"] > div,
        .stMain input,
        .stMain textarea {
            background-color: #0c1622 !important;
            color: #f1f6fa !important;
            border-color: rgba(0, 229, 255, 0.28) !important;
        }
        [data-baseweb="select"] * {
            background-color: transparent !important;
            color: #f1f6fa !important;
        }
        [data-baseweb="select"] > div {
            background-color: #0c1622 !important;
            border: 1px solid rgba(0, 229, 255, 0.28) !important;
        }
        [data-baseweb="select"] svg {
            fill: #7dd3fc !important;
            color: #7dd3fc !important;
        }
        [data-baseweb="tag"] {
            background-color: rgba(0, 229, 255, 0.18) !important;
            border: 1px solid rgba(0, 229, 255, 0.45) !important;
            color: #e0f7ff !important;
        }
        [data-baseweb="tag"] span {
            color: #e0f7ff !important;
        }
        div[data-baseweb="popover"],
        div[data-baseweb="popover"] ul,
        div[data-baseweb="popover"] li {
            background-color: #0b131d !important;
            color: #f1f6fa !important;
        }
        div[data-baseweb="popover"] li:hover {
            background-color: rgba(0, 229, 255, 0.16) !important;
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
            font-size: 0.82rem;
            border-radius: 7px;
            padding: 8px 14px;
        }
        .stTabs [data-baseweb="tab-list"] button[aria-hidden="true"],
        .stTabs button[kind="icon"] {
            background-color: #0c1622 !important;
            color: #00e5ff !important;
            border: 1px solid rgba(0, 229, 255, 0.25) !important;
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
            padding: 12px 14px;
        }
        [data-testid="stMetricLabel"] p,
        [data-testid="stMetricLabel"] * {
            color: #7dd3fc !important;
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace !important;
            font-size: 0.72rem !important;
            text-transform: uppercase;
            letter-spacing: 0.06em;
        }
        [data-testid="stMetricValue"],
        [data-testid="stMetricValue"] * {
            color: #f8fafc !important;
            font-size: clamp(1.05rem, 1.7vw, 1.48rem) !important;
            line-height: 1.25 !important;
        }
        [data-testid="stMetricDelta"],
        [data-testid="stMetricDelta"] * {
            color: #5eead4 !important;
            background: rgba(20, 184, 166, 0.12) !important;
            border-radius: 999px;
            font-size: 0.74rem !important;
        }
        div[data-testid="stAlert"],
        [data-testid="stAlertContainer"] {
            background-color: rgba(0, 229, 255, 0.09) !important;
            border: 1px solid rgba(0, 229, 255, 0.34) !important;
            color: #e2edf5 !important;
            border-radius: 10px !important;
        }
        div[data-testid="stAlert"] *,
        [data-testid="stAlertContainer"] * {
            color: #e2edf5 !important;
        }
        .cm-callout-info {
            background: rgba(0, 229, 255, 0.09);
            border: 1px solid rgba(0, 229, 255, 0.34);
            border-left: 4px solid #00e5ff;
            border-radius: 10px;
            padding: 12px 16px;
            margin: 8px 0 14px 0;
            color: #e2edf5;
            font-size: 0.91rem;
            line-height: 1.5;
        }
        .cm-callout-warn {
            background: rgba(245, 158, 11, 0.10);
            border: 1px solid rgba(245, 158, 11, 0.40);
            border-left: 4px solid #f59e0b;
            border-radius: 10px;
            padding: 12px 16px;
            margin: 8px 0 14px 0;
            color: #fde68a;
            font-size: 0.91rem;
            line-height: 1.5;
        }
        [data-testid="stExpander"] {
            background-color: #09111a !important;
            border: 1px solid rgba(0, 229, 255, 0.22) !important;
            border-radius: 10px !important;
        }
        [data-testid="stExpander"] summary,
        [data-testid="stExpander"] summary * {
            color: #e0f7ff !important;
        }
        .cm-studio-hero {
            background: linear-gradient(135deg, rgba(8, 19, 30, 0.96), rgba(4, 9, 14, 0.98));
            border: 1px solid rgba(0, 229, 255, 0.35);
            border-left: 5px solid #00e5ff;
            border-radius: 12px;
            padding: 20px 24px;
            margin-bottom: 16px;
            box-shadow: 0 14px 36px rgba(0, 0, 0, 0.4);
        }
        .cm-studio-kicker {
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
            font-size: 0.74rem;
            letter-spacing: 0.16em;
            color: #00e5ff;
            text-transform: uppercase;
        }
        .cm-studio-title {
            margin: 6px 0 4px 0;
            font-size: clamp(1.35rem, 2.5vw, 2.0rem);
            font-weight: 800;
            color: #ffffff;
            letter-spacing: -0.02em;
        }
        .cm-studio-sub {
            margin: 0;
            color: #9fb4c7;
            font-size: 0.95rem;
        }
        .cm-studio-meta {
            margin-top: 10px;
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
            font-size: 0.76rem;
            color: #7dd3fc;
            display: flex;
            flex-wrap: wrap;
            gap: 14px;
        }
        .cm-studio-card {
            background: #0a121b;
            border: 1px solid rgba(0, 229, 255, 0.22);
            border-radius: 10px;
            padding: 16px 18px;
            margin-bottom: 12px;
        }
        .cm-studio-card h4 {
            margin: 0 0 6px 0;
            color: #00e5ff;
            font-size: 1.0rem;
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
        }
        .cm-studio-card p, .cm-studio-card li {
            color: #cbd5e1;
            font-size: 0.89rem;
            line-height: 1.55;
        }
        .cm-badge-teal {
            display: inline-block;
            padding: 2px 10px;
            border-radius: 999px;
            background: rgba(20, 184, 166, 0.16);
            border: 1px solid rgba(20, 184, 166, 0.5);
            color: #5eead4;
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
            font-size: 0.74rem;
        }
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
        .katex-display {
            overflow-x: auto;
            overflow-y: hidden;
            padding: 4px 0;
        }
        @media (max-width: 768px) {
            .cm-studio-hero { padding: 14px 16px; }
            .cm-studio-meta { gap: 8px; font-size: 0.7rem; }
            .stTabs [data-baseweb="tab"] { padding: 6px 10px; font-size: 0.74rem; }
            div[data-testid="stMetric"] { padding: 10px 10px; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


@st.cache_data(show_spinner=False)
def _cached_workspace() -> DistanceSimilarityWorkspace:
    return load_analysis_workspace()


@st.cache_data(show_spinner=False)
def _cached_similarity_cases(demand_records_json: str, feature_cols: tuple[str, ...]) -> dict[str, Any]:
    df = pd.read_json(io.StringIO(demand_records_json), orient="split")
    return find_analytical_similarity_cases(df, feature_cols)


def _render_explanation_card(
    measure_key: str,
    input_summary: str,
    result_summary: str,
    interpretation_text: str,
) -> None:
    meta = MEASURE_EXPLANATIONS[measure_key]
    st.markdown(
        f"""
        <div class="cm-studio-card">
            <span class="cm-badge-teal">{meta['category']}</span>
            <h4 style="margin-top:8px;">{meta['name']}</h4>
            <p><strong>What it measures:</strong> {meta['purpose']}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.latex(meta["formula_latex"])
    st.markdown(
        f"""
        <div class="cm-studio-card">
            <p><strong>Actual Inputs:</strong> <code>{input_summary}</code></p>
            <p><strong>Computed Result:</strong> <code>{result_summary}</code></p>
            <p><strong>Interpretation:</strong> {interpretation_text}</p>
            <p><strong>Appropriate Use Case:</strong> {meta['useful_when']}</p>
            <p><strong>Limitations:</strong> {meta['limitation']}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def main() -> None:
    _inject_dark_cyan_studio_css()
    ws = _cached_workspace()

    boundary_name = ws.boundary.metadata.boundary_name if ws.boundary else "Tumakuru"
    grid_status = f"{len(ws.grid_gdf):,} cells · {ws.grid_size_m} m ({CRS_PROJECTED})" if ws.grid_gdf is not None else "Missing"

    st.markdown(
        f"""
        <div class="cm-studio-hero">
            <div class="cm-studio-kicker">CHARGEMAP ANALYTICAL STUDIO · DISTANCE &amp; SIMILARITY MEASURES</div>
            <h1 class="cm-studio-title">DISTANCE &amp; SIMILARITY ANALYSIS</h1>
            <p class="cm-studio-sub">
                Measure geographical accessibility. Compare demand profiles. Understand spatial relationships.
            </p>
            <div class="cm-studio-meta">
                <span>PILOT: {boundary_name}</span>
                <span>GRID: {grid_status}</span>
                <span>DEMAND &amp; STATIONS: SYNTHETIC PROTOTYPE</span>
                <span>METHODS: HAVERSINE · EUCLIDEAN · MANHATTAN · OSRM ROAD · COSINE · PEARSON</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if ws.demand_df is None or ws.stations_df is None or ws.candidates_df is None:
        st.error(
            "Saved synthetic scenario data (`data/synthetic/`) is missing. "
            "Open **EV Demand Analysis** to generate the Tumakuru scenario first."
        )
        return

    demand_df = ws.demand_df
    stations_df = ws.stations_df
    candidates_df = ws.candidates_df
    avail_feats = ws.available_features

    with st.sidebar:
        st.header("Studio Provenance")
        st.caption(
            f"Boundary: `{boundary_name}` (Verified GIS)\n\n"
            f"OSM Roads: `{len(ws.roads_gdf) if ws.roads_gdf is not None else 0:,}` segments\n\n"
            f"Storage CRS: `{CRS_GEOGRAPHIC}` | Metric CRS: `{CRS_PROJECTED}`\n\n"
            f"Grid: `{ws.grid_size_m} m` (`{len(demand_df)}` cells)\n\n"
            f"Stations: `{len(stations_df)}` (SYNTHETIC) | Candidates: `{len(candidates_df)}` (SYNTHETIC)"
        )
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

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Demand Grid Cells", f"{len(demand_df):,}")
    k2.metric("Synthetic Stations", f"{len(stations_df):,}")
    k3.metric("Candidate Sites", f"{len(candidates_df):,}")
    k4.metric("Projected Metric CRS", CRS_PROJECTED)
    k5.metric("Demand Features", f"{len(avail_feats)}")

    tab_dist, tab_dmat, tab_sim, tab_smat, tab_lab = st.tabs(
        [
            "1 · Distance Explorer",
            "2 · Distance Matrix",
            "3 · Similarity Explorer",
            "4 · Similarity Matrix",
            "5 · Method Lab",
        ],
        key="page04_distance_similarity_tabs",
        on_change="rerun",
    )

    cell_ids = demand_df.sort_values("demand_score", ascending=False)["cell_id"].astype(str).tolist()
    station_ids = stations_df["station_id"].astype(str).tolist()
    candidate_ids = candidates_df["candidate_id"].astype(str).tolist()

    cell_label_map = {
        str(r["cell_id"]): f"{r['cell_id']} · {r['zone_type']} (Score {r['demand_score']:.1f})"
        for _, r in demand_df.iterrows()
    }
    stn_label_map = {
        str(r["station_id"]): f"{r['station_id']} · {r['station_name']} ({r['charger_type']} {r['power_kw']:.0f}kW)"
        for _, r in stations_df.iterrows()
    }
    cand_label_map = {
        str(r["candidate_id"]): f"{r['candidate_id']} · {r['site_type']} (Score {r['nearby_demand_score']:.1f})"
        for _, r in candidates_df.iterrows()
    }

    # =========================================================================
    # TAB 1: DISTANCE EXPLORER
    # =========================================================================
    with tab_dist:
        st.subheader("Pairwise Geographical & Road-Network Distance Investigation")

        loc_categories = [
            "Demand Grid Cell",
            "Charging Station (SYNTHETIC)",
            "Candidate Location (SYNTHETIC)",
            "Manual Coordinates",
        ]

        c_o, c_d, c_m = st.columns([1.25, 1.25, 1.0])
        with c_o:
            orig_cat = st.selectbox("Origin Type", options=loc_categories, index=0, key="dist_orig_cat")
            orig_override = None
            if orig_cat == "Demand Grid Cell":
                orig_id = st.selectbox(
                    "Origin Demand Cell",
                    options=cell_ids,
                    index=0,
                    format_func=lambda cid: cell_label_map.get(cid, cid),
                    key="dist_orig_cell",
                )
            elif orig_cat == "Charging Station (SYNTHETIC)":
                orig_id = st.selectbox(
                    "Origin Station (SYNTHETIC)",
                    options=station_ids,
                    format_func=lambda sid: stn_label_map.get(sid, sid),
                    key="dist_orig_stn",
                )
            elif orig_cat == "Candidate Location (SYNTHETIC)":
                orig_id = st.selectbox(
                    "Origin Candidate (SYNTHETIC)",
                    options=candidate_ids,
                    format_func=lambda cid: cand_label_map.get(cid, cid),
                    key="dist_orig_cand",
                )
            else:
                orig_id = "MANUAL_ORIGIN"
                mo_lat = st.number_input("Origin Latitude", -90.0, 90.0, 13.340077, format="%.6f", key="mo_lat")
                mo_lon = st.number_input("Origin Longitude", -180.0, 180.0, 77.100621, format="%.6f", key="mo_lon")
                orig_override = build_manual_location_record("MANUAL_ORIGIN", mo_lat, mo_lon)

        with c_d:
            dest_cat = st.selectbox(
                "Destination Type",
                options=[
                    "Charging Station (SYNTHETIC)",
                    "Candidate Location (SYNTHETIC)",
                    "Demand Grid Cell",
                    "Manual Coordinates",
                ],
                index=0,
                key="dist_dest_cat",
            )
            auto_nearest = st.checkbox(
                "Auto-pick nearest target (when origin is a Demand Cell)",
                value=True,
                disabled=(orig_cat != "Demand Grid Cell" or dest_cat not in ("Charging Station (SYNTHETIC)", "Candidate Location (SYNTHETIC)")),
                key="dist_auto_nearest",
            )
            dest_override = None
            nearest_df: pd.DataFrame | None = None

            if orig_cat == "Demand Grid Cell" and dest_cat in ("Charging Station (SYNTHETIC)", "Candidate Location (SYNTHETIC)"):
                nearest_df = find_nearest_targets_for_cell(
                    ws,
                    cell_id=orig_id,
                    target_category=dest_cat,
                    method="haversine",
                )

            if dest_cat == "Charging Station (SYNTHETIC)":
                default_t = str(nearest_df.iloc[0]["target_id"]) if nearest_df is not None else station_ids[0]
                if auto_nearest and nearest_df is not None:
                    dest_id = default_t
                else:
                    dest_id = st.selectbox(
                        "Destination Station (SYNTHETIC)",
                        options=station_ids,
                        index=station_ids.index(default_t) if default_t in station_ids else 0,
                        format_func=lambda sid: stn_label_map.get(sid, sid),
                        key="dist_dest_stn",
                    )
            elif dest_cat == "Candidate Location (SYNTHETIC)":
                default_t = str(nearest_df.iloc[0]["target_id"]) if nearest_df is not None else candidate_ids[0]
                if auto_nearest and nearest_df is not None:
                    dest_id = default_t
                else:
                    dest_id = st.selectbox(
                        "Destination Candidate (SYNTHETIC)",
                        options=candidate_ids,
                        index=candidate_ids.index(default_t) if default_t in candidate_ids else 0,
                        format_func=lambda cid: cand_label_map.get(cid, cid),
                        key="dist_dest_cand",
                    )
            elif dest_cat == "Demand Grid Cell":
                other_cells = [cid for cid in cell_ids if cid != orig_id] or cell_ids
                dest_id = st.selectbox(
                    "Destination Demand Cell",
                    options=other_cells,
                    index=min(10, len(other_cells) - 1),
                    format_func=lambda cid: cell_label_map.get(cid, cid),
                    key="dist_dest_cell",
                )
            else:
                dest_id = "MANUAL_DEST"
                md_lat = st.number_input("Destination Latitude", -90.0, 90.0, 13.350000, format="%.6f", key="md_lat")
                md_lon = st.number_input("Destination Longitude", -180.0, 180.0, 77.115000, format="%.6f", key="md_lon")
                dest_override = build_manual_location_record("MANUAL_DEST", md_lat, md_lon)

        with c_m:
            selected_method = st.selectbox(
                "Primary Map Method",
                options=["Haversine", "Euclidean", "Manhattan", "Road network"],
                index=0,
                key="dist_primary_method",
            )
            allow_osrm = st.checkbox(
                "Query live OSRM road routing when online",
                value=not _is_running_under_pytest(),
                key="dist_allow_osrm",
            )

        try:
            pair_res = analyze_distance_pair(
                ws,
                origin_category=orig_cat,
                origin_id=orig_id,
                dest_category=dest_cat,
                dest_id=dest_id,
                include_road=True,
                allow_road_network=allow_osrm,
                origin_override=orig_override,
                dest_override=dest_override,
            )
        except AnalysisValidationError as exc:
            st.error(f"Coordinate validation error: {exc}")
            return

        hav = pair_res["haversine"]
        euc = pair_res["euclidean"]
        man = pair_res["manhattan"]
        road = pair_res["road_network"]
        detour = pair_res["detour_ratio"]

        st.markdown(
            f"""
            <div class="cm-callout-info">
                <strong>Selected Pair ({pair_res['data_provenance']}):</strong>
                Origin <code>{pair_res['origin']['id']}</code> ({pair_res['origin']['latitude']:.6f}, {pair_res['origin']['longitude']:.6f})
                &rarr; Destination <code>{pair_res['destination']['id']}</code> ({pair_res['destination']['latitude']:.6f}, {pair_res['destination']['longitude']:.6f})
            </div>
            """,
            unsafe_allow_html=True,
        )

        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Haversine", f"{hav.distance_km:.3f} km", f"{hav.distance_m:,.0f} m")
        m2.metric(f"Euclidean ({CRS_PROJECTED})", f"{euc.distance_km:.3f} km", f"{euc.distance_m:,.0f} m")
        m3.metric(f"Manhattan L1 ({CRS_PROJECTED})", f"{man.distance_km:.3f} km", f"{man.distance_m:,.0f} m")
        if road.available and road.distance_km is not None:
            dur_txt = f"{road.duration_sec / 60.0:.1f} min drive" if road.duration_sec else "OSRM route"
            m4.metric("Road Network (OSRM)", f"{road.distance_km:.3f} km", dur_txt)
        else:
            m4.metric("Road Network (OSRM)", "Unavailable", "No fallback")
        m5.metric("Road Detour Ratio", f"{detour:.3f}x" if detour is not None else "Unavailable", "Road / Haversine")

        if not road.available:
            st.markdown(
                f"""
                <div class="cm-callout-warn">
                    <strong>Road-network distance unavailable:</strong> {road.message}
                    Straight-line Haversine/Euclidean values are never silently substituted.
                </div>
                """,
                unsafe_allow_html=True,
            )

        map_col, detail_col = st.columns([1.3, 1.0], gap="medium")
        with map_col:
            selected_dist_map = {
                "Haversine": hav.distance_km,
                "Euclidean": euc.distance_km,
                "Manhattan": man.distance_km,
                "Road network": road.distance_km if road.available else None,
            }[selected_method]

            fmap = build_distance_pair_map(
                origin=pair_res["origin"],
                destination=pair_res["destination"],
                selected_method=selected_method,
                distance_km=selected_dist_map,
                boundary_gdf=ws.boundary.gdf_wgs84 if ws.boundary else None,
                grid_gdf=ws.grid_gdf,
                roads_gdf=ws.roads_gdf,
                stations_gdf=ws.stations_gdf,
                candidates_gdf=ws.candidates_gdf,
                manhattan_res=man,
                road_res=road,
            )
            st_folium(
                fmap,
                key=f"dist_map_{pair_res['origin']['id']}_{pair_res['destination']['id']}_{selected_method}",
                use_container_width=True,
                height=510,
                returned_objects=[],
            )

        with detail_col:
            st.markdown("#### Method Comparison Table")
            comp_display = pair_res["comparison_df"][
                ["method", "distance_km", "distance_m", "unit", "availability", "crs_or_source"]
            ].copy()
            st.dataframe(comp_display, use_container_width=True, hide_index=True)

            st.plotly_chart(
                distance_comparison_bar_chart(pair_res["comparison_df"]),
                use_container_width=True,
                config={"displayModeBar": False},
            )
            st.caption(
                "Haversine (spherical WGS84) and projected Euclidean (EPSG:32643) match within metres over Tumakuru; "
                "Manhattan sums axis-aligned coordinate steps; Road Network reflects actual OSRM street paths when online."
            )

            st.download_button(
                "Download Distance Comparison CSV",
                data=pair_res["csv_bytes"],
                file_name="chargemap_distance_comparison.csv",
                mime="text/csv",
                use_container_width=True,
            )

        if nearest_df is not None:
            with st.expander(f"Nearest Targets Ranked from {orig_id}", expanded=False):
                st.dataframe(nearest_df, use_container_width=True, hide_index=True)

        # Store current pair in session_state for Tab 5 worked calculation
        st.session_state["lab_pair_res"] = pair_res

    # =========================================================================
    # TAB 2: DISTANCE MATRIX
    # =========================================================================
    with tab_dmat:
        st.subheader("Pairwise Distance Matrix & Nearest Charging Station Analysis")
        st.caption(
            "Compare demand grid cells against existing synthetic stations (Mode A) or synthetic candidate locations (Mode B)."
        )

        dm1, dm2, dm3, dm4 = st.columns([1.2, 1.0, 1.0, 1.0])
        with dm1:
            dmat_mode = st.selectbox(
                "Matrix Mode",
                options=[
                    "Mode A — Demand Cells vs Existing Stations (SYNTHETIC)",
                    "Mode B — Demand Cells vs Candidate Locations (SYNTHETIC)",
                ],
                key="dmat_mode",
            )
            dmat_zones = st.multiselect(
                "Filter Demand Zones",
                options=sorted(demand_df["zone_type"].unique().tolist()),
                default=sorted(demand_df["zone_type"].unique().tolist()),
                key="dmat_zones",
            )
        with dm2:
            dmat_sel_mode = st.selectbox(
                "Origin Selection Mode",
                options=["Top N by Demand Score", "Manual Multi-Select", "All Eligible Cells"],
                index=0,
                key="dmat_sel_mode",
            )
            if dmat_sel_mode == "Top N by Demand Score":
                dmat_n = st.slider("Max Demand Cells", 5, 50, 15, 5, key="dmat_n")
            elif dmat_sel_mode == "Manual Multi-Select":
                manual_cells = st.multiselect(
                    "Select Specific Cells",
                    options=cell_ids,
                    default=cell_ids[:10],
                    key="dmat_manual_cells",
                )
        with dm3:
            dmat_method = st.selectbox(
                "Distance Method",
                options=["Haversine", "Euclidean", "Manhattan", "Road network"],
                index=0,
                key="dmat_method",
            )
            dmat_sort = st.selectbox(
                "Sort Origins By",
                options=["Demand Score (Desc)", "Cell ID (Asc)"],
                key="dmat_sort",
            )
        with dm4:
            include_second = st.checkbox("Include 2nd-Nearest Station", value=True, key="dmat_second")
            st.markdown("<br>", unsafe_allow_html=True)
            gen_dmat_clicked = st.button("Generate Distance Matrix", type="primary", use_container_width=True, key="btn_gen_dmat")

        filtered_d = demand_df[demand_df["zone_type"].isin(dmat_zones)].copy()
        if dmat_sort == "Demand Score (Desc)":
            filtered_d = filtered_d.sort_values("demand_score", ascending=False)
        else:
            filtered_d = filtered_d.sort_values("cell_id", ascending=True)

        if dmat_sel_mode == "Top N by Demand Score":
            orig_subset = filtered_d.head(dmat_n)
        elif dmat_sel_mode == "Manual Multi-Select":
            orig_subset = filtered_d[filtered_d["cell_id"].isin(manual_cells)]
        else:
            orig_subset = filtered_d

        if dmat_mode.startswith("Mode A"):
            dest_subset = stations_df
            dest_id_col = "station_id"
            dest_labels = stn_label_map
        else:
            dest_subset = candidates_df.sort_values("nearby_demand_score", ascending=False)
            if dmat_method == "Road network":
                dest_subset = dest_subset.head(5)
            dest_id_col = "candidate_id"
            dest_labels = cand_label_map

        def _compute_dmat_state() -> dict[str, Any] | None:
            if len(orig_subset) == 0:
                return None
            try:
                bundle = build_distance_matrix(
                    origins_df=orig_subset,
                    destinations_df=dest_subset,
                    origin_id_col="cell_id",
                    dest_id_col=dest_id_col,
                    method=dmat_method.lower(),
                    unit="km",
                    allow_road_network=(not _is_running_under_pytest() and dmat_method == "Road network"),
                    max_road_pairs=MAX_ROAD_MATRIX_PAIRS,
                )
                nearest = extract_nearest_targets_from_matrix(
                    bundle["matrix_df"],
                    method_label=dmat_method,
                    unit="km",
                    dest_labels=dest_labels,
                    include_second_nearest=include_second,
                )
                return {"bundle": bundle, "nearest": nearest, "error": None}
            except AnalysisValidationError as exc:
                return {"bundle": None, "nearest": None, "error": str(exc)}

        if "dmat_state" not in st.session_state:
            st.session_state["dmat_state"] = _compute_dmat_state()
        elif gen_dmat_clicked:
            with st.spinner("Generating distance matrix..."):
                st.session_state["dmat_state"] = _compute_dmat_state()

        dmat_state = st.session_state.get("dmat_state")
        if dmat_state is None or len(orig_subset) == 0:
            st.warning("Select at least one demand cell and click Generate Distance Matrix.")
        elif dmat_state.get("error"):
            st.error(dmat_state["error"])
        else:
            b = dmat_state["bundle"]
            nr = dmat_state["nearest"]
            mat_df = b["matrix_df"]

            s1, s2, s3, s4 = st.columns(4)
            s1.metric("Matrix Dimensions", f"{mat_df.shape[0]} × {mat_df.shape[1]}")
            s2.metric("Min Distance", f"{b['min_val']:.3f} km" if b["min_val"] is not None else "Unavailable")
            s3.metric("Mean Distance", f"{b['mean_val']:.3f} km" if b["mean_val"] is not None else "Unavailable")
            s4.metric("Max Distance", f"{b['max_val']:.3f} km" if b["max_val"] is not None else "Unavailable")

            if mat_df.shape[0] <= 40:
                st.plotly_chart(
                    distance_matrix_heatmap(mat_df, method_label=b["method"], unit="km"),
                    use_container_width=True,
                )
            else:
                st.info(
                    f"Full {mat_df.shape[0]} × {mat_df.shape[1]} matrix calculated ({b['available_pairs']} pairs). "
                    "Displaying top 35 rows in heatmap for visual clarity; full matrix is included in CSV export."
                )
                st.plotly_chart(
                    distance_matrix_heatmap(mat_df.head(35), method_label=b["method"], unit="km"),
                    use_container_width=True,
                )

            st.markdown(f"#### Nearest Target Ranking (Relative to `{b['method']}`)")
            st.caption(
                "Note: The nearest charging station under Haversine/Euclidean may differ from the nearest station under Manhattan or Road-Network distance."
            )
            st.dataframe(nr["ranking_df"], use_container_width=True, hide_index=True)

            dl_m1, dl_m2 = st.columns(2)
            dl_m1.download_button(
                "Download Distance Matrix CSV",
                data=b["csv_bytes"],
                file_name="chargemap_distance_matrix.csv",
                mime="text/csv",
                use_container_width=True,
            )
            dl_m2.download_button(
                "Download Nearest Station CSV",
                data=nr["csv_bytes"],
                file_name="chargemap_nearest_station_analysis.csv",
                mime="text/csv",
                use_container_width=True,
            )

    # =========================================================================
    # TAB 3: SIMILARITY EXPLORER
    # =========================================================================
    with tab_sim:
        st.subheader("Demand-Profile Similarity & Feature Preprocessing")

        with st.expander("Feature Discovery & Availability Report (Actual ev_demand.csv Columns)", expanded=False):
            fr = ws.feature_report
            fc1, fc2 = st.columns(2)
            with fc1:
                st.markdown("**Included Analytical Demand Features:**")
                feat_rows = [
                    {
                        "column": col,
                        "label": FEATURE_LABELS.get(col, col),
                        "min": fr.feature_ranges[col][0],
                        "max": fr.feature_ranges[col][1],
                        "missing": fr.missing_counts[col],
                    }
                    for col in fr.available_features
                ]
                st.dataframe(pd.DataFrame(feat_rows), use_container_width=True, hide_index=True)
            with fc2:
                st.markdown("**Excluded Non-Analytical / Coordinate Columns:**")
                st.dataframe(pd.DataFrame(fr.excluded_columns), use_container_width=True, hide_index=True)

        # Optional Analytical Experiment Presets (Part 8.4)
        sim_cases = _cached_similarity_cases(demand_df.to_json(orient="split"), tuple(avail_feats))
        preset_opts = ["Custom Selection"] + [v["label"] for v in sim_cases.values()]
        selected_preset = st.selectbox(
            "Analytical Experiment Preset (Real Tumakuru Pairs)",
            options=preset_opts,
            index=0,
            key="sim_preset",
        )
        preset_a, preset_b = cell_ids[0], cell_ids[min(15, len(cell_ids) - 1)]
        for v in sim_cases.values():
            if v["label"] == selected_preset:
                preset_a, preset_b = v["cell_a_id"], v["cell_b_id"]
                break

        sc1, sc2, sc3, sc4 = st.columns([1.2, 1.2, 1.0, 1.0])
        with sc1:
            ref_cell = st.selectbox(
                "Reference Demand Cell (A)",
                options=cell_ids,
                index=cell_ids.index(preset_a) if preset_a in cell_ids else 0,
                format_func=lambda cid: cell_label_map.get(cid, cid),
                key="sim_ref_cell",
            )
        with sc2:
            comp_candidates = [cid for cid in cell_ids if cid != ref_cell] or cell_ids
            comp_cell = st.selectbox(
                "Comparison Demand Cell (B)",
                options=comp_candidates,
                index=comp_candidates.index(preset_b) if preset_b in comp_candidates else min(15, len(comp_candidates) - 1),
                format_func=lambda cid: cell_label_map.get(cid, cid),
                key="sim_comp_cell",
            )
        with sc3:
            sim_method = st.selectbox("Primary Similarity Method", options=["Cosine", "Pearson"], key="sim_method")
            missing_policy = st.selectbox(
                "Missing Data Policy",
                options=["exclude", "median_impute"],
                format_func=lambda k: "Exclude Incomplete Pairs" if k == "exclude" else "Median Imputation (Tracked)",
                key="sim_missing_policy",
            )
        with sc4:
            std_label_map = {
                "none": "Raw Values (0–100)",
                "minmax": "Min-Max Normalization [0, 1]",
                "zscore": "Z-Score Standardization",
            }
            standardize_mode = st.selectbox(
                "Feature Preprocessing",
                options=["none", "minmax", "zscore"],
                format_func=lambda k: std_label_map[k],
                key="sim_standardize",
            )

        selected_features = st.multiselect(
            "Demand Attributes to Compare (from ev_demand.csv)",
            options=avail_feats,
            default=avail_feats,
            format_func=lambda f: FEATURE_LABELS.get(f, f),
            key="sim_features",
        )

        min_req = 2 if sim_method == "Pearson" else 1
        if len(selected_features) < min_req:
            st.error(f"Select at least {min_req} feature(s) for {sim_method} comparison.")
        else:
            sim_payload = analyze_similarity_pair(
                demand_df=demand_df,
                cell_a_id=ref_cell,
                cell_b_id=comp_cell,
                feature_cols=selected_features,
                method=sim_method.lower(),
                standardize=standardize_mode,
                missing_policy=missing_policy,
                top_n=12,
            )
            cos_res = sim_payload["cosine_result"]
            pear_res = sim_payload["pearson_result"]
            sim_res = sim_payload["similarity"]

            if standardize_mode == "none":
                st.markdown(
                    """
                    <div class="cm-callout-warn">
                        <strong>Scale Notice:</strong> Raw feature values are active. Attributes with larger numerical
                        ranges or variance can dominate unscaled vector comparisons.
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            ks1, ks2, ks3, ks4 = st.columns(4)
            ks1.metric(
                "Cosine Similarity",
                f"{cos_res.score:.4f}" if cos_res.valid and cos_res.score is not None else "Unavailable",
                f"{cos_res.percentage:.2f}% (non-neg)" if cos_res.percentage is not None else "Angle [-1, 1]",
            )
            ks2.metric(
                "Pearson Correlation (r)",
                f"{pear_res.score:.4f}" if pear_res and pear_res.valid and pear_res.score is not None else "Unavailable",
                f"n = {len(selected_features)} features",
            )
            ks3.metric(
                "Geographical Separation",
                f"{sim_payload['geo_distance_km']:.3f} km",
                "Separate Haversine distance",
            )
            ks4.metric(
                "Cell Zones (SYNTHETIC)",
                f"{sim_payload['cell_a']['demand_score']:.1f} vs {sim_payload['cell_b']['demand_score']:.1f}",
                f"{sim_payload['cell_a']['zone_type']} / {sim_payload['cell_b']['zone_type']}",
            )

            st.markdown(
                f"""
                <div class="cm-callout-info">
                    <strong>Interpretation:</strong> {sim_res.interpretation if sim_res else ''}
                    Separately, <code>{ref_cell}</code> and <code>{comp_cell}</code> are
                    <strong>{sim_payload['geo_distance_km']:.3f} km</strong> apart geographically.
                </div>
                """,
                unsafe_allow_html=True,
            )

            ch1, ch2 = st.columns(2, gap="medium")
            with ch1:
                st.plotly_chart(
                    similarity_profile_comparison_chart(
                        sim_payload["feature_comparison_df"],
                        ref_cell,
                        comp_cell,
                        use_standardized=(standardize_mode != "none"),
                    ),
                    use_container_width=True,
                    config={"displayModeBar": False},
                )
            with ch2:
                pear_val = pear_res.score if pear_res and pear_res.valid else None
                st.plotly_chart(
                    pearson_feature_pair_scatter(
                        sim_payload["feature_comparison_df"],
                        ref_cell,
                        comp_cell,
                        correlation_r=pear_val,
                        use_standardized=(standardize_mode != "none"),
                    ),
                    use_container_width=True,
                    config={"displayModeBar": False},
                )
                st.caption("Scatter points represent selected demand indicators, not individual geographical locations.")

            tb_col, map_sim_col = st.columns([1.05, 1.15], gap="medium")
            with tb_col:
                st.markdown("#### Feature Vector Values")
                st.dataframe(sim_payload["feature_comparison_df"], use_container_width=True, hide_index=True)
                st.download_button(
                    "Download Similarity Comparison CSV",
                    data=sim_payload["csv_bytes"],
                    file_name="chargemap_similarity_comparison.csv",
                    mime="text/csv",
                    use_container_width=True,
                )
            with map_sim_col:
                st.markdown("#### Geographical Location of Compared Profiles (SYNTHETIC)")
                sim_map = build_similarity_profile_map(
                    reference_id=ref_cell,
                    comparable_ids=[comp_cell],
                    demand_df=demand_df,
                    boundary_gdf=ws.boundary.gdf_wgs84 if ws.boundary else None,
                    grid_gdf=ws.grid_gdf,
                    similarity_scores={comp_cell: float(sim_res.score)} if sim_res and sim_res.valid and sim_res.score is not None else None,
                )
                st_folium(
                    sim_map,
                    key=f"sim_pair_map_{ref_cell}_{comp_cell}",
                    use_container_width=True,
                    height=380,
                    returned_objects=[],
                )

            st.session_state["lab_sim_payload"] = sim_payload

    # =========================================================================
    # TAB 4: SIMILARITY MATRIX & MOST SIMILAR AREAS
    # =========================================================================
    with tab_smat:
        st.subheader("Pairwise Similarity Matrix & Most Similar Demand Areas")

        sm1, sm2, sm3, sm4 = st.columns([1.1, 1.0, 1.0, 1.0])
        with sm1:
            smat_zones = st.multiselect(
                "Filter Zones",
                options=sorted(demand_df["zone_type"].unique().tolist()),
                default=sorted(demand_df["zone_type"].unique().tolist()),
                key="smat_zones",
            )
            smat_ref = st.selectbox(
                "Reference Cell for Ranking",
                options=cell_ids,
                index=0,
                format_func=lambda cid: cell_label_map.get(cid, cid),
                key="smat_ref",
            )
        with sm2:
            smat_sel_mode = st.selectbox(
                "Matrix Cell Selection",
                options=["Top N by Demand Score", "All Eligible Cells"],
                index=0,
                key="smat_sel_mode",
            )
            smat_n = st.slider("Top N Cells", 6, 30, 14, 2, key="smat_n", disabled=(smat_sel_mode != "Top N by Demand Score"))
        with sm3:
            smat_method = st.selectbox("Similarity Method", options=["Cosine", "Pearson"], key="smat_method")
            smat_std = st.selectbox(
                "Preprocessing",
                options=["none", "minmax", "zscore"],
                format_func=lambda k: {"none": "Raw (0–100)", "minmax": "Min-Max [0, 1]", "zscore": "Z-Score"}[k],
                key="smat_std",
            )
        with sm4:
            include_neg = st.checkbox("Show negative correlations in ranking", value=True, key="smat_neg")
            st.markdown("<br>", unsafe_allow_html=True)
            gen_smat_clicked = st.button("Generate Similarity Matrix", type="primary", use_container_width=True, key="btn_gen_smat")

        smat_feats = st.multiselect(
            "Demand Attributes for Matrix & Ranking",
            options=avail_feats,
            default=avail_feats,
            format_func=lambda f: FEATURE_LABELS.get(f, f),
            key="smat_feats",
        )

        smat_filtered = demand_df[demand_df["zone_type"].isin(smat_zones)].sort_values("demand_score", ascending=False)
        smat_subset = smat_filtered.head(smat_n) if smat_sel_mode == "Top N by Demand Score" else smat_filtered

        min_req_m = 2 if smat_method == "Pearson" else 1

        def _compute_smat_state() -> dict[str, Any] | None:
            if len(smat_subset) < 2 or len(smat_feats) < min_req_m:
                return None
            mat_bundle = build_similarity_matrix(
                df=smat_subset,
                feature_cols=smat_feats,
                id_col="cell_id",
                method=smat_method.lower(),
                scaling_method=smat_std,
            )
            rank_bundle = build_most_similar_areas_ranking(
                df=demand_df,
                reference_id=smat_ref,
                feature_cols=smat_feats,
                method=smat_method.lower(),
                scaling_method=smat_std,
                top_n=15,
                include_negative=include_neg,
            )
            return {"matrix": mat_bundle, "ranking": rank_bundle}

        if "smat_state" not in st.session_state:
            st.session_state["smat_state"] = _compute_smat_state()
        elif gen_smat_clicked:
            with st.spinner("Computing pairwise similarity matrix..."):
                st.session_state["smat_state"] = _compute_smat_state()

        smat_state = st.session_state.get("smat_state")
        if smat_state is None:
            st.warning("Select at least 2 cells and sufficient demand attributes, then click Generate Similarity Matrix.")
        else:
            mb = smat_state["matrix"]
            rb = smat_state["ranking"]
            sim_mat = mb["matrix_df"]

            ms1, ms2, ms3, ms4 = st.columns(4)
            ms1.metric("Matrix Size", f"{sim_mat.shape[0]} × {sim_mat.shape[1]}")
            ms2.metric("Mean Off-Diagonal", f"{mb['mean_off_diag']:.4f}" if mb["mean_off_diag"] is not None else "Unavailable")
            ms3.metric("Undefined Pairs", f"{mb['undefined_pairs']}")
            ms4.metric("Negative Correlations?", "Yes" if rb["has_negative_correlations"] else "No")

            display_mat = sim_mat if sim_mat.shape[0] <= 35 else sim_mat.iloc[:35, :35]
            st.plotly_chart(
                similarity_matrix_heatmap(
                    display_mat,
                    method_label=smat_method,
                    preprocessing_label=smat_std,
                    feature_count=len(smat_feats),
                ),
                use_container_width=True,
                config={"displayModeBar": False},
            )
            st.plotly_chart(
                similarity_vs_distance_scatter(rb["ranked_df"], smat_ref, smat_method),
                use_container_width=True,
                config={"displayModeBar": False},
            )

            st.markdown(f"#### Most Similar Demand Areas to `{smat_ref}`")
            st.markdown(
                """
                <div class="cm-callout-info">
                    These areas have similar demand profiles according to the selected similarity measure.
                    <strong>This does not mean they are geographically close or require the same number of charging stations.</strong>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.dataframe(rb["ranked_df"], use_container_width=True, hide_index=True)

            # Map highlighting top-5 most similar areas to smat_ref
            top_ids = rb["ranked_df"]["cell_id"].astype(str).head(5).tolist()
            score_lookup = {
                str(r["cell_id"]): float(r["similarity_score"])
                for _, r in rb["ranked_df"].iterrows()
                if pd.notna(r["similarity_score"])
            }
            st.markdown(f"#### Spatial Footprint of `{smat_ref}` & Top-5 Comparable Zones")
            rank_map = build_similarity_profile_map(
                reference_id=smat_ref,
                comparable_ids=top_ids,
                demand_df=demand_df,
                boundary_gdf=ws.boundary.gdf_wgs84 if ws.boundary else None,
                grid_gdf=ws.grid_gdf,
                similarity_scores=score_lookup,
            )
            st_folium(
                rank_map,
                key=f"smat_rank_map_{smat_ref}_{smat_method}",
                use_container_width=True,
                height=420,
                returned_objects=[],
            )

            dls1, dls2 = st.columns(2)
            dls1.download_button(
                "Download Similarity Matrix CSV",
                data=mb["csv_bytes"],
                file_name="chargemap_similarity_matrix.csv",
                mime="text/csv",
                use_container_width=True,
            )
            dls2.download_button(
                "Download Similar Areas Ranking CSV",
                data=rb["csv_bytes"],
                file_name="chargemap_similar_demand_areas.csv",
                mime="text/csv",
                use_container_width=True,
            )

    # =========================================================================
    # TAB 5: METHOD LAB & WORKED CALCULATIONS
    # =========================================================================
    with tab_lab:
        st.subheader("Distance & Similarity Comparison Lab (Worked Mathematics)")

        lc1, lc2 = st.columns(2)
        with lc1:
            st.markdown("#### Distance Methods Reference")
            st.dataframe(
                pd.DataFrame(
                    [
                        {"Method": "Haversine", "Input": "Latitude / longitude (deg)", "Meaning": "Great-circle distance", "Unit": "km or m"},
                        {"Method": "Euclidean", "Input": "Projected coords (EPSG:32643)", "Meaning": "Straight-line planar distance", "Unit": "km or m"},
                        {"Method": "Manhattan", "Input": "Projected coords (EPSG:32643)", "Meaning": "L1 coordinate distance", "Unit": "km or m"},
                        {"Method": "Road network", "Input": "OSRM routable street graph", "Meaning": "Shortest available road-path distance", "Unit": "km or m"},
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )
        with lc2:
            st.markdown("#### Similarity Methods Reference")
            st.dataframe(
                pd.DataFrame(
                    [
                        {"Method": "Cosine", "Input": "Aligned numerical feature vectors", "Meaning": "Angular / profile similarity", "Range": "-1 to 1 (0 to 1 for non-negative features)"},
                        {"Method": "Pearson", "Input": "Paired numerical feature vectors", "Meaning": "Linear pattern relationship", "Range": "-1 to 1"},
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )

        lab_pair = st.session_state.get("lab_pair_res")
        if lab_pair is not None:
            st.markdown("#### Live Worked Distance Calculations (From Tab 1 Selection)")
            hav_d = lab_pair["haversine"].details
            euc_d = lab_pair["euclidean"].details
            man_d = lab_pair["manhattan"].details

            w1, w2 = st.columns(2)
            with w1:
                _render_explanation_card(
                    "Haversine",
                    f"({hav_d['lat1_deg']:.6f}, {hav_d['lon1_deg']:.6f}) -> ({hav_d['lat2_deg']:.6f}, {hav_d['lon2_deg']:.6f})",
                    f"phi1={hav_d['phi1_rad']:.5f} rad, phi2={hav_d['phi2_rad']:.5f} rad, a={hav_d['a']:.6e}, d={lab_pair['haversine'].distance_km:.4f} km",
                    "Spherical great-circle surface separation; ignores roads and elevation.",
                )
                _render_explanation_card(
                    "Manhattan",
                    f"|dx| = |{man_d['x2_m']:,.2f} - {man_d['x1_m']:,.2f}| = {man_d['abs_dx_m']:,.2f} m; "
                    f"|dy| = |{man_d['y2_m']:,.2f} - {man_d['y1_m']:,.2f}| = {man_d['abs_dy_m']:,.2f} m",
                    f"d = {man_d['abs_dx_m'] + man_d['abs_dy_m']:,.2f} m ({lab_pair['manhattan'].distance_km:.4f} km)",
                    "L1 axis-aligned sum in UTM metres; useful mathematically but NOT actual road distance.",
                )
            with w2:
                _render_explanation_card(
                    "Euclidean",
                    f"dx={euc_d['dx_m']:,.2f} m, dy={euc_d['dy_m']:,.2f} m; dx^2 + dy^2 = {euc_d['sum_sq_m2']:,.1f} m^2",
                    f"d = sqrt({euc_d['sum_sq_m2']:,.1f}) = {lab_pair['euclidean'].distance_m:,.2f} m ({lab_pair['euclidean'].distance_km:.4f} km)",
                    "Direct planar straight-line distance in EPSG:32643.",
                )
                road_obj = lab_pair["road_network"]
                _render_explanation_card(
                    "Road network",
                    f"OSRM route: {lab_pair['origin']['id']} -> {lab_pair['destination']['id']}",
                    f"{road_obj.distance_km:.4f} km ({road_obj.distance_m:,.1f} m)" if road_obj.available else f"Unavailable ({road_obj.message})",
                    "Uses real street topology when OSRM is reachable; never substituted by Haversine.",
                )

        lab_sim = st.session_state.get("lab_sim_payload")
        if lab_sim is not None:
            st.markdown("#### Live Worked Similarity Calculations (From Tab 3 Selection)")
            cos_obj = lab_sim["cosine_result"]
            pear_obj = lab_sim["pearson_result"]
            sw1, sw2 = st.columns(2)
            with sw1:
                if cos_obj and cos_obj.valid:
                    cd = cos_obj.details
                    _render_explanation_card(
                        "Cosine Similarity",
                        f"A·B = {cd['dot_product']:,.3f}, ||A|| = {cd['norm_a']:,.3f}, ||B|| = {cd['norm_b']:,.3f}",
                        f"cos(A, B) = {cos_obj.score:.6f}",
                        cos_obj.interpretation,
                    )
            with sw2:
                if pear_obj and pear_obj.valid:
                    pd_det = pear_obj.details
                    _render_explanation_card(
                        "Pearson Correlation",
                        f"mean(A)={pd_det['mean_a']:.3f}, mean(B)={pd_det['mean_b']:.3f}, cov_num={pd_det['covariance_num']:,.3f}, denom={pd_det['denom']:,.3f}",
                        f"r = {pear_obj.score:.6f}",
                        pear_obj.interpretation,
                    )


if __name__ == "__main__":
    main()
