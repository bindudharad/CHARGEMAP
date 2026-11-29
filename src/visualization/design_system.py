"""Unified ChargeMap visual design system, semantic badges, Plotly styling, and Guided Judge Demo Mode."""

from __future__ import annotations

import html
from typing import Any

from src.utils.config import STYLES_PATH

DESIGN_TOKENS: dict[str, str] = {
    "obsidian": "#080D12",
    "charcoal": "#101820",
    "slate": "#1B2933",
    "cyan": "#00D9FF",
    "teal": "#00E5B5",
    "amber": "#F59E0B",
    "red": "#EF4444",
    "blue": "#38BDF8",
    "grey": "#64748B",
    "soft_white": "#F4F8FA",
    "muted_text": "#91A3AF",
}

SEMANTIC_COLORS: dict[str, str] = {
    "primary": DESIGN_TOKENS["cyan"],
    "positive": DESIGN_TOKENS["teal"],
    "warning": DESIGN_TOKENS["amber"],
    "error": DESIGN_TOKENS["red"],
    "info": DESIGN_TOKENS["blue"],
    "inactive": DESIGN_TOKENS["grey"],
}

JUDGE_DEMO_SCENES: tuple[dict[str, str], ...] = (
    {
        "scene": "Scene 1 — The Problem",
        "title": "Why EV Charging Infrastructure Needs Geospatial Intelligence",
        "summary": (
            "Randomly placing EV chargers wastes capital and leaves high-demand urban corridors underserved. "
            "ChargeMap turns municipal boundaries, road geometry, population baselines, and charging inventories "
            "into a transparent, mathematically auditable decision platform."
        ),
        "page": "app.py",
        "page_label": "Overview Gateway",
        "metric_key": "problem",
    },
    {
        "scene": "Scene 2 — The Study Area",
        "title": "Verified Tumakuru City Corporation Boundary & 500m Metric Grid",
        "summary": (
            "Grounded in verified KGIS Tumkur City Corporation geometry (64.12 km², EPSG:32643 UTM Zone 43N) "
            "clipped into 315 uniform 500m spatial analysis cells with 5,417 cached OpenStreetMap road segments."
        ),
        "page": "pages/02_Infrastructure_Map.py",
        "page_label": "Open Infrastructure Map",
        "metric_key": "study_area",
    },
    {
        "scene": "Scene 3 — Understanding Demand & Real Provenance",
        "title": "Strict Separation of Verified Real Data, Modelled Proxies & Synthetic Prototypes",
        "summary": (
            "Integrates 18 verified BEE Oct 2025 charging sites inside Tumkur CC (66 district-wide), WorldPop 2020 "
            "area-weighted population (163,925 grid sum vs Census 2011 302,143), and transparent modelled demand proxies — "
            "while marking unavailable telemetry (observed kWh, VAHAN KA-06, BESCOM feeder headroom) honestly."
        ),
        "page": "pages/09_Data_Quality_And_Sources.py",
        "page_label": "Open Data Quality & Real Sources",
        "metric_key": "demand",
    },
    {
        "scene": "Scene 4 — Spatial Intelligence",
        "title": "Multi-Metric Distance & Demand-Profile Similarity Analysis",
        "summary": (
            "Compares Haversine, UTM Euclidean, Manhattan, and road-network distances alongside Cosine Similarity "
            "and Pearson Correlation to quantify both physical proximity and demand-profile likeness across zones."
        ),
        "page": "pages/04_Distance_Similarity_Analysis.py",
        "page_label": "Open Distance & Similarity Studio",
        "metric_key": "distance_similarity",
    },
    {
        "scene": "Scene 5 — Finding Patterns",
        "title": "Spatial & Demand-Profile Clustering (K-Means, DBSCAN, K-Medoids)",
        "summary": (
            "Detects dense EV demand corridors and comparable zone archetypes with Silhouette, Davies-Bouldin, "
            "Elbow diagnostics, DBSCAN noise isolation, and actual K-Medoids representative locations."
        ),
        "page": "pages/05_Spatial_Clustering.py",
        "page_label": "Open Spatial Clustering Studio",
        "metric_key": "clustering",
    },
    {
        "scene": "Scene 6 — Measuring Coverage",
        "title": "Charging Coverage & Underserved Gap Assessment",
        "summary": (
            "Quantifies count coverage, demand-weighted coverage, service-radius accessibility, and distance bands — "
            "supporting both the verified 18 real BEE sites (79.68% cells within 2 km Haversine) and the synthetic baseline."
        ),
        "page": "pages/06_Charging_Coverage_Analysis.py",
        "page_label": "Open Charging Coverage Studio",
        "metric_key": "coverage",
    },
    {
        "scene": "Scene 7 — Mathematical Optimization",
        "title": "Maximum Coverage Location Problem (MCLP) via PuLP MILP Solver",
        "summary": (
            "Solves an exact integer linear program under configurable station budgets, spacing constraints, and "
            "sensitivity curves — proving solver optimality and stepping through incremental station selection."
        ),
        "page": "pages/07_Optimal_Charging_Location.py",
        "page_label": "Open Optimal Location Studio (MCLP)",
        "metric_key": "optimization",
    },
    {
        "scene": "Scene 8 — Final Outcome & Integrated Workflow",
        "title": "End-to-End Auditable Planning Pipeline & Decision Exports",
        "summary": (
            "Connects Dataset Validation → Distance & Similarity → Clustering → Coverage → MCLP Optimization → "
            "Final Recommendations with explicit stage provenance, baseline-vs-optimized comparisons, and CSV/GeoJSON/PDF exports."
        ),
        "page": "pages/08_Integrated_Analysis.py",
        "page_label": "Open Integrated Analysis Workspace",
        "metric_key": "outcome",
    },
)


