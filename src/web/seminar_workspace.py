"""Unified 4-Section Presentation-First ChargeMap Workspace (Overview, Explore Map, Analyze, Optimize).

Reorganizes ChargeMap around one intuitive 5-step user journey suitable for a 10-minute
classroom seminar while preserving 100% of underlying analytical engines, real datasets,
and deep-dive technical pages.
"""

from __future__ import annotations

import os
from typing import Any

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

from src.visualization.design_system import (
    apply_chargemap_plotly_theme,
    inject_chargemap_design_system,
    render_judge_demo_widget,
)
from src.visualization.overview_metrics import collect_overview_payload
from src.web.presentation_mode import render_presentation_mode
from src.web.seminar_data import (
    DEFAULT_DEMO_CONFIG,
    compute_cell_distance_and_similarity,
    compute_seminar_baseline_and_feasibility,
    compute_seminar_kmeans,
    execute_seminar_mclp,
    load_analyze_tables,
    load_seminar_snapshot,
)

SECTIONS: tuple[tuple[str, str], ...] = (
    ("overview", "Overview"),
    ("map", "Explore Map"),
    ("analyze", "Analyze"),
    ("optimize", "Optimize"),
)

WORKFLOW_STEPS: tuple[tuple[str, str, str], ...] = (
    ("study_area", "1. Explore Study Area", "map"),
    ("demand", "2. Understand Demand", "analyze"),
    ("gaps", "3. Identify Coverage Gaps", "optimize"),
    ("optimize", "4. Optimize Locations", "optimize"),
    ("results", "5. View Results", "optimize"),
)


