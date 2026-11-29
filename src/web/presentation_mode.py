"""Dedicated 7-Scene 10-Minute Classroom Seminar Presentation Mode for ChargeMap.

Strictly isolated from the user's normal analytical workspace (`pres_*` session state keys).
Uses actual live Tumakuru datasets, live embedded 3D map modes, and real PuLP + HiGHS MILP
solver outputs — never pre-scripted or fabricated results.
"""

from __future__ import annotations

import os
from typing import Any

import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

from src.visualization.design_system import apply_chargemap_plotly_theme
from src.web.seminar_data import (
    DEFAULT_DEMO_CONFIG,
    compute_seminar_baseline_and_feasibility,
    execute_seminar_mclp,
    load_seminar_snapshot,
)

PRESENTATION_SCENES: tuple[dict[str, str], ...] = (
    {
        "num": "1",
        "title": "The EV Charging Problem",
        "duration": "~1 min",
        "goal": "Introduce why naive EV station placement creates urban coverage gaps and what ChargeMap solves.",
    },
    {
        "num": "2",
        "title": "Tumakuru Study Area",
        "duration": "~1.5 min",
        "goal": "Show the verified KGIS Tumkur City Corporation boundary (64.12 km², 315 500 m cells) in 3D.",
    },
    {
        "num": "3",
        "title": "Existing EV Infrastructure",
        "duration": "~1.5 min",
        "goal": "Inspect the 18 real BEE-listed municipal charging locations using custom EV pump symbols.",
    },
    {
        "num": "4",
        "title": "Understanding Demand",
        "duration": "~1.5 min",
        "goal": "Explore modelled potential EV demand (WorldPop 2020 + OSM road density — clearly labelled non-observed).",
    },
    {
        "num": "5",
        "title": "Identifying Coverage Gaps",
        "duration": "~1.5 min",
        "goal": "Quantify existing 2.0 km coverage and pinpoint underserved grid cells needing new stations.",
    },
    {
        "num": "6",
        "title": "Optimization (MCLP)",
        "duration": "~1.5 min",
        "goal": "Run the real PuLP + HiGHS MILP Maximum Coverage Location Problem to select optimal new sites.",
    },
    {
        "num": "7",
        "title": "Final Results & Feasibility",
        "duration": "~1.5 min",
        "goal": "Compare Baseline vs Optimized coverage and separate mathematical optimality from real-world feasibility.",
    },
)


def _map3d_url(mode: str) -> str:
    port = int(os.environ.get("CHARGEMAP_OVERVIEW_PORT", "8500"))
    return f"http://127.0.0.1:{port}/map3d?mode={mode}"


