"""Tests for projected circular buffer-union geographical area coverage."""

from __future__ import annotations

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.coverage.area_coverage_service import compute_geographical_area_coverage
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


def test_area_coverage_projected_union_and_edge_states() -> None:
    # 2 km x 2 km square in EPSG:32643 -> 4.0 km² study area
    boundary_proj = gpd.GeoDataFrame(
        [{"boundary_id": "B1", "name": "Test Box", "geometry": box(727000.0, 1475000.0, 729000.0, 1477000.0)}],
        crs=CRS_PROJECTED,
    )
    boundary_wgs = boundary_proj.to_crs(CRS_GEOGRAPHIC)

    # Two overlapping stations inside the box
    stns_proj = gpd.GeoDataFrame(
        [
            {"station_id": "S1", "geometry": gpd.points_from_xy([728000.0], [1476000.0])[0]},
            {"station_id": "S2", "geometry": gpd.points_from_xy([728200.0], [1476000.0])[0]},
        ],
        crs=CRS_PROJECTED,
    ).to_crs(CRS_GEOGRAPHIC)
    stns_proj["latitude"] = stns_proj.geometry.y
    stns_proj["longitude"] = stns_proj.geometry.x

    res = compute_geographical_area_coverage(boundary_wgs, stns_proj, radius_km=0.5, projected_crs=CRS_PROJECTED)
    assert res.available is True
    assert res.study_area_sqkm == pytest.approx(4.0, abs=0.01)
    assert res.covered_area_sqkm is not None
    # Union of two 0.5km circles (single circle pi*0.25=0.785, two separated ~1.57, overlapping < 1.57)
    assert 0.78 < res.covered_area_sqkm < 1.57
    assert res.covered_area_sqkm <= res.study_area_sqkm
    assert 0.0 < res.area_coverage_pct <= 100.0

    # Empty station set -> 0.0%
    res_empty = compute_geographical_area_coverage(boundary_wgs, pd.DataFrame(columns=["station_id", "latitude", "longitude"]), radius_km=1.0)
    assert res_empty.available is True
    assert res_empty.area_coverage_pct == 0.0
    assert res_empty.covered_area_sqkm == 0.0

    # Missing boundary -> available=False
    res_nobnd = compute_geographical_area_coverage(None, stns_proj, radius_km=1.0)
    assert res_nobnd.available is False

    # Geographic CRS rejected for projected area calculation
    with pytest.raises(AnalysisValidationError):
        compute_geographical_area_coverage(boundary_wgs, stns_proj, radius_km=1.0, projected_crs=CRS_GEOGRAPHIC)
