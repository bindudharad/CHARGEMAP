"""Smoke tests for Milestone 1 project foundation."""

from src.utils.config import PROJECT_ROOT, STYLES_PATH
from src.utils.constants import (
    APP_NAME,
    CRS_GEOGRAPHIC,
    CRS_PROJECTED,
    DEFAULT_GRID_SIZE_M,
    SUPPORTED_GRID_SIZES_M,
)


def test_core_dependencies_import() -> None:
    import folium  # noqa: F401
    import geopandas  # noqa: F401
    import networkx  # noqa: F401
    import numpy  # noqa: F401
    import pandas  # noqa: F401
    import plotly  # noqa: F401
    import pulp  # noqa: F401
    import pyproj  # noqa: F401
    import reportlab  # noqa: F401
    import requests  # noqa: F401
    import scipy  # noqa: F401
    import shapely  # noqa: F401
    import sklearn  # noqa: F401
    import streamlit  # noqa: F401
    import streamlit_folium  # noqa: F401


def test_foundation_constants_and_paths() -> None:
    assert APP_NAME == "CHARGEMAP"
    assert CRS_GEOGRAPHIC == "EPSG:4326"
    assert CRS_PROJECTED == "EPSG:32643"
    assert DEFAULT_GRID_SIZE_M == 500
    assert SUPPORTED_GRID_SIZES_M == (250, 500, 1000)
    assert PROJECT_ROOT.exists()
    assert STYLES_PATH.exists()