def inject_chargemap_design_system(st_mod: Any) -> None:
    """Inject the unified ChargeMap Obsidian-Cyan CSS design system into a Streamlit page."""
    if STYLES_PATH.exists():
        st_mod.markdown(
            f"<style>{STYLES_PATH.read_text(encoding='utf-8')}</style>",
            unsafe_allow_html=True,
        )


def render_studio_hero(
    st_mod: Any,
    kicker: str,
    title: str,
    subtitle: str,
    badges: list[tuple[str, str]] | None = None,
) -> None:
    """
    Render a cohesive obsidian-cyan studio header banner with optional semantic badges.

    Each badge tuple is `(label_with_icon, tone)` where tone is one of
    `'cyan' | 'teal' | 'amber' | 'red' | 'blue' | 'grey'`.
    """
    pills_html = ""
    if badges:
        pill_items = "".join(
            f'<span class="cm-pill cm-pill-{html.escape(tone)}">{html.escape(label)}</span>'
            for label, tone in badges
        )
        pills_html = f'<div class="cm-pill-row">{pill_items}</div>'

    st_mod.markdown(
        f"""
        <div class="cm-studio-banner">
            <div class="cm-kicker">{html.escape(kicker)}</div>
            <h1 class="cm-title">{html.escape(title)}</h1>
            <p class="cm-subtitle">{html.escape(subtitle)}</p>
            {pills_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def apply_chargemap_plotly_theme(fig: Any, title: str | None = None) -> Any:
    """Apply consistent obsidian-cyan ChargeMap styling to any Plotly figure."""
    layout_kwargs: dict[str, Any] = {
        "template": "plotly_dark",
        "paper_bgcolor": "rgba(16, 24, 32, 0.0)",
        "plot_bgcolor": "rgba(8, 13, 18, 0.72)",
        "font": {"family": "DM Sans, Inter, sans-serif", "color": DESIGN_TOKENS["soft_white"]},
        "xaxis": {"gridcolor": "rgba(145, 163, 175, 0.14)", "zerolinecolor": "rgba(0, 217, 255, 0.25)"},
        "yaxis": {"gridcolor": "rgba(145, 163, 175, 0.14)", "zerolinecolor": "rgba(0, 217, 255, 0.25)"},
        "legend": {
            "bgcolor": "rgba(16, 24, 32, 0.75)",
            "bordercolor": "rgba(0, 217, 255, 0.22)",
            "borderwidth": 1,
        },
        "margin": {"l": 44, "r": 24, "t": 54, "b": 44},
    }
    if title is not None:
        layout_kwargs["title"] = {"text": title, "font": {"size": 15, "color": DESIGN_TOKENS["soft_white"]}}
    fig.update_layout(**layout_kwargs)
    return fig


def render_judge_demo_widget(st_mod: Any, live_metrics: dict[str, Any] | None = None) -> None:
    """
    Render the optional, non-blocking Guided Judge Demonstration Mode bar in Streamlit.

    Preserves all user analysis state and navigates through Scenes 1..8 with live metrics.
    """
    if "judge_demo_active" not in st_mod.session_state:
        st_mod.session_state["judge_demo_active"] = False
    if "judge_demo_idx" not in st_mod.session_state:
        st_mod.session_state["judge_demo_idx"] = 0

    if not st_mod.session_state["judge_demo_active"]:
        return

    idx = int(st_mod.session_state["judge_demo_idx"]) % len(JUDGE_DEMO_SCENES)
    scene = JUDGE_DEMO_SCENES[idx]
    m = live_metrics or {}

    live_fact = ""
    if m:
        area_s = f"{m.get('area_sqkm', 64.12):.2f} km²" if m.get("area_sqkm") else "64.12 km²"
        cells_s = f"{m.get('grid_cells', 315):,}"
        real_st = m.get("real_municipal_sites")
        syn_st = m.get("synthetic_stations")
        parts = [f"Study Area: {area_s}", f"Grid: {cells_s} cells"]
        if real_st is not None:
            parts.append(f"Verified BEE Sites (Tumkur CC): {real_st}")
        if syn_st is not None:
            parts.append(f"Synthetic Prototype Stations: {syn_st}")
        live_fact = " · ".join(parts)

    st_mod.markdown(
        f"""
        <div class="cm-judge-panel">
            <div class="cm-kicker">🎯 GUIDED JUDGE DEMONSTRATION MODE · STEP {idx + 1} OF {len(JUDGE_DEMO_SCENES)}</div>
            <h3 style="margin:0 0 0.35rem 0;color:#F4F8FA;">{html.escape(scene['scene'])}: {html.escape(scene['title'])}</h3>
            <p style="margin:0 0 0.55rem 0;color:#91A3AF;font-size:0.93rem;line-height:1.5;">{html.escape(scene['summary'])}</p>
            {f'<div class="cm-pill cm-pill-teal">✓ Live Platform Metrics: {html.escape(live_fact)}</div>' if live_fact else ''}
        </div>
        """,
        unsafe_allow_html=True,
    )

    c_prev, c_next, c_jump, c_exit = st_mod.columns([1, 1, 2, 1])
    if c_prev.button("← Previous Scene", disabled=idx == 0, key=f"judge_prev_{idx}", use_container_width=True):
        st_mod.session_state["judge_demo_idx"] = max(0, idx - 1)
        st_mod.rerun()
    if c_next.button(
        "Next Scene →",
        disabled=idx >= len(JUDGE_DEMO_SCENES) - 1,
        type="primary",
        key=f"judge_next_{idx}",
        use_container_width=True,
    ):
        st_mod.session_state["judge_demo_idx"] = min(len(JUDGE_DEMO_SCENES) - 1, idx + 1)
        st_mod.rerun()
    with c_jump:
        try:
            st_mod.page_link(scene["page"], label=f"Launch {scene['page_label']}", icon="🚀")
        except Exception:
            st_mod.caption(f"Target module: `{scene['page']}`")
    if c_exit.button("✕ Exit Demo", key=f"judge_exit_{idx}", use_container_width=True):
        st_mod.session_state["judge_demo_active"] = False
        st_mod.rerun()
