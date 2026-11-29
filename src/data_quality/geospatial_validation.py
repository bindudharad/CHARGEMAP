"""Geospatial CRS, coordinate precision, validity, and municipal containment checks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import Point

from src.geospatial.spatial_helpers import ensure_crs
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


def _decimal_precision(val: float) -> int:
    s = f"{float(val):.8f}".rstrip("0").rstrip(".")
    if "." not in s:
        return 0
    return len(s.split(".")[1])


def classify_coordinate_accuracy(lat: float, lon: float) -> str:
    """Estimate coordinate confidence strictly from reported coordinate precision."""
    if not (np.isfinite(lat) and np.isfinite(lon)):
        return "MISSING"
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return "INVALID_RANGE"
    min_dp = min(_decimal_precision(lat), _decimal_precision(lon))
    if min_dp >= 5:
        return "HIGH_DECIMAL_PRECISION (>=5 dp, ~1m)"
    if min_dp >= 4:
        return "MODERATE_DECIMAL_PRECISION (4 dp, ~11m)"
    if min_dp >= 3:
        return "LOW_DECIMAL_PRECISION (3 dp, ~110m)"
    return "COARSE_OR_CENTROID (<=2 dp, >=1km)"


def validate_points_against_study_boundary(
    df: pd.DataFrame,
    boundary_gdf: gpd.GeoDataFrame | None,
    lat_col: str = "latitude",
    lon_col: str = "longitude",
    projected_crs: str = CRS_PROJECTED,
) -> pd.DataFrame:
    """
    Validate WGS 84 coordinates and geometry without snapping out-of-bound points inward.

    Preserves original coordinates and annotates:
    - coordinate_valid, coordinate_accuracy
    - inside_municipal_boundary (Tumakuru City Corporation)
    - distance_to_boundary_km (0.0 if inside)
    """
    out = df.copy()
    lats = pd.to_numeric(out[lat_col], errors="coerce").to_numpy(dtype=float)
    lons = pd.to_numeric(out[lon_col], errors="coerce").to_numpy(dtype=float)

    coord_valid = np.isfinite(lats) & np.isfinite(lons) & (lats >= -90.0) & (lats <= 90.0) & (lons >= -180.0) & (lons <= 180.0)
    # Reject (0, 0) null-island sentinel coordinates
    coord_valid &= ~((np.abs(lats) < 1e-6) & (np.abs(lons) < 1e-6))

    acc_labels = [
        classify_coordinate_accuracy(la, lo) if ok else "INVALID_OR_MISSING"
        for la, lo, ok in zip(lats, lons, coord_valid)
    ]

    inside_flags = [False] * len(out)
    dist_km_list: list[float | None] = [None] * len(out)
    proj_x = [np.nan] * len(out)
    proj_y = [np.nan] * len(out)

    valid_idx = np.where(coord_valid)[0]
    if len(valid_idx) > 0:
        pts_wgs = gpd.GeoDataFrame(
            {"_idx": valid_idx},
            geometry=[Point(float(lons[i]), float(lats[i])) for i in valid_idx],
            crs=CRS_GEOGRAPHIC,
        )
        pts_utm = pts_wgs.to_crs(projected_crs)
        for pos, raw_i in enumerate(valid_idx):
            proj_x[raw_i] = round(float(pts_utm.geometry.iloc[pos].x), 2)
            proj_y[raw_i] = round(float(pts_utm.geometry.iloc[pos].y), 2)

        if boundary_gdf is not None and len(boundary_gdf) > 0:
            bnd_utm = ensure_crs(boundary_gdf, projected_crs).geometry.union_all()
            for pos, raw_i in enumerate(valid_idx):
                pt = pts_utm.geometry.iloc[pos]
                is_in = bool(bnd_utm.covers(pt))
                inside_flags[raw_i] = is_in
                dist_km_list[raw_i] = 0.0 if is_in else round(float(bnd_utm.distance(pt)) / 1000.0, 3)

    out["coordinate_valid"] = coord_valid
    out["coordinate_accuracy"] = acc_labels
    out["inside_municipal_boundary"] = inside_flags
    out["distance_to_boundary_km"] = dist_km_list
    out["proj_x_m"] = proj_x
    out["proj_y_m"] = proj_y
    return out
