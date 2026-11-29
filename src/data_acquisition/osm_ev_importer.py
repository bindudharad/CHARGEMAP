"""OpenStreetMap ODbL charging lead loader & cached road accessibility feature extractor."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import requests
from shapely.geometry import Point

from src.data_quality.geospatial_validation import validate_points_against_study_boundary
from src.geospatial.spatial_helpers import ensure_crs
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED

MAJOR_ROAD_TYPES: frozenset[str] = frozenset(
    {"motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link", "secondary", "secondary_link", "tertiary", "tertiary_link"}
)


def extract_road_accessibility_per_cell(
    grid_gdf: gpd.GeoDataFrame,
    roads_gdf: gpd.GeoDataFrame,
    projected_crs: str = CRS_PROJECTED,
) -> pd.DataFrame:
    """
    Compute genuine OSM road network accessibility metrics per Tumakuru grid cell in EPSG:32643.

    Strictly labeled geographical road accessibility (ODbL 1.0) — NOT observed traffic volume.
    """
    grid_utm = ensure_crs(grid_gdf[["cell_id", "geometry"]].copy(), projected_crs)
    roads_utm = ensure_crs(roads_gdf[["road_id", "highway_type", "geometry"]].copy(), projected_crs)
    roads_utm["is_major"] = roads_utm["highway_type"].astype(str).isin(MAJOR_ROAD_TYPES)

    # Intersect roads with grid cells cleanly in metres
    inter = gpd.overlay(
        roads_utm[["road_id", "is_major", "geometry"]],
        grid_utm[["cell_id", "geometry"]],
        how="intersection",
        keep_geom_type=False,
    )
    seg_cnt_map: dict[str, int] = {}
    tot_len_map: dict[str, float] = {}
    maj_len_map: dict[str, float] = {}
    if len(inter) > 0:
        inter["len_m"] = inter.geometry.length
        grp = inter.groupby("cell_id")
        seg_cnt_map = grp["road_id"].nunique().to_dict()
        tot_len_map = grp["len_m"].sum().to_dict()
        maj_grp = inter[inter["is_major"]].groupby("cell_id")["len_m"].sum()
        maj_len_map = maj_grp.to_dict()

    # Nearest major road distance from cell interior representative point
    major_geom = roads_utm.loc[roads_utm["is_major"], "geometry"].union_all()
    all_geom = roads_utm.geometry.union_all()

    rows: list[dict[str, Any]] = []
    for _, g in grid_utm.iterrows():
        cid = str(g["cell_id"])
        pt = g.geometry.representative_point()
        d_maj = round(float(pt.distance(major_geom)), 1) if major_geom is not None else None
        d_any = round(float(pt.distance(all_geom)), 1) if all_geom is not None else None
        tot_m = round(float(tot_len_map.get(cid, 0.0)), 1)
        maj_m = round(float(maj_len_map.get(cid, 0.0)), 1)
        cell_km2 = max(float(g.geometry.area) / 1_000_000.0, 1e-6)
        rows.append(
            {
                "cell_id": cid,
                "osm_road_segment_count": int(seg_cnt_map.get(cid, 0)),
                "osm_road_length_m": tot_m,
                "osm_major_road_length_m": maj_m,
                "osm_road_density_km_per_sqkm": round((tot_m / 1000.0) / cell_km2, 2),
                "nearest_major_road_m": d_maj,
                "nearest_osm_road_m": d_any,
                "road_accessibility_source": "OpenStreetMap Road Extract (5,417 clipped ways, ODbL 1.0)",
            }
        )
    return pd.DataFrame(rows)


def fetch_or_load_osm_pois(
    boundary_gdf: gpd.GeoDataFrame,
    cache_path: Path,
    allow_network: bool = False,
    timeout_sec: float = 20.0,
) -> dict[str, Any]:
    """
    Load cached OSM charging/activity POIs or attempt permitted Overpass query when allowed.

    Never fabricates POIs when Overpass is unavailable; marks status honestly.
    """
    if cache_path.exists():
        raw = json.loads(cache_path.read_text(encoding="utf-8"))
        els = raw.get("elements", [])
        return {"available": True, "from_cache": True, "elements": els, "status": "LOADED_CACHE", "attribution": "© OpenStreetMap contributors (ODbL 1.0)"}

    if not allow_network:
        return {
            "available": False,
            "from_cache": False,
            "elements": [],
            "status": "NOT_QUERIED_OR_UNAVAILABLE",
            "message": "OSM POI Overpass cache absent and live Overpass network pull disabled or timed out.",
            "attribution": "© OpenStreetMap contributors (ODbL 1.0)",
        }

    bnd = ensure_crs(boundary_gdf, CRS_GEOGRAPHIC)
    minx, miny, maxx, maxy = bnd.total_bounds
    bc = f"{miny:.5f},{minx:.5f},{maxy:.5f},{maxx:.5f}"
    q = (
        "[out:json][timeout:18];("
        f'node["amenity"="charging_station"]({bc});'
        f'node["amenity"="hospital"]({bc});node["amenity"="school"]({bc});'
        f'node["amenity"="college"]({bc});node["amenity"="bank"]({bc});'
        f'node["amenity"="fuel"]({bc});node["amenity"="parking"]({bc});'
        f'node["highway"="bus_stop"]({bc});node["railway"="station"]({bc});'
        ");out body;"
    )
    for ep in ("https://overpass.kumi.systems/api/interpreter", "https://overpass-api.de/api/interpreter"):
        try:
            r = requests.post(ep, data={"data": q}, headers={"User-Agent": "ChargeMap-Research/1.0"}, timeout=float(timeout_sec))
            if r.ok:
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                cache_path.write_bytes(r.content)
                els = r.json().get("elements", [])
                return {"available": True, "from_cache": False, "elements": els, "status": "LOADED_OVERPASS", "attribution": "© OpenStreetMap contributors (ODbL 1.0)"}
        except requests.RequestException:
            continue

    return {
        "available": False,
        "from_cache": False,
        "elements": [],
        "status": "TEMPORARILY_UNAVAILABLE",
        "message": "Overpass API endpoints timed out / unavailable; zero POIs fabricated.",
        "attribution": "© OpenStreetMap contributors (ODbL 1.0)",
    }
