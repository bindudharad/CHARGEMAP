"""HTML assembler and Streamlit integration gateway for the ChargeMap Overview."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import streamlit as st

from src.utils.config import ASSETS_DIR
from src.visualization.design_system import (
    inject_chargemap_design_system,
    render_judge_demo_widget,
)
from src.visualization.overview_metrics import collect_overview_payload
from src.visualization.overview_sections import build_overview_body_html

OVERVIEW_ASSETS_DIR = ASSETS_DIR / "overview"
VENDOR_DIR = OVERVIEW_ASSETS_DIR / "vendor"
FONTS_DIR = OVERVIEW_ASSETS_DIR / "fonts"


def _read_asset(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def build_overview_html(
    payload: dict[str, Any] | None = None,
    inline_assets: bool = True,
) -> str:
    """
    Assemble the complete dark-cyan, viewport-level HTML document for the ChargeMap Overview.

    When `inline_assets=False`, references static `/assets/...` paths served by `src/web/overview_app.py`.
    When `inline_assets=True`, embeds CSS and JS directly for self-contained offline inspection.
    """
    data = payload or collect_overview_payload()
    safe_json = json.dumps(data).replace("</", "<\\/")
    body_html = build_overview_body_html(data)

    if not inline_assets:
        head_assets = (
            '<link rel="stylesheet" href="/assets/fonts/fonts.css" />\n'
            '<link rel="stylesheet" href="/assets/vendor/leaflet.css" />\n'
            '<link rel="stylesheet" href="/assets/overview.css" />'
        )
        script_assets = (
            f"<script>window.__CHARGEMAP_DATA__ = {safe_json};</script>\n"
            '<script src="/assets/vendor/three.min.js"></script>\n'
            '<script src="/assets/vendor/gsap.min.js"></script>\n'
            '<script src="/assets/vendor/ScrollTrigger.min.js"></script>\n'
            '<script src="/assets/vendor/lenis.min.js"></script>\n'
            '<script src="/assets/vendor/leaflet.js"></script>\n'
            '<script src="/assets/hero_scene.js"></script>\n'
            '<script src="/assets/gallery.js"></script>\n'
            '<script src="/assets/map_preview.js"></script>\n'
            '<script src="/assets/scroll_animations.js"></script>'
        )
    else:
        overview_css = _read_asset(OVERVIEW_ASSETS_DIR / "overview.css")
        leaflet_css = _read_asset(VENDOR_DIR / "leaflet.css")
        three_js = _read_asset(VENDOR_DIR / "three.min.js")
        gsap_js = _read_asset(VENDOR_DIR / "gsap.min.js")
        scrolltrigger_js = _read_asset(VENDOR_DIR / "ScrollTrigger.min.js")
        lenis_js = _read_asset(VENDOR_DIR / "lenis.min.js")
        leaflet_js = _read_asset(VENDOR_DIR / "leaflet.js")
        hero_scene_js = _read_asset(OVERVIEW_ASSETS_DIR / "hero_scene.js")
        gallery_js = _read_asset(OVERVIEW_ASSETS_DIR / "gallery.js")
        map_preview_js = _read_asset(OVERVIEW_ASSETS_DIR / "map_preview.js")
        scroll_anim_js = _read_asset(OVERVIEW_ASSETS_DIR / "scroll_animations.js")

        head_assets = f"<style>\n{leaflet_css}\n{overview_css}\n</style>"
        script_assets = (
            f"<script>window.__CHARGEMAP_DATA__ = {safe_json};</script>\n"
            f"<script>{three_js}</script>\n"
            f"<script>{gsap_js}</script>\n"
            f"<script>{scrolltrigger_js}</script>\n"
            f"<script>{lenis_js}</script>\n"
            f"<script>{leaflet_js}</script>\n"
            f"<script>{hero_scene_js}</script>\n"
            f"<script>{gallery_js}</script>\n"
            f"<script>{map_preview_js}</script>\n"
            f"<script>{scroll_anim_js}</script>"
        )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<meta name="theme-color" content="#030507" />
<title>ChargeMap — Find the Demand. Measure the Distance. Place Chargers Smarter.</title>
{head_assets}
</head>
<body>
{body_html}
{script_assets}
</body>
</html>"""


def _is_running_under_pytest() -> bool:
    return "PYTEST_CURRENT_TEST" in os.environ