def _inject_seminar_css() -> None:
    st.markdown(
        """
        <style>
        /* Hide cluttered 10-page default Streamlit multipage sidebar list; deep-dive links live in clean expander */
        [data-testid="stSidebarNav"] { display: none !important; }
        .main .block-container {
            max-width: 1460px;
            padding-top: 1.1rem;
            padding-left: 2rem;
            padding-right: 2rem;
        }
        .cm-nav-shell {
            background: rgba(16, 24, 32, 0.92);
            border: 1px solid rgba(148, 179, 198, 0.18);
            border-radius: 10px;
            padding: 10px 14px;
            margin-bottom: 10px;
        }
        .cm-wf-bar {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 6px;
            padding: 8px 12px;
            background: rgba(11, 18, 25, 0.9);
            border: 1px solid rgba(148, 179, 198, 0.14);
            border-radius: 8px;
            margin-bottom: 14px;
            font-size: 12px;
        }
        .cm-wf-step {
            padding: 3px 9px;
            border-radius: 999px;
            border: 1px solid rgba(148, 179, 198, 0.22);
            color: #9FB3C8;
            font-family: monospace;
            font-size: 11px;
        }
        .cm-wf-step.done {
            border-color: rgba(0, 229, 181, 0.5);
            background: rgba(0, 229, 181, 0.12);
            color: #00E5B5;
        }
        .cm-wf-step.active {
            border-color: rgba(0, 217, 255, 0.65);
            background: rgba(0, 217, 255, 0.14);
            color: #00D9FF;
            font-weight: 700;
        }
        .cm-wf-arrow { color: #546B7D; font-size: 11px; }
        .cm-card {
            background: #101820;
            border: 1px solid rgba(148, 179, 198, 0.18);
            border-radius: 10px;
            padding: 18px 20px;
            height: 100%;
        }
        .cm-card-kicker {
            font-family: monospace;
            font-size: 10.5px;
            letter-spacing: 0.12em;
            color: #00D9FF;
            text-transform: uppercase;
            margin-bottom: 4px;
        }
        .cm-card h3 {
            margin: 2px 0 8px;
            font-size: 17px;
            color: #F4F8FA;
        }
        .cm-card p {
            margin: 0;
            font-size: 13.5px;
            color: #A8BCC9;
            line-height: 1.6;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _init_state() -> None:
    st.session_state.setdefault("seminar_section", "overview")
    st.session_state.setdefault("pres_active", False)
    st.session_state.setdefault("pres_scene_idx", 0)
    st.session_state.setdefault("wf_completed", set())
    st.session_state.setdefault("seminar_opt_p", DEFAULT_DEMO_CONFIG["station_budget_p"])
    st.session_state.setdefault("seminar_opt_r", DEFAULT_DEMO_CONFIG["coverage_threshold_km"])
    st.session_state.setdefault("seminar_opt_sep", DEFAULT_DEMO_CONFIG["min_separation_km"])
    st.session_state.setdefault("seminar_opt_result", None)
    st.session_state.setdefault("seminar_opt_sig", None)
    st.session_state.setdefault("seminar_kmeans_k", DEFAULT_DEMO_CONFIG["clustering_k"])
    st.session_state.setdefault("seminar_kmeans_mode", DEFAULT_DEMO_CONFIG["clustering_mode"])


def _reset_demo_state() -> None:
    """Reset seminar demo controls & transient workflow state without touching original data."""
    st.session_state["seminar_section"] = "overview"
    st.session_state["pres_active"] = False
    st.session_state["pres_scene_idx"] = 0
    st.session_state["wf_completed"] = set()
    st.session_state["seminar_opt_p"] = DEFAULT_DEMO_CONFIG["station_budget_p"]
    st.session_state["seminar_opt_r"] = DEFAULT_DEMO_CONFIG["coverage_threshold_km"]
    st.session_state["seminar_opt_sep"] = DEFAULT_DEMO_CONFIG["min_separation_km"]
    st.session_state["seminar_opt_result"] = None
    st.session_state["seminar_opt_sig"] = None
    st.session_state["seminar_kmeans_k"] = DEFAULT_DEMO_CONFIG["clustering_k"]
    st.session_state["seminar_kmeans_mode"] = DEFAULT_DEMO_CONFIG["clustering_mode"]


def _render_sidebar_deep_dives(overview_url: str) -> None:
    with st.sidebar:
        st.markdown("### ⚡ ChargeMap")
        st.caption("4-Section Seminar Workspace")
        st.markdown(f"[🌐 Cinematic Overview ({overview_url}) ↗]({overview_url})")
        st.markdown(f"[🗺️ Full-Screen 3D Map ↗]({overview_url}/map3d)")
        st.divider()
        with st.expander("Advanced Technical Modules", expanded=False):
            st.caption("All detailed analytical studios remain preserved:")
            st.markdown(
                "- [2D Folium Infrastructure Map](/Infrastructure_Map)\n"
                "- [EV Demand Studio](/EV_Demand_Analysis)\n"
                "- [Distance & Similarity Studio](/Distance_Similarity_Analysis)\n"
                "- [Spatial Clustering Studio](/Spatial_Clustering)\n"
                "- [Charging Coverage Studio](/Charging_Coverage_Analysis)\n"
                "- [Full MCLP Optimization Studio](/Optimal_Charging_Location)\n"
                "- [Integrated Workflow & 17 Exports](/Integrated_Analysis)\n"
                "- [Real-World Data Quality & Sources](/Data_Quality_And_Sources)"
            )


def _render_top_nav_and_workflow() -> None:
    active_sec = str(st.session_state.get("seminar_section", "overview"))
    pres_active = bool(st.session_state.get("pres_active", False))

    # Row 1: Brand + Seminar Mode + Reset Demo (clean, zero ellipsis)
    hdr_brand, hdr_pres, hdr_reset = st.columns([2.1, 1.25, 0.85], gap="small")
    with hdr_brand:
        st.markdown(
            '<div style="padding-top:4px;font-weight:800;font-size:18px;letter-spacing:0.06em;'
            'white-space:nowrap;color:#F4F8FA;">'
            '⚡ CHARGE<span style="color:#00D9FF;">MAP</span>'
            '<span style="font-size:11px;font-weight:500;color:#6E8596;margin-left:10px;letter-spacing:0.04em;">'
            'TUMAKURU EV</span></div>',
            unsafe_allow_html=True,
        )
    with hdr_pres:
        if st.button(
            "✕ Exit Seminar" if pres_active else "🎬 Seminar Mode",
            key="seminar_pres_toggle",
            type="primary" if pres_active else "secondary",
            use_container_width=True,
        ):
            st.session_state["pres_active"] = not pres_active
            if st.session_state["pres_active"]:
                st.session_state["pres_scene_idx"] = 0
            st.rerun()
    with hdr_reset:
        if st.button("↺ Reset", key="seminar_reset_demo", use_container_width=True):
            _reset_demo_state()
            st.rerun()

    # Row 2: Strictly 4 Prominent Main Navigation Sections (cleanly readable at desktop, tablet & mobile)
    nav_cols = st.columns(4, gap="small")
    for i, (sec_key, sec_label) in enumerate(SECTIONS):
        with nav_cols[i]:
            is_cur = (not pres_active) and (active_sec == sec_key)
            if st.button(
                sec_label,
                key=f"nav_sec_{sec_key}",
                type="primary" if is_cur else "secondary",
                use_container_width=True,
            ):
                st.session_state["pres_active"] = False
                st.session_state["seminar_section"] = sec_key
                if sec_key == "map":
                    st.session_state["wf_completed"].add("study_area")
                elif sec_key == "analyze":
                    st.session_state["wf_completed"].add("demand")
                elif sec_key == "optimize":
                    st.session_state["wf_completed"].add("gaps")
                st.rerun()

    # Row 2: Connected 5-Step Workflow Progress Indicator (only outside Presentation Mode)
    if not pres_active:
        done: set[str] = set(st.session_state.get("wf_completed", set()))
        opt_res = st.session_state.get("seminar_opt_result")
        if opt_res is not None and opt_res.get("is_feasible"):
            done.update({"gaps", "optimize", "results"})

        pills: list[str] = []
        for idx, (step_key, step_label, target_sec) in enumerate(WORKFLOW_STEPS):
            cls = "done" if step_key in done else ("active" if active_sec == target_sec else "")
            prefix = "✓ " if step_key in done else ""
            pills.append(f'<span class="cm-wf-step {cls}">{prefix}{step_label}</span>')
            if idx < len(WORKFLOW_STEPS) - 1:
                pills.append('<span class="cm-wf-arrow">→</span>')
        st.markdown(f'<div class="cm-wf-bar">{"".join(pills)}</div>', unsafe_allow_html=True)


def _render_section_overview(snap: dict[str, Any], overview_url: str, live_metrics: dict[str, Any]) -> None:
    # Hero Banner (30-second clarity)
    st.markdown(
        f"""
        <div style="background:linear-gradient(140deg,#08121B,#101C26);border:1px solid rgba(0,217,255,0.34);
                    border-radius:12px;padding:28px 30px;margin-bottom:16px;">
            <div style="font-family:monospace;font-size:11px;letter-spacing:0.16em;color:#00E5B5;text-transform:uppercase;">
                TUMAKURU EV CHARGING INFRASTRUCTURE PLANNING &amp; OPTIMIZATION
            </div>
            <h1 style="margin:8px 0 8px;font-size:36px;line-height:1.1;color:#F4F8FA;">
                ChargeMap — Place EV Chargers Where Cities Need Them Most
            </h1>
            <p style="color:#B4C6D4;max-width:780px;font-size:15px;line-height:1.65;margin:0;">
                An integrated geospatial intelligence and mathematical optimization platform for
                <strong>Tumkur City Corporation ({snap['area_sqkm']} km²)</strong> — uniting real BEE charging
                locations, gridded population &amp; road accessibility, spatial demand analysis, and exact
                Maximum Coverage Location Optimization (MCLP).
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Primary CTA Row
    cta1, cta2, cta3, cta4 = st.columns([1.4, 1.4, 1.3, 1.0], gap="small")
    with cta1:
        if st.button("🗺️ Start Exploring →", key="overview_start_exploring", type="primary", use_container_width=True):
            st.session_state["seminar_section"] = "map"
            st.session_state["wf_completed"].add("study_area")
            st.rerun()
    with cta2:
        if st.button("🎬 Launch 10-Min Seminar Mode", key="overview_launch_pres", use_container_width=True):
            st.session_state["pres_active"] = True
            st.session_state["pres_scene_idx"] = 0
            st.rerun()
    with cta3:
        st.link_button("✨ Cinematic Overview ↗", overview_url, use_container_width=True)
    with cta4:
        demo_active = bool(st.session_state.get("judge_demo_active", False))
        if st.button(
            "✕ Exit Judge Demo" if demo_active else "🎯 Judge Demo",
            key="home_judge_demo_toggle",
            use_container_width=True,
        ):
            st.session_state["judge_demo_active"] = not demo_active
            st.session_state["judge_demo_idx"] = 0
            st.rerun()

    render_judge_demo_widget(st, live_metrics=live_metrics)

    # Problem Statement + Objective (2 concise cards)
    p_col, o_col = st.columns(2, gap="medium")
    with p_col:
        st.markdown(
            """
            <div class="cm-card">
                <div class="cm-card-kicker">Problem Statement</div>
                <h3>Uneven Urban EV Charging Coverage</h3>
                <p>Without data-driven site planning, public EV chargers cluster along a few main highways while
                residential and emerging commercial wards remain outside practical charging reach.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with o_col:
        st.markdown(
            """
            <div class="cm-card">
                <div class="cm-card-kicker">Objective</div>
                <h3>Evidence-Based, Optimal Station Placement</h3>
                <p>Map verified Tumakuru infrastructure, quantify demand &amp; coverage gaps across 315 500 m cells,
                and solve an exact MILP model to maximize newly covered demand under a realistic station budget.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("")

    # Meaningful Project Indicators (Real + Preserved Demo Scenario)
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Study Grid (Tumkur CC)", f"{snap['grid_cells']}", f"{snap['area_sqkm']} km² · 500 m")
    k2.metric("Real BEE Sites (Oct 2025)", f"{snap['real_bee_sites']}", f"{snap['real_bee_points']} points (unverified)")
    k3.metric("Demo Existing Stations", f"{snap['syn_stations']}", "Synthetic Demo")
    k4.metric("Candidate Locations", f"{snap['syn_candidates']}", "Screened · 0 Ready")
    k5.metric("Demo Scenario Status", "Generated" if live_metrics.get("synthetic_generated") else "Pending", "P=3 · R=2.0 km")

    st.info(
        "**Data Provenance Transparency:** ChargeMap pairs real Tumkur City Corporation GIS layers "
        f"(KGIS boundary, **{snap['real_bee_sites']}** BEE-listed municipal sites dated {snap['real_bee_snapshot_date']} "
        "with unverified operational status, WorldPop 2020, and 5,417 OSM road segments) with a clearly labelled "
        "**SYNTHETIC DEMONSTRATION** scenario (`12` stations, `40` candidates) for end-to-end optimization demonstration."
    )


def _render_section_explore_map(overview_url: str) -> None:
    st.session_state["wf_completed"].add("study_area")
    map3d_url = f"{overview_url}/map3d"

    h_l, h_r1, h_r2 = st.columns([3.0, 1.1, 1.1])
    with h_l:
        st.markdown("### 🗺️ Explore Tumakuru EV Infrastructure (2D / 3D Map)")
        st.caption(
            "Switch between **Mode A (Real BEE Locations)**, **Mode B (Real + Modelled Demand)**, and "
            "**Mode C (Synthetic Demo)** inside the map. Click any EV charging-pump marker to inspect its BI panel."
        )
    with h_r1:
        st.link_button("Open Full-Screen ↗", map3d_url, use_container_width=True)
    with h_r2:
        if st.button("Next: Analyze →", key="map_to_analyze_btn", type="primary", use_container_width=True):
            st.session_state["seminar_section"] = "analyze"
            st.session_state["wf_completed"].add("demand")
            st.rerun()

    components.iframe(map3d_url, height=740, scrolling=False)


def _render_section_analyze(snap: dict[str, Any]) -> None:
    st.session_state["wf_completed"].add("demand")
    tables = load_analyze_tables()

    h_l, h_r = st.columns([3.5, 1.2])
    with h_l:
        st.markdown("### 📊 Analyze Spatial Demand, Distance & Clusters")
        st.caption("Explore demand distribution, station proximity, area similarity, and spatial clusters in one clean view.")
    with h_r:
        if st.button("Next: Optimize →", key="analyze_to_opt_btn", type="primary", use_container_width=True):
            st.session_state["seminar_section"] = "optimize"
            st.session_state["wf_completed"].add("gaps")
            st.rerun()

    tab_dem, tab_ds, tab_clu = st.tabs(
        [
            "1 · Demand Distribution",
            "2 · Distance & Similarity",
            "3 · Spatial Clustering",
        ],
        key="seminar_analyze_tabs",
        on_change="rerun",
    )

    # --- Sub-step 1: Demand Distribution ---
    with tab_dem:
        ds_choice = st.radio(
            "Dataset View",
            options=["Real Data + Modelled Potential Proxy", "Synthetic Demonstration Demand"],
            horizontal=True,
            key="seminar_demand_source",
        )
        if ds_choice.startswith("Real"):
            st.warning(
                "**MODELLED POTENTIAL EV DEMAND — NOT OBSERVED CHARGING SESSIONS.** "
                "Transparently computed from 50% WorldPop 2020 population + 50% OSM road density across 315 Tumkur CC cells."
            )
            rw_df = tables["master_rw_df"]
            c1, c2, c3 = st.columns(3)
            c1.metric("WorldPop 2020 Total", f"{snap['worldpop_2020_total']:,}", "Area-weighted (315 cells)")
            c2.metric("Mean Proxy Score", f"{rw_df['potential_demand_proxy_score'].mean():.1f} / 100", "Modelled Potential")
            c3.metric("Peak Cell Proxy", f"{rw_df['potential_demand_proxy_score'].max():.1f} / 100", "Highest Potential Cell")

            fig = px.scatter(
                rw_df,
                x="population_estimate",
                y="osm_road_density_km_per_sqkm",
                color="potential_demand_proxy_score",
                color_continuous_scale="Tealgrn",
                hover_data=["cell_id", "proxy_demand_tier"],
                labels={
                    "population_estimate": "WorldPop 2020 Est. Residents",
                    "osm_road_density_km_per_sqkm": "OSM Road Density (km/km²)",
                    "potential_demand_proxy_score": "Proxy Score",
                },
            )
            fig = apply_chargemap_plotly_theme(fig, title="Population vs Road Density (Modelled Potential Demand Proxy)")
            fig.update_layout(height=380)
            st.plotly_chart(fig, use_container_width=True)
            st.caption("Cells in the upper-right combine dense population with high road connectivity — priority areas for charger screening.")
        else:
            st.info("**SYNTHETIC DEMONSTRATION DATA** — Deterministic 0–100 planning index across 315 Tumkur CC cells.")
            syn_df = tables["syn_demand_df"]
            c1, c2, c3 = st.columns(3)
            c1.metric("High-Demand Cells", f"{int((syn_df['demand_category'] == 'High').sum())}", "Score ≥ 65")
            c2.metric("Mean Demand Score", f"{syn_df['demand_score'].mean():.1f} / 100", "Synthetic Index")
            c3.metric("Total Cells", f"{len(syn_df)}", "500 m Grid")

            fig = px.histogram(
                syn_df,
                x="demand_score",
                color="demand_category",
                nbins=24,
                color_discrete_map={"High": "#FF6B6B", "Medium": "#00D9FF", "Low": "#475569"},
            )
            fig = apply_chargemap_plotly_theme(fig, title="Synthetic EV Demand Score Distribution (315 Cells)")
            fig.update_layout(height=380, xaxis_title="Synthetic Demand Score (0–100)", yaxis_title="Grid Cell Count")
            st.plotly_chart(fig, use_container_width=True)
            st.caption("Used as the controlled benchmark dataset for clustering, coverage, and MCLP optimization demonstrations.")

    # --- Sub-step 2: Distance & Similarity ---
    with tab_ds:
        st.caption("Select any Tumakuru grid cell to measure Haversine/UTM distance to nearest charging stations and find the most similar urban zones.")
        col_sel, col_adv = st.columns([2.2, 1.8])
        with col_sel:
            sel_cell = st.selectbox("Reference Grid Cell", options=tables["cell_ids"][:60], index=0, key="seminar_ds_cell")
        with col_adv:
            with st.expander("Advanced Settings", expanded=False):
                sim_metric = st.selectbox("Similarity Metric", options=["cosine", "pearson"], index=0, key="seminar_sim_metric")
                top_n = st.slider("Top Matches", min_value=3, max_value=10, value=5, key="seminar_ds_topn")

        res_ds = compute_cell_distance_and_similarity(sel_cell, similarity_metric=sim_metric, top_n=top_n)
        d_l, d_r = st.columns(2, gap="medium")
        with d_l:
            st.markdown(f"#### Nearest Stations to `{sel_cell}`")
            st.dataframe(res_ds["nearest_stations_df"], use_container_width=True, hide_index=True)
        with d_r:
            st.markdown(f"#### Most Similar Grid Cells ({sim_metric.title()})")
            st.dataframe(res_ds["similar_areas_df"], use_container_width=True, hide_index=True)

    # --- Sub-step 3: Spatial Clustering ---
    with tab_clu:
        st.caption("Group Tumakuru's 315 grid cells into coherent demand & spatial tiers using K-Means clustering.")
        c_ctrl, c_adv = st.columns([1.4, 2.0])
        with c_ctrl:
            k_val = st.slider("Number of Clusters (k)", min_value=2, max_value=8, value=int(st.session_state["seminar_kmeans_k"]), key="seminar_k_slider")
        with c_adv:
            with st.expander("Advanced Settings", expanded=False):
                clu_mode = st.selectbox(
                    "Clustering Mode",
                    options=["combined", "demand_profile", "geographical"],
                    index=0,
                    key="seminar_clu_mode_sel",
                )
                clu_scaler = st.selectbox("Feature Scaling", options=["standard", "minmax"], index=0, key="seminar_clu_scaler")

        clu_res = compute_seminar_kmeans(k=k_val, mode=clu_mode, scaler=clu_scaler)
        st.session_state["seminar_kmeans_k"] = k_val
        st.session_state["seminar_kmeans_mode"] = clu_mode

        m1, m2, m3 = st.columns(3)
        m1.metric("Active Clusters (k)", f"{clu_res['k']}", clu_res["mode"].replace("_", " ").title())
        m2.metric("Silhouette Score", f"{clu_res['silhouette']}" if clu_res["silhouette"] is not None else "N/A", "Cluster Separation")
        m3.metric("Cells Clustered", f"{len(clu_res['assignments_df'])}", "Tumkur CC Grid")

        c_chart, c_tbl = st.columns([1.3, 1.0], gap="medium")
        with c_chart:
            fig_clu = px.bar(
                clu_res["summary_df"],
                x="cluster_label",
                y="mean_demand",
                color="cells",
                color_continuous_scale="Teal",
                text="cells",
                labels={"cluster_label": "Cluster", "mean_demand": "Mean Demand Score", "cells": "Cells"},
            )
            fig_clu = apply_chargemap_plotly_theme(fig_clu, title="Mean Demand by Spatial Cluster (SYNTHETIC)")
            fig_clu.update_layout(height=340)
            st.plotly_chart(fig_clu, use_container_width=True)
        with c_tbl:
            st.markdown("#### Cluster Summary")
            st.dataframe(clu_res["summary_df"], use_container_width=True, hide_index=True)
            st.download_button(
                "⬇ Export Cluster Summary CSV",
                data=clu_res["summary_df"].to_csv(index=False).encode("utf-8"),
                file_name=f"chargemap_kmeans_k{k_val}_summary.csv",
                mime="text/csv",
                key="seminar_export_clusters_csv",
            )


def _render_section_optimize(snap: dict[str, Any]) -> None:
    st.session_state["wf_completed"].add("gaps")

    st.markdown("### 🎯 Optimize Charging Station Locations (MCLP)")
    st.caption(
        "Follow the connected decision workflow: inspect baseline coverage & underserved cells, configure station budget, "
        "run the exact PuLP + HiGHS MILP solver, and review baseline-vs-optimized impact alongside real-world feasibility."
    )

    # Step 1: Optimization Configuration (simple defaults upfront + Advanced Settings expander)
    cfg_l, cfg_m, cfg_r = st.columns([1.3, 1.3, 1.2], gap="medium")
    with cfg_l:
        p_budget = st.slider(
            "New Charging Stations Budget (P)",
            min_value=1,
            max_value=8,
            value=int(st.session_state["seminar_opt_p"]),
            key="seminar_opt_p_input",
        )
    with cfg_m:
        radius_km = st.slider(
            "Service Coverage Radius (km)",
            min_value=1.0,
            max_value=4.0,
            value=float(st.session_state["seminar_opt_r"]),
            step=0.5,
            key="seminar_opt_r_input",
        )
    with cfg_r:
        st.markdown("<div style='height:26px'></div>", unsafe_allow_html=True)
        run_clicked = st.button("▶ Run Optimization", key="seminar_run_opt_btn", type="primary", use_container_width=True)

    with st.expander("Advanced Settings (Solver & Constraints)", expanded=False):
        min_sep_km = st.slider(
            "Minimum Separation Between Selected Sites (km)",
            min_value=0.0,
            max_value=3.0,
            value=float(st.session_state["seminar_opt_sep"]),
            step=0.5,
            key="seminar_opt_sep_input",
        )
        time_limit = st.number_input("Solver Time Limit (seconds)", min_value=5, max_value=60, value=20, key="seminar_opt_tl")

    # Invalidate stale optimization results automatically if upstream parameters changed
    current_sig = (int(p_budget), float(radius_km), float(min_sep_km))
    if st.session_state.get("seminar_opt_sig") is not None and st.session_state["seminar_opt_sig"] != current_sig:
        st.session_state["seminar_opt_result"] = None
        st.session_state["seminar_opt_sig"] = None
        st.session_state["wf_completed"].discard("optimize")
        st.session_state["wf_completed"].discard("results")
        st.info("Configuration changed — previous optimization result cleared. Click **▶ Run Optimization** to solve the updated model.")

    st.session_state["seminar_opt_p"] = p_budget
    st.session_state["seminar_opt_r"] = radius_km
    st.session_state["seminar_opt_sep"] = min_sep_km

    # Baseline Coverage & Underserved Cells (Actual Coverage Engine)
    base = compute_seminar_baseline_and_feasibility(threshold_km=radius_km)

    st.markdown("#### 1. Baseline Coverage & Underserved Grid Cells")
    b1, b2, b3, b4 = st.columns(4)
    b1.metric("Demo Baseline Coverage", f"{base['cell_coverage_pct']}%", f"{base['covered_cells']}/{base['total_cells']} cells (SYN)")
    b2.metric("Underserved Cells", f"{base['uncovered_cells']} cells", f"Outside {radius_km} km")
    b3.metric("Eligible Candidates", f"{base['eligible_candidates']} sites", "Road-aligned (SYN)")
    b4.metric("Real BEE Ref. (2.0 km)", f"{snap['real_covered_pct']}%", f"{snap['real_covered_cells']}/{snap['grid_cells']} cells (18 sites)")

    with st.expander("Inspect Top Underserved Grid Cells & Candidate Feasibility Pool", expanded=False):
        u_l, u_r = st.columns(2, gap="medium")
        with u_l:
            st.markdown("**Top Underserved Cells (Highest Uncovered Demand)**")
            st.dataframe(base["underserved_top_df"], use_container_width=True, hide_index=True)
        with u_r:
            st.markdown("**Real-World Candidate Feasibility Screening (0/40 Construction-Ready)**")
            st.dataframe(
                base["feasibility_df"][
                    ["candidate_id", "feasibility_classification", "land_suitability_status", "electrical_feasibility_status", "nearest_osm_road_m"]
                ].head(10),
                use_container_width=True,
                hide_index=True,
            )

    # Execute actual MILP solver when requested
    if run_clicked:
        with st.spinner(f"Solving exact MILP Maximum Coverage Location Problem (P={p_budget}, R={radius_km} km) via PuLP + HiGHS…"):
            opt_res = execute_seminar_mclp(
                max_stations_p=p_budget,
                threshold_km=radius_km,
                min_separation_km=min_sep_km,
                time_limit_sec=float(time_limit),
            )
            st.session_state["seminar_opt_result"] = opt_res
            st.session_state["seminar_opt_sig"] = current_sig
            if opt_res["is_feasible"]:
                st.session_state["wf_completed"].update({"optimize", "results"})
            st.rerun()

    opt_res: dict[str, Any] | None = st.session_state.get("seminar_opt_result")
    st.markdown("#### 2. Optimization Results & Baseline Comparison")
    if opt_res is None:
        st.info(
            f"Ready to solve the exact **MCLP MILP** model (`P = {p_budget}` new stations, `R = {radius_km} km` radius). "
            "Click **▶ Run Optimization** above to compute real solver results."
        )
        return

    if not opt_res["is_feasible"]:
        st.error(f"Solver Status: **{opt_res['solver_status']}** — No feasible solution found under current constraints. Relax minimum separation or adjust P.")
        return

    # Results KPIs
    r1, r2, r3, r4 = st.columns(4)
    r1.metric("Solver Status", opt_res["solver_status"], f"{opt_res['runtime_sec']} s · Exact MILP")
    r2.metric("Optimized Cell Coverage", f"{opt_res['post_cell_pct']}%", f"+{opt_res['newly_covered_cells']} cells")
    r3.metric("Optimized Demand Wt", f"{opt_res['post_demand_pct']}%", f"from {opt_res['baseline_demand_pct']}%")
    r4.metric("Construction-Ready", f"{opt_res['feasibility_partition']['construction_ready_count']} / 40", "Land & BESCOM Unknown")

    res_l, res_r = st.columns([1.15, 1.0], gap="large")
    with res_l:
        fig = go.Figure(
            data=[
                go.Bar(
                    name="Baseline (12 Existing)",
                    x=["Cell Coverage (%)", "Demand-Weighted Coverage (%)"],
                    y=[opt_res["baseline_cell_pct"], opt_res["baseline_demand_pct"]],
                    marker_color="#64748B",
                ),
                go.Bar(
                    name=f"Optimized (+{opt_res['max_stations_p']} MCLP Sites)",
                    x=["Cell Coverage (%)", "Demand-Weighted Coverage (%)"],
                    y=[opt_res["post_cell_pct"], opt_res["post_demand_pct"]],
                    marker_color="#00E5B5",
                ),
            ]
        )
        fig = apply_chargemap_plotly_theme(fig, title="Baseline vs Optimized Coverage (SYNTHETIC DEMONSTRATION)")
        fig.update_layout(barmode="group", yaxis_range=[0, 105], height=330)
        st.plotly_chart(fig, use_container_width=True)

    with res_r:
        st.markdown(f"**Selected Optimal Locations ({len(opt_res['selected_candidate_ids'])})**")
        st.dataframe(opt_res["selected_candidates_df"], use_container_width=True, hide_index=True)
        st.download_button(
            "⬇ Export Optimal Sites CSV",
            data=opt_res["selected_candidates_df"].to_csv(index=False).encode("utf-8"),
            file_name=f"chargemap_mclp_p{opt_res['max_stations_p']}_selected.csv",
            mime="text/csv",
            key="seminar_export_opt_csv",
        )

    st.warning(
        f"**Final Interpretation:** Adding `{opt_res['max_stations_p']}` mathematically optimal stations "
        f"(`{', '.join(opt_res['selected_candidate_ids'])}`) increases coverage from **{opt_res['baseline_cell_pct']}%** "
        f"to **{opt_res['post_cell_pct']}%** (`+{opt_res['newly_covered_cells']}` newly covered cells) under the "
        f"`{opt_res['threshold_km']} km` model. {opt_res['feasibility_partition']['mathematical_optimal_preliminary_warning']}"
    )


def render_seminar_workspace() -> None:
    """Entry point for the unified 4-section ChargeMap presentation-first product."""
    inject_chargemap_design_system(st)
    _inject_seminar_css()
    _init_state()

    overview_port = int(os.environ.get("CHARGEMAP_OVERVIEW_PORT", "8500"))
    overview_url = f"http://127.0.0.1:{overview_port}"
    if "PYTEST_CURRENT_TEST" not in os.environ:
        try:
            from src.web.overview_app import ensure_overview_server_running

            ensure_overview_server_running(host="127.0.0.1", port=overview_port)
        except Exception:
            pass

    _render_sidebar_deep_dives(overview_url)
    _render_top_nav_and_workflow()

    if st.session_state.get("pres_active", False):
        render_presentation_mode()
        return

    snap = load_seminar_snapshot()
    sec = str(st.session_state.get("seminar_section", "overview"))
    if sec == "map":
        _render_section_explore_map(overview_url)
    elif sec == "analyze":
        _render_section_analyze(snap)
    elif sec == "optimize":
        _render_section_optimize(snap)
    else:
        payload = collect_overview_payload()
        _render_section_overview(snap, overview_url, payload["metrics"])
