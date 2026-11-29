"""ChargeMap — 3D EV Infrastructure Intelligence Map (Streamlit Gateway & Embedded View)."""

from __future__ import annotations

import os
from pathlib import Path
import sys

import streamlit as st
import streamlit.components.v1 as components

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.utils.constants import APP_NAME

st.set_page_config(
    page_title=f"3D EV Intelligence Map — {APP_NAME}",
    page_icon="🌐",
    layout="wide",
    initial_sidebar_state="collapsed",
)


def main() -> None:
    overview_port = int(os.environ.get("CHARGEMAP_OVERVIEW_PORT", "8500"))
    map3d_url = f"http://127.0.0.1:{overview_port}/map3d"

    if "PYTEST_CURRENT_TEST" not in os.environ:
        try:
            from src.web.overview_app import ensure_overview_server_running

            ensure_overview_server_running(host="127.0.0.1", port=overview_port)
        except Exception:
            pass

    c1, c2 = st.columns([3.5, 1.5])
    with c1:
        st.markdown("### 🌐 Tumakuru 3D EV Infrastructure Intelligence Map")
        st.caption(
            "Interactive MapLibre GL 3D map with custom EV charging-pump markers, per-station BI "
            "intelligence drawers, 6 analytical modes, and automatic Leaflet 2D fallback."
        )
    with c2:
        st.markdown(
            f'<div style="text-align:right;padding-top:10px;">'
            f'<a href="{map3d_url}" target="_blank" rel="noopener noreferrer" '
            f'style="display:inline-block;padding:8px 14px;border-radius:6px;background:#080D12;'
            f'border:1px solid #00D9FF;color:#00D9FF;text-decoration:none;font-weight:600;font-size:13px;">'
            f"Open Full-Screen 3D Map ↗</a></div>",
            unsafe_allow_html=True,
        )

    components.iframe(map3d_url, height=780, scrolling=False)


if __name__ == "__main__":
    main()