def render_overview_page() -> None:
    """
    Render the unified 4-section ChargeMap presentation-first product workspace
    (Overview, Explore Map, Analyze, Optimize + 7-Scene 10-Min Seminar Presentation Mode).
    """
    from src.web.seminar_workspace import render_seminar_workspace

    render_seminar_workspace()
    return
    inject_chargemap_design_system(st)
    payload = collect_overview_payload()
    m = payload["metrics"]

    overview_port = int(os.environ.get("CHARGEMAP_OVERVIEW_PORT", "8500"))
    overview_url = f"http://localhost:{overview_port}"
    if not _is_running_under_pytest():
        try:
            from src.web.overview_app import ensure_overview_server_running

            ensure_overview_server_running(host="127.0.0.1", port=overview_port)
        except Exception:
            pass

    hdr_l, hdr_r = st.columns([3.5, 1.0])
    with hdr_r:
        demo_active = bool(st.session_state.get("judge_demo_active", False))
        if st.button(
            "✕ Exit Judge Demo" if demo_active else "🎯 Start Judge Demo",
            key="home_judge_demo_toggle",
            use_container_width=True,
        ):
            st.session_state["judge_demo_active"] = not demo_active
            st.session_state["judge_demo_idx"] = 0
            st.rerun()
    render_judge_demo_widget(st, live_metrics=m)

    st.markdown(
        f"""
        <div style="background:linear-gradient(145deg,#04080c,#08131b);border:1px solid rgba(0,229,255,0.38);
                    border-radius:10px;padding:34px 32px;color:#f4f8fb;margin-bottom:20px;
                    box-shadow:0 20px 50px rgba(0,0,0,0.35);">
            <div style="font-family:monospace;font-size:11px;letter-spacing:0.18em;color:#00e5ff;text-transform:uppercase;">
                CHARGEMAP · FULL-VIEWPORT EXPERIENCE READY
            </div>
            <h1 style="margin:10px 0 8px;font-size:40px;line-height:1;letter-spacing:-0.02em;color:#ffffff;">
                FIND THE <span style="color:#00e5ff;">DEMAND.</span> MEASURE THE <span style="color:#00e5ff;">DISTANCE.</span>
            </h1>
            <p style="color:#b8c6d1;max-width:740px;font-size:15px;line-height:1.65;margin-bottom:22px;">
                To preserve true viewport-level GSAP ScrollTrigger pinning, Lenis smooth scrolling, and Three.js depth
                without nested iframe scrollbars, the ChargeMap Cinematic Overview runs as a dedicated full-screen
                webpage connected directly to Tumakuru GIS &amp; synthetic datasets.
            </p>
            <a href="{overview_url}" target="_blank" rel="noopener noreferrer"
               style="display:inline-flex;align-items:center;gap:10px;padding:12px 22px;border-radius:6px;
                      border:1px solid #00e5ff;background:rgba(0,229,255,0.14);color:#ffffff;
                      font-family:monospace;font-size:13px;font-weight:700;letter-spacing:0.1em;
                      text-decoration:none;text-transform:uppercase;">
                Launch Full-Screen Cinematic Overview ({overview_url}) ↗
            </a>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.info(
        "Prototype Notice: ChargeMap combines real geographical reference layers "
        "(KGIS Tumakuru City Corporation boundary & OpenStreetMap roads) with explicitly "
        "labelled SYNTHETIC EV demand, charging station, and candidate location datasets."
    )

    if m["synthetic_generated"]:
        c1, c2, c3, c4, c5, c6 = st.columns(6)
        c1.metric("Synthetic Datasets", "Generated")
        c2.metric("Demand Records", f"{m['demand_records']:,}")
        c3.metric("Synthetic Stations", f"{m['synthetic_stations']:,}")
        c4.metric("Candidate Sites", f"{m['candidate_sites']:,}")
        c5.metric("High-Demand Cells", f"{m['high_demand_cells']:,}")
        c6.metric("Seed / Grid", f"{m['random_seed']} / {m['grid_size_m']}m")
    else:
        st.warning(
            "Synthetic EV datasets have not been generated yet. Open EV Demand Analysis "
            "to generate a reproducible scenario."
        )

    nav1, nav2, nav3, nav4, nav5, nav6, nav7, nav8 = st.columns(8)
    with nav1:
        try:
            st.page_link("pages/02_Infrastructure_Map.py", label="Open Infrastructure Map", icon="🗺️")
        except Exception:
            st.markdown("[🗺️ Open Infrastructure Map](pages/02_Infrastructure_Map.py)")
    with nav2:
        try:
            st.page_link("pages/03_EV_Demand_Analysis.py", label="Open EV Demand Analysis", icon="⚡")
        except Exception:
            st.markdown("[⚡ Open EV Demand Analysis](pages/03_EV_Demand_Analysis.py)")
    with nav3:
        try:
            st.page_link(
                "pages/04_Distance_Similarity_Analysis.py",
                label="Open Distance & Similarity Studio",
                icon="📐",
            )
        except Exception:
            st.markdown("[📐 Open Distance & Similarity Studio](pages/04_Distance_Similarity_Analysis.py)")
    with nav4:
        try:
            st.page_link(
                "pages/05_Spatial_Clustering.py",
                label="Open Spatial Clustering Studio",
                icon="🧩",
            )
        except Exception:
            st.markdown("[🧩 Open Spatial Clustering Studio](pages/05_Spatial_Clustering.py)")
    with nav5:
        try:
            st.page_link(
                "pages/06_Charging_Coverage_Analysis.py",
                label="Open Charging Coverage Studio",
                icon="📡",
            )
        except Exception:
            st.markdown("[📡 Open Charging Coverage Studio](pages/06_Charging_Coverage_Analysis.py)")
    with nav6:
        try:
            st.page_link(
                "pages/07_Optimal_Charging_Location.py",
                label="Open Optimal Location Studio",
                icon="🎯",
            )
        except Exception:
            st.markdown("[🎯 Open Optimal Location Studio](pages/07_Optimal_Charging_Location.py)")
    with nav7:
        try:
            st.page_link(
                "pages/08_Integrated_Analysis.py",
                label="Open Integrated Workspace",
                icon="🧭",
            )
        except Exception:
            st.markdown("[🧭 Open Integrated Workspace](pages/08_Integrated_Analysis.py)")
    with nav8:
        try:
            st.page_link(
                "pages/09_Data_Quality_And_Sources.py",
                label="Open Data Quality Studio",
                icon="🛡️",
            )
        except Exception:
            st.markdown("[🛡️ Open Data Quality Studio](pages/09_Data_Quality_And_Sources.py)")
