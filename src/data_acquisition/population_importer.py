"""Census 2011 Tumakuru benchmark and WorldPop 2020 gridded population zonal statistics."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
from PIL import Image
from shapely.geometry import box

from src.geospatial.spatial_helpers import ensure_crs
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED

Image.MAX_IMAGE_PIXELS = None

CENSUS_2011_TUMKUR_CMC: dict[str, Any] = {
    "source_id": "CENSUS_INDIA_2011_PCA",
    "authority": "Office of the Registrar General & Census Commissioner, India",
    "url": "https://www.censusindia.gov.in/census.website/en/data/population-finder",
    "town_name": "Tumkur (City Municipal Council / upgraded to City Corporation)",
    "observation_year": 2011,
    "total_population": 302143,
    "male_population": 152925,
    "female_population": 149218,
    "total_households": 72300,
    "child_0_6_population": 30777,
    "literacy_rate_pct": 88.91,
    "note": (
        "Official Census 2011 municipal baseline (observation year 2011 — NOT current 2026 measurement). "
        "Available at municipal aggregate level; ward-level polygons are not included."
    ),
}


@dataclass
class GriddedPopulationResult:
    """Area-weighted zonal population estimates aligned to ChargeMap grid cells."""

    cell_population_df: pd.DataFrame
    total_grid_population_estimate: float
    pixel_count_intersected: int
    nodata_pixels_skipped: int
    source_id: str
    epoch_year: int
    spatial_resolution_desc: str
    raster_crs: str
    aggregation_method: str
    sha256: str
    license: str
    uncertainty_note: str


def compute_worldpop_zonal_population(
    tif_path: Path | str,
    grid_gdf: gpd.GeoDataFrame,
    projected_crs: str = CRS_PROJECTED,
    epoch_year: int = 2020,
) -> GriddedPopulationResult:
    """
    Compute exact area-weighted zonal statistics from WorldPop GeoTIFF onto ChargeMap grid cells.

    - Converts overlapping raster cells into WGS 84 pixel boxes.
    - Reprojects pixels and ChargeMap grid cells to verified metric CRS (EPSG:32643).
    - Allocates each pixel's population proportionally by intersection area fraction
      area(cell ∩ pixel) / area(pixel), avoiding double counting or single-pixel assignment errors.
    """
    p = Path(tif_path)
    if not p.exists():
        raise FileNotFoundError(f"Population GeoTIFF not found: {p}")

    sha256 = hashlib.sha256(p.read_bytes()).hexdigest()
    grid_wgs = ensure_crs(grid_gdf[["cell_id", "geometry"]].copy(), CRS_GEOGRAPHIC)
    minx, miny, maxx, maxy = grid_wgs.total_bounds

    with Image.open(p) as img:
        scale = img.tag_v2.get(33550)  # ModelPixelScaleTag (dx, dy, dz)
        tie = img.tag_v2.get(33922)    # ModelTiepointTag (i, j, k, x, y, z)
        nodata_raw = img.tag_v2.get(42113)
        if scale is None or tie is None:
            raise ValueError(f"GeoTIFF '{p.name}' lacks georeference tags (33550/33922).")

        px_w, px_h = float(scale[0]), float(scale[1])
        orig_lon, orig_lat = float(tie[3]), float(tie[4])
        nodata_val = float(nodata_raw) if nodata_raw is not None else -99999.0

        c0 = max(0, int(np.floor((minx - orig_lon) / px_w)) - 1)
        c1 = min(img.size[0], int(np.ceil((maxx - orig_lon) / px_w)) + 2)
        r0 = max(0, int(np.floor((orig_lat - maxy) / px_h)) - 1)
        r1 = min(img.size[1], int(np.ceil((orig_lat - miny) / px_h)) + 2)
        crop = np.array(img.crop((c0, r0, c1, r1)), dtype=float)

    pixel_rows: list[dict[str, Any]] = []
    nodata_skipped = 0
    for dr in range(crop.shape[0]):
        row_idx = r0 + dr
        lat_top = orig_lat - row_idx * px_h
        lat_bot = lat_top - px_h
        for dc in range(crop.shape[1]):
            col_idx = c0 + dc
            lon_left = orig_lon + col_idx * px_w
            lon_right = lon_left + px_w
            val = float(crop[dr, dc])
            if not np.isfinite(val) or val <= nodata_val + 1e-6 or val < 0.0:
                nodata_skipped += 1
                continue
            pixel_rows.append(
                {
                    "pixel_id": f"px_{row_idx}_{col_idx}",
                    "pixel_pop": val,
                    "geometry": box(lon_left, lat_bot, lon_right, lat_top),
                }
            )

    if not pixel_rows:
        raise ValueError("No valid finite population pixels intersected the study bounding box.")

    pixels_utm = gpd.GeoDataFrame(pixel_rows, geometry="geometry", crs=CRS_GEOGRAPHIC).to_crs(projected_crs)
    pixels_utm["pixel_area_sqm"] = pixels_utm.geometry.area

    grid_utm = ensure_crs(grid_wgs, projected_crs)
    grid_utm["cell_area_sqm"] = grid_utm.geometry.area

    # Spatial overlay intersection in EPSG:32643 metres
    inter = gpd.overlay(
        grid_utm[["cell_id", "cell_area_sqm", "geometry"]],
        pixels_utm[["pixel_id", "pixel_pop", "pixel_area_sqm", "geometry"]],
        how="intersection",
        keep_geom_type=False,
    )
    if len(inter) > 0:
        inter["inter_area_sqm"] = inter.geometry.area
        inter["alloc_pop"] = inter["pixel_pop"] * (inter["inter_area_sqm"] / inter["pixel_area_sqm"])
        agg = inter.groupby("cell_id", as_index=False)["alloc_pop"].sum()
        pop_map = dict(zip(agg["cell_id"].astype(str), agg["alloc_pop"].astype(float)))
    else:
        pop_map = {}

    out_rows: list[dict[str, Any]] = []
    for _, row in grid_utm.iterrows():
        cid = str(row["cell_id"])
        pop_est = round(float(pop_map.get(cid, 0.0)), 2)
        area_sqkm = float(row["cell_area_sqm"]) / 1_000_000.0
        dens = round(pop_est / area_sqkm, 1) if area_sqkm > 1e-6 else 0.0
        out_rows.append(
            {
                "cell_id": cid,
                "population_estimate": pop_est,
                "population_density_per_sqkm": dens,
                "population_source": "WorldPop Global 1km UN-Adjusted (IND 2020)",
                "population_epoch": int(epoch_year),
                "population_resolution": "30 arc-seconds (~1 km at equator)",
                "population_aggregation": "Area-weighted raster-cell intersection in EPSG:32643",
                "population_data_type": "MODELLED_DISAGGREGATED_POPULATION_ESTIMATE",
                "population_quality_status": "VALIDATED_WITH_LIMITATIONS",
            }
        )

    out_df = pd.DataFrame(out_rows)
    return GriddedPopulationResult(
        cell_population_df=out_df,
        total_grid_population_estimate=round(float(out_df["population_estimate"].sum()), 1),
        pixel_count_intersected=len(pixels_utm),
        nodata_pixels_skipped=nodata_skipped,
        source_id="WORLDPOP_IND_2020_1KM_UNADJ",
        epoch_year=int(epoch_year),
        spatial_resolution_desc="30 arcsec (~0.925 km × 0.900 km in Tumakuru)",
        raster_crs=CRS_GEOGRAPHIC,
        aggregation_method="EPSG:32643 area-weighted polygon-pixel intersection (no double counting)",
        sha256=sha256,
        license="CC BY 4.0 (WorldPop, University of Southampton)",
        uncertainty_note=(
            "Modelled top-down 1 km spatial disaggregation (epoch 2020), NOT an observed 2026 household census; "
            "each ~0.85 km² pixel is apportioned across 500 m cells strictly by area overlap."
        ),
    )
