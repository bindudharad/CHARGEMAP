"""Integration tests verifying Streamlit pages load and run without errors."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_app_home_renders_cleanly() -> None:
    at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=25)
    at.run()
    assert not at.exception
    assert len(at.info) >= 1
    metric_values = [m.value for m in at.metric]
    assert "Generated" in metric_values
    assert "315" in metric_values
    assert "12" in metric_values
    assert "40" in metric_values


def test_infrastructure_map_page_renders_cleanly() -> None:
    at = AppTest.from_file(
        str(PROJECT_ROOT / "pages" / "02_Infrastructure_Map.py"),
        default_timeout=30,
    )
    at.run()
    assert not at.exception
    # Top KPI strip renders 5 metrics (Study Area, Status, Resolution, Grid Cells, Clipped Area)
    assert len(at.metric) == 5
    metric_values = [m.value for m in at.metric]
    assert "315" in metric_values
    assert "64.12 km²" in metric_values


def test_ev_demand_analysis_page_renders_cleanly() -> None:
    at = AppTest.from_file(
        str(PROJECT_ROOT / "pages" / "03_EV_Demand_Analysis.py"),
        default_timeout=30,
    )
    at.run()
    assert not at.exception
    assert len(at.warning) >= 1  # Synthetic data prototype notice
    metric_values = [m.value for m in at.metric]
    assert "315" in metric_values
    assert "12" in metric_values
    assert "40" in metric_values