def render_presentation_mode() -> None:
    """Render the self-contained 7-scene 10-minute Seminar Presentation Mode."""
    idx = int(st.session_state.get("pres_scene_idx", 0))
    idx = max(0, min(len(PRESENTATION_SCENES) - 1, idx))
    scene = PRESENTATION_SCENES[idx]
    total = len(PRESENTATION_SCENES)
    snap = load_seminar_snapshot()

    # Top Presentation Control Strip
    st.markdown(
        f"""
        <div style="background:linear-gradient(135deg,#0B1620,#101C26);border:1px solid rgba(0,217,255,0.42);
                    border-radius:10px;padding:14px 18px;margin-bottom:14px;">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
                <div>
                    <span style="font-family:monospace;font-size:11px;letter-spacing:0.12em;color:#00E5B5;text-transform:uppercase;">
                        🎬 10-MINUTE SEMINAR PRESENTATION MODE · SCENE {idx + 1} OF {total} ({scene['duration']})
                    </span>
                    <h2 style="margin:4px 0 2px;font-size:24px;color:#F4F8FA;">
                        {scene['num']}. {scene['title']}
                    </h2>
                    <div style="font-size:13px;color:#A8BCC9;">{scene['goal']}</div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.progress((idx + 1) / total)

    nav_l, nav_m, nav_r = st.columns([1.2, 2.2, 1.2])
    with nav_l:
        if st.button("← Previous Scene", key="pres_prev_btn", disabled=(idx == 0), use_container_width=True):
            st.session_state["pres_scene_idx"] = max(0, idx - 1)
            st.rerun()
    with nav_m:
        if st.button("✕ Exit Presentation Mode", key="pres_exit_btn", use_container_width=True):
            st.session_state["pres_active"] = False
            st.rerun()
    with nav_r:
        next_lbl = "Finish & Return ✓" if idx == total - 1 else "Next Scene →"
        if st.button(next_lbl, key="pres_next_btn", type="primary", use_container_width=True):
            if idx == total - 1:
                st.session_state["pres_active"] = False
            else:
                st.session_state["pres_scene_idx"] = min(total - 1, idx + 1)
            st.rerun()

    st.markdown("---")

    # -------------------------------------------------------------------------
    # SCENE 1 — THE EV CHARGING PROBLEM
    # -------------------------------------------------------------------------
    if idx == 0:
        c1, c2 = st.columns(2, gap="large")
        with c1:
            st.markdown(
                """
                <div style="background:#101820;border:1px solid rgba(148,179,198,0.2);border-radius:10px;padding:22px;">
                    <div style="font-family:monospace;font-size:11px;color:#00D9FF;letter-spacing:0.1em;">THE CHALLENGE</div>
                    <h3 style="margin:6px 0 10px;color:#F4F8FA;">Why Ad-Hoc EV Charger Placement Fails</h3>
                    <p style="color:#A8BCC9;font-size:14px;line-height:1.65;">
                        Rapid EV adoption in emerging Tier-2 Indian cities like <strong>Tumakuru</strong> requires
                        strategic public charging infrastructure. Placing chargers without spatial analysis leads to
                        clustered overlap in a few corridors while leaving outer residential and arterial wards underserved.
                    </p>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with c2:
            st.markdown(
                """
                <div style="background:#101820;border:1px solid rgba(0,229,181,0.3);border-radius:10px;padding:22px;">
                    <div style="font-family:monospace;font-size:11px;color:#00E5B5;letter-spacing:0.1em;">OUR SOLUTION · CHARGEMAP</div>
                    <h3 style="margin:6px 0 10px;color:#F4F8FA;">GIS Intelligence + Exact Mathematical Optimization</h3>
                    <p style="color:#A8BCC9;font-size:14px;line-height:1.65;">
                        ChargeMap combines verified municipal GIS boundaries, real BEE charging registers, gridded
                        population &amp; road accessibility, spatial analysis, and an exact <strong>Maximum Coverage
                        Location Problem (MCLP)</strong> solver to recommend high-impact charger sites transparently.
                    </p>
                </div>
                """,
                unsafe_allow_html=True,
            )
        st.markdown("")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Study Area", f"{snap['area_sqkm']} km²", "Tumkur City Corp. (KGIS)")
        m2.metric("Analytical Grid", f"{snap['grid_cells']} cells", "500 m · EPSG:32643")
        m3.metric("Real BEE Sites", f"{snap['real_bee_sites']}", f"{snap['real_bee_points']} points (Oct 2025)")
        m4.metric("Optimization Engine", "PuLP + HiGHS", "Exact MILP MCLP")

    # -------------------------------------------------------------------------
    # SCENE 2 — TUMAKURU STUDY AREA
    # -------------------------------------------------------------------------
    elif idx == 1:
        st.info(
            f"**Verified Municipal Boundary:** {snap['study_area_name']} ({snap['area_sqkm']} km²) partitioned into "
            f"**{snap['grid_cells']}** metric 500 m × 500 m cells (`EPSG:32643`) with **{snap['osm_road_segments']:,}** "
            "cached OpenStreetMap road segments."
        )
        components.iframe(_map3d_url("real_locations"), height=620, scrolling=False)

    # -------------------------------------------------------------------------
    # SCENE 3 — EXISTING EV INFRASTRUCTURE
    # -------------------------------------------------------------------------
    elif idx == 2:
        st.info(
            f"**Real BEE Register ({snap['real_bee_snapshot_date']}):** Showing all **{snap['real_bee_sites']}** "
            f"validated municipal charging locations ({snap['real_bee_points']} charging points) using custom EV "
            "charging-pump symbols. **Click any station on the map** to inspect its operator, address, connectors, "
            "unverified operational status, and local geographic BI."
        )
        components.iframe(_map3d_url("real_locations"), height=640, scrolling=False)

    # -------------------------------------------------------------------------
    # SCENE 4 — UNDERSTANDING DEMAND
    # -------------------------------------------------------------------------
    elif idx == 3:
        st.warning(
            "**MODELLED POTENTIAL EV DEMAND — NOT OBSERVED CHARGING SESSIONS.** "
            f"Derived transparently from 50% WorldPop 2020 ({snap['worldpop_2020_total']:,} est. residents) + "
            "50% OSM Road Density across 315 Tumkur CC cells. Observed charging kWh/sessions are not publicly available."
        )
        rw_df = snap["master_rw_df"]
        col_l, col_r = st.columns([1.4, 1.0], gap="large")
        with col_l:
            components.iframe(_map3d_url("real_modelled"), height=540, scrolling=False)
        with col_r:
            fig = go.Figure(
                data=[
                    go.Histogram(
                        x=rw_df["potential_demand_proxy_score"].dropna(),
                        nbinsx=20,
                        marker_color="#00D9FF",
                        opacity=0.85,
                    )
                ]
            )
            fig = apply_chargemap_plotly_theme(
                fig,
                title="Modelled Potential Demand Proxy Distribution (315 Cells)",
            )
            fig.update_layout(
                xaxis_title="Potential Demand Proxy Score (0–100)",
                yaxis_title="Grid Cell Count",
                height=360,
            )
            st.plotly_chart(fig, use_container_width=True)
            st.caption(
                f"Mean Proxy Score: **{rw_df['potential_demand_proxy_score'].mean():.1f}/100** · "
                f"Max: **{rw_df['potential_demand_proxy_score'].max():.1f}/100** (Proxy only, not measured charging sessions)."
            )

    # -------------------------------------------------------------------------
    # SCENE 5 — IDENTIFYING COVERAGE GAPS
    # -------------------------------------------------------------------------
    elif idx == 4:
        base = compute_seminar_baseline_and_feasibility(threshold_km=DEFAULT_DEMO_CONFIG["coverage_threshold_km"])
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Real BEE Coverage (2 km)", f"{snap['real_covered_cells']} / {snap['grid_cells']}", f"{snap['real_covered_pct']}% cells")
        c2.metric("Real BEE Uncovered Gaps", f"{snap['real_uncovered_cells']} cells", "Outside 2.0 km")
        c3.metric("Demo Baseline Coverage", f"{base['covered_cells']} / {base['total_cells']}", f"{base['demand_coverage_pct']}% demand wt (SYN)")
        c4.metric("Demo Underserved Cells", f"{base['uncovered_cells']} cells", "Target for MCLP")

        st.markdown("#### Highest-Priority Underserved Grid Cells (Synthetic Demo Scenario · 2.0 km Threshold)")
        st.dataframe(base["underserved_top_df"], use_container_width=True, hide_index=True)

    # -------------------------------------------------------------------------
    # SCENE 6 — OPTIMIZATION (MCLP)
    # -------------------------------------------------------------------------
    elif idx == 5:
        st.caption(
            "**SYNTHETIC DEMONSTRATION DATA** — Executes the real PuLP + HiGHS MILP Maximum Coverage Location Problem "
            "(budget `P = 3` new stations, `R = 2.0 km` threshold) across 40 eligible candidate locations."
        )
        if st.button("▶ Run Live MCLP Optimization (P=3, R=2.0 km)", key="pres_run_mclp_btn", type="primary"):
            with st.spinner("Solving exact MILP Maximum Coverage Location Problem via PuLP + HiGHS…"):
                st.session_state["pres_mclp_result"] = execute_seminar_mclp(
                    max_stations_p=DEFAULT_DEMO_CONFIG["station_budget_p"],
                    threshold_km=DEFAULT_DEMO_CONFIG["coverage_threshold_km"],
                )

        res: dict[str, Any] | None = st.session_state.get("pres_mclp_result")
        if res is None:
            with st.spinner("Computing verified live MCLP solution for Scene 6…"):
                res = execute_seminar_mclp(
                    max_stations_p=DEFAULT_DEMO_CONFIG["station_budget_p"],
                    threshold_km=DEFAULT_DEMO_CONFIG["coverage_threshold_km"],
                )
                st.session_state["pres_mclp_result"] = res

        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Solver Status", res["solver_status"], res["solver_name"].split("(")[0].strip())
        k2.metric("Selected Sites", ", ".join(res["selected_candidate_ids"]))
        k3.metric("Newly Covered Cells", f"+{res['newly_covered_cells']} cells")
        k4.metric("Solver Runtime", f"{res['runtime_sec']} s", "Exact MILP")

        st.markdown("#### Selected Optimal Candidate Locations")
        st.dataframe(res["selected_candidates_df"], use_container_width=True, hide_index=True)

    # -------------------------------------------------------------------------
    # SCENE 7 — FINAL RESULTS & FEASIBILITY
    # -------------------------------------------------------------------------
    else:
        res = st.session_state.get("pres_mclp_result")
        if res is None:
            with st.spinner("Loading verified MCLP results…"):
                res = execute_seminar_mclp(
                    max_stations_p=DEFAULT_DEMO_CONFIG["station_budget_p"],
                    threshold_km=DEFAULT_DEMO_CONFIG["coverage_threshold_km"],
                )
                st.session_state["pres_mclp_result"] = res

        r1, r2, r3, r4 = st.columns(4)
        r1.metric("Baseline Coverage", f"{res['baseline_cell_pct']}%", f"{res['baseline_covered_cells']}/{res['total_cells']} cells")
        r2.metric("Optimized Coverage", f"{res['post_cell_pct']}%", f"+{res['newly_covered_cells']} cells")
        r3.metric("Demand-Weighted Gain", f"{res['post_demand_pct']}%", f"from {res['baseline_demand_pct']}%")
        r4.metric("Construction-Ready", f"{res['feasibility_partition']['construction_ready_count']} / 40", "Awaiting Land & BESCOM")

        fig = go.Figure(
            data=[
                go.Bar(
                    name="Baseline (12 Existing)",
                    x=["Cell Coverage (%)", "Demand-Weighted Coverage (%)"],
                    y=[res["baseline_cell_pct"], res["baseline_demand_pct"]],
                    marker_color="#64748B",
                ),
                go.Bar(
                    name=f"Optimized (+{res['max_stations_p']} MCLP Sites)",
                    x=["Cell Coverage (%)", "Demand-Weighted Coverage (%)"],
                    y=[res["post_cell_pct"], res["post_demand_pct"]],
                    marker_color="#00E5B5",
                ),
            ]
        )
        fig = apply_chargemap_plotly_theme(fig, title="Baseline vs Optimized Coverage (SYNTHETIC DEMONSTRATION)")
        fig.update_layout(barmode="group", yaxis_range=[0, 105], height=340)
        st.plotly_chart(fig, use_container_width=True)

        st.warning(
            "**Scientific & Feasibility Conclusion:** The MCLP solver proves that adding "
            f"`{res['max_stations_p']}` optimally placed stations (`{', '.join(res['selected_candidate_ids'])}`) "
            f"raises coverage from **{res['baseline_cell_pct']}%** to **{res['post_cell_pct']}%** under the 2.0 km model. "
            "However, mathematical optimality is **preliminary** — real-world construction requires municipal land parcel "
            "clearance, BESCOM 11 kV/33 kV feeder headroom verification, and official cost quotations."
        )
