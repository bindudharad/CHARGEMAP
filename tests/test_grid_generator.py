"""Offline unit tests for the metre-based square grid generator."""

from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import Polygon

from src.geospatial.grid_generator import (
    generate_study_grid,
    grid_attributes_csv_bytes,
    grid_geojson_bytes,
    save_grid_outputs,
)
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


def _synthetic_test_polygon_gdf() -> gpd.GeoDataFrame:
    # Synthetic 2 km x 2 km square aligned to 500 m multiples in UTM Zone 43N (test-only)
    poly = Polygon(
        [
            (727000, 1475000),
            (729000, 1475000),
            (729000, 1477000),
            (727000, 1477000),
            (727000, 1475000),
        ]
    )
    return gpd.GeoDataFrame({"name": ["SyntheticTestArea"]}, geometry=[poly], crs=CRS_PROJECTED)


@pytest.mark.parametrize(
    ("grid_size_m", "expected_cells"),
    [
        (250, 64),   # 8 x 8 cells in 2km x 2km
        (500, 16),   # 4 x 4 cells in 2km x 2km
        (1000, 4),   # 2 x 2 cells in 2km x 2km
    ],
)
def test_grid_resolutions_and_areas(grid_size_m: int, expected_cells: int) -> None:
    boundary = _synthetic_test_polygon_gdf()
    grid = generate_study_grid(boundary, grid_size_m=grid_size_m)

    assert len(grid) == expected_cells
    assert str(grid.crs) == CRS_GEOGRAPHIC
    assert grid["cell_id"].is_unique
    assert (grid["area_sqm"] > 0).all()
    assert (grid["area_sqkm"] > 0).all()
    assert pytest.approx(grid["area_sqkm"].sum(), rel=1e-4) == 4.0

    # Verify ID prefix format and row/col presence
    assert all(cid.startswith(f"TMK_{grid_size_m}_R") for cid in grid["cell_id"])
    assert (grid["row_index"] >= 1).all()
    assert (grid["column_index"] >= 1).all()


def test_clipped_cells_stay_within_boundary_and_centroids_valid() -> None:
    # Non-aligned diamond/diagonal polygon to exercise clipping on boundary edges
    diamond = Polygon(
        [
            (728000, 1475000),
            (729200, 1476200),
            (728000, 1477400),
            (726800, 1476200),
            (728000, 1475000),
        ]
    )
    boundary = gpd.GeoDataFrame({"name": ["DiamondTest"]}, geometry=[diamond], crs=CRS_PROJECTED)
    grid = generate_study_grid(boundary, grid_size_m=500)

    grid_proj = grid.to_crs(CRS_PROJECTED)
    # No cell geometry extends outside the study-area polygon beyond numerical tolerance (1e-3 m)
    buffered_boundary = diamond.buffer(1e-3)
    assert all(buffered_boundary.covers(geom) for geom in grid_proj.geometry)

    # Centroids must fall within valid WGS84 Tumakuru-vicinity bounds
    assert grid["centroid_latitude"].between(13.0, 14.0).all()
    assert grid["centroid_longitude"].between(76.8, 77.5).all()

    # Clipped boundary cells should have total area equal to diamond area (2.88 sq km)
    expected_sqkm = diamond.area / 1_000_000.0
    assert pytest.approx(grid["area_sqkm"].sum(), rel=1e-4) == expected_sqkm


def test_deterministic_cell_ids() -> None:
    boundary = _synthetic_test_polygon_gdf()
    g1 = generate_study_grid(boundary, grid_size_m=500)
    g2 = generate_study_grid(boundary.to_crs(CRS_GEOGRAPHIC), grid_size_m=500)
    assert list(g1["cell_id"]) == list(g2["cell_id"])


def test_unsupported_grid_size_raises() -> None:
    boundary = _synthetic_test_polygon_gdf()
    with pytest.raises(ValueError, match="Unsupported grid_size_m"):
        generate_study_grid(boundary, grid_size_m=300)


def test_grid_exports(tmp_path: Path) -> None:
    boundary = _synthetic_test_polygon_gdf()
    grid = generate_study_grid(boundary, grid_size_m=500)

    gj_path, gpkg_path = save_grid_outputs(grid, grid_size_m=500, output_dir=tmp_path)
    assert gj_path.exists()
    assert gpkg_path.exists()

    reloaded = gpd.read_file(gj_path)
    assert len(reloaded) == 16
    assert str(reloaded.crs) == CRS_GEOGRAPHIC

    csv_data = grid_attributes_csv_bytes(grid).decode("utf-8")
    assert "cell_id,row_index,column_index,grid_size_m,area_sqm,area_sqkm" in csv_data
    assert "TMK_500_R001_C001" in csv_data

    gj_bytes = grid_geojson_bytes(grid)
    assert b"FeatureCollection" in gj_bytes
