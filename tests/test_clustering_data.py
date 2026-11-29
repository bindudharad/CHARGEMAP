"""Unit tests for clustering_data (joins, geometry checks, CRS, uniqueness)."""

from __future__ import annotations

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.clustering.clustering_data import (
    build_clustering_dataset,
    load_clustering_dataset,
)
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


def _mock_grid_and_demand():
    # Simple boxes near Tumakuru in EPSG:4326
    grid = gpd.GeoDataFrame(
        {
            "cell_id": ["C1", "C2", "C3"],
            "grid_size_m": [500, 500, 500],
            "geometry": [
                box(77.100, 13.340, 77.105, 13.345),
                box(77.105, 13.340, 77.110, 13.345),
                box(77.110, 13.340, 77.115, 13.345),
            ],
        },
        crs=CRS_GEOGRAPHIC,
    )
    demand = pd.DataFrame(
        {
            "cell_id": ["C1", "C2", "C3"],
            "zone_type": ["Commercial", "Mixed use", "Residential"],
            "ev_demand_proxy": [90.0, 60.0, 30.0],
            "population_proxy": [70.0, 65.0, 80.0],
            "commercial_activity": [95.0, 55.0, 20.0],
            "demand_score": [85.0, 60.0, 42.0],
            "demand_category": ["High", "Medium", "Medium"],
        }
    )
    return grid, demand


def test_build_clustering_dataset_prevents_duplicates_and_computes_utm() -> None:
    grid, demand = _mock_grid_and_demand()
    # Add a duplicate demand record for C2 to verify 1-row-per-cell aggregation
    dup_row = demand.iloc[[1]].copy()
    dup_row["ev_demand_proxy"] = 80.0
    demand_dup = pd.concat([demand, dup_row], ignore_index=True)

    ds = build_clustering_dataset(grid, demand_dup, projected_crs=CRS_PROJECTED)
    assert len(ds.merged_gdf) == 3
    assert ds.merged_gdf["cell_id"].is_unique
    assert str(ds.merged_gdf.crs) == CRS_GEOGRAPHIC
    assert "proj_x_m" in ds.merged_gdf.columns and "proj_y_m" in ds.merged_gdf.columns
    assert 700_000 < ds.merged_gdf["proj_x_m"].iloc[0] < 760_000
    assert ds.merged_gdf.loc[ds.merged_gdf["cell_id"] == "C2", "ev_demand_proxy"].iloc[0] == pytest.approx(70.0)
    assert len(ds.validation_notes) >= 1


def test_build_clustering_dataset_rejects_unprojected_crs_and_empty_grid() -> None:
    grid, demand = _mock_grid_and_demand()
    with pytest.raises(AnalysisValidationError, match="projected metric CRS"):
        build_clustering_dataset(grid, demand, projected_crs=CRS_GEOGRAPHIC)
    with pytest.raises(AnalysisValidationError):
        build_clustering_dataset(grid.iloc[0:0], demand)


def test_load_real_clustering_dataset_discovers_all_315_cells() -> None:
    ds = load_clustering_dataset()
    assert len(ds.merged_gdf) == 315
    assert ds.merged_gdf["cell_id"].is_unique
    assert len(ds.feature_report.available_features) == 7
    assert ds.projected_crs == CRS_PROJECTED
