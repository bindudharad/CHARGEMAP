"""ChargeMap — Streamlit application entry point & Cinematic Overview."""

from pathlib import Path
import sys

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.utils.constants import APP_NAME
from src.visualization.overview_renderer import render_overview_page

st.set_page_config(
    page_title=f"{APP_NAME} — EV Infrastructure Planning",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="collapsed",
)


def main() -> None:
    render_overview_page()


if __name__ == "__main__":
    main()
