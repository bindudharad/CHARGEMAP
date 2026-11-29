"""Metre-based square analytical grid generator clipped to a study-area boundary."""

from __future__ import annotations

import math
from pathlib import Path

import geopandas as gpd
from shapely.geometry import Polygon, box

from src.geospatial.spatial_helpers import ensure_crs
from src.utils.config import PROCESSED_DATA_DIR
from src.utils.constants import (
    CRS_GEOGRAPHIC,
    CRS_PROJECTED,
    DEFAULT_GRID_SIZE_M,
    SUPPORTED_GRID_SIZES_M,
)

# Minimum clipped area (m²) to avoid keeping degenerate line/point touches on boundary edges
MIN_CELL_AREA_SQM = 1.0


def generate_study_grid(
    boundary_gdf: gpd.GeoDataFrame,
    grid_size_m: int = DEFAULT_GRID_SIZE_M,
    prefix: str = "TMK",
    projected_crs: str = CRS_PROJECTED,
    output_crs: str = CRS_GEOGRAPHIC,
) -> gpd.GeoDataFrame:
    """
    Generate a square grid in projected metres (EPSG:32643), clip to boundary, and return EPSG:4326.

    Rows are indexed 1..N from North to South (top to bottom) and columns 1..M from West to East
    (left to right), snapped to multiples of grid_size_m for deterministic cell IDs.
    """
    if grid_size_m not in SUPPORTED_GRID_SIZES_M:
        raise ValueError(
            f"Unsupported grid_size_m={grid_size_m}. "
            f"Supported resolutions: {SUPPORTED_GRID_SIZES_M} metres."
        )
    if boundary_gdf is None or len(boundary_gdf) == 0:
        raise ValueError("Cannot generate grid from an empty boundary GeoDataFrame.")

    boundary_proj = ensure_crs(boundary_gdf, projected_crs)
    study_geom = boundary_proj.geometry.union_all()
    if study_geom.is_empty:
        raise ValueError("Study-area geometry is empty.")

    minx, miny, maxx, maxy = study_geom.bounds
    # Apply 1e-6 m (1 micrometre) snap tolerance so CRS round-trip noise does not shift grid origin
    snap_eps = 1e-6
    origin_x = math.floor((minx + snap_eps) / grid_size_m) * grid_size_m
    origin_y = math.floor((miny + snap_eps) / grid_size_m) * grid_size_m
    top_y = math.ceil((maxy - snap_eps) / grid_size_m) * grid_size_m
    right_x = math.ceil((maxx - snap_eps) / grid_size_m) * grid_size_m

    n_cols = max(1, int(round((right_x - origin_x) / grid_size_m)))
    n_rows = max(1, int(round((top_y - origin_y) / grid_size_m)))

    records: list[dict[str, object]] = []
    # Use a prepared geometry for fast intersection pre-filtering
    from shapely.prepared import prep

    prepared_study = prep(study_geom)

    for r_idx in range(1, n_rows + 1):
        y_top = top_y - (r_idx - 1) * grid_size_m
        y_bot = y_top - grid_size_m
        for c_idx in range(1, n_cols + 1):
            x_left = origin_x + (c_idx - 1) * grid_size_m
            x_right = x_left + grid_size_m
            cell_box = box(x_left, y_bot, x_right, y_top)

            if not prepared_study.intersects(cell_box):
                continue

            clipped = cell_box.intersection(study_geom)
            if clipped.is_empty:
                continue

            # Keep only polygonal area components if intersection includes stray lines/points
            if clipped.geom_type == "GeometryCollection":
                polys = [g for g in clipped.geoms if g.geom_type in {"Polygon", "MultiPolygon"}]
                if not polys:
                    continue
                clipped = polys[0] if len(polys) == 1 else gpd.GeoSeries(polys).union_all()
            elif clipped.geom_type not in {"Polygon", "MultiPolygon"}:
                continue

            area_sqm = float(clipped.area)
            if area_sqm < MIN_CELL_AREA_SQM:
                continue

            cell_id = f"{prefix}_{grid_size_m}_R{r_idx:03d}_C{c_idx:03d}"
            records.append(
                {
                    "cell_id": cell_id,
                    "row_index": int(r_idx),
                    "column_index": int(c_idx),
                    "grid_size_m": int(grid_size_m),
                    "area_sqm": round(area_sqm, 2),
                    "area_sqkm": round(area_sqm / 1_000_000.0, 6),
                    "geometry": clipped,
                }
            )

    if not records:
        raise ValueError("Grid generation produced zero valid cells inside the boundary.")

    grid_proj = gpd.GeoDataFrame(records, crs=projected_crs)
    centroids_wgs = gpd.GeoSeries(grid_proj.geometry.centroid, crs=projected_crs).to_crs(output_crs)
    grid_wgs = grid_proj.to_crs(output_crs)

    grid_wgs["centroid_latitude"] = centroids_wgs.y.round(6)
    grid_wgs["centroid_longitude"] = centroids_wgs.x.round(6)

    # Order columns cleanly according to schema
    ordered_cols = [
        "cell_id",
        "row_index",
        "column_index",
        "grid_size_m",
        "area_sqm",
        "area_sqkm",
        "centroid_latitude",
        "centroid_longitude",
        "geometry",
    ]
    return grid_wgs[ordered_cols].reset_index(drop=True)


def save_grid_outputs(
    grid_wgs: gpd.GeoDataFrame,
    grid_size_m: int,
    output_dir: Path = PROCESSED_DATA_DIR,
) -> tuple[Path, Path]:
    """Export generated grid cells to GeoJSON and GeoPackage in EPSG:4326."""
    output_dir.mkdir(parents=True, exist_ok=True)
    geojson_path = output_dir / f"grid_cells_{grid_size_m}m.geojson"
    gpkg_path = output_dir / f"grid_cells_{grid_size_m}m.gpkg"

    grid_out = ensure_crs(grid_wgs, CRS_GEOGRAPHIC)
    grid_out.to_file(geojson_path, driver="GeoJSON")
    grid_out.to_file(gpkg_path, driver="GPKG")
    return geojson_path, gpkg_path


def grid_attributes_csv_bytes(grid_wgs: gpd.GeoDataFrame) -> bytes:
    """Return non-geometry grid attributes serialized as UTF-8 CSV bytes."""
    df = grid_wgs.drop(columns=["geometry"]).copy()
    return df.to_csv(index=False).encode("utf-8")


def grid_geojson_bytes(grid_wgs: gpd.GeoDataFrame) -> bytes:
    """Return grid GeoDataFrame serialized as EPSG:4326 GeoJSON bytes."""
    grid_out = ensure_crs(grid_wgs, CRS_GEOGRAPHIC)
    return grid_out.to_json().encode("utf-8")
