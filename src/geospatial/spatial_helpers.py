"""Reusable geospatial coordinate, CRS, and cached geocoding helpers."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import geopandas as gpd
import requests
from shapely.geometry import Point

from src.utils.config import GEOCODE_CACHE_PATH
from src.utils.constants import (
    CRS_GEOGRAPHIC,
    CRS_PROJECTED,
    PILOT_CENTER_LAT,
    PILOT_CENTER_LON,
)


def validate_lat_lon(latitude: float, longitude: float) -> tuple[float, float]:
    """Validate scalar WGS84 latitude and longitude values."""
    if latitude is None or longitude is None:
        raise ValueError("Latitude and longitude must not be None.")
    lat = float(latitude)
    lon = float(longitude)
    if math.isnan(lat) or math.isnan(lon) or math.isinf(lat) or math.isinf(lon):
        raise ValueError(f"Latitude/longitude cannot be NaN or Inf: ({latitude}, {longitude})")
    if not (-90.0 <= lat <= 90.0):
        raise ValueError(f"Latitude {lat} out of valid range [-90, 90].")
    if not (-180.0 <= lon <= 180.0):
        raise ValueError(f"Longitude {lon} out of valid range [-180, 180].")
    return lat, lon


def ensure_crs(gdf: gpd.GeoDataFrame, target_crs: str) -> gpd.GeoDataFrame:
    """Reproject a GeoDataFrame to target_crs, raising if source CRS is missing."""
    if gdf.crs is None:
        raise ValueError("GeoDataFrame has no CRS defined; cannot reproject safely.")
    if str(gdf.crs) == target_crs:
        return gdf.copy()
    return gdf.to_crs(target_crs)


def point_to_projected_xy(
    latitude: float,
    longitude: float,
    projected_crs: str = CRS_PROJECTED,
) -> tuple[float, float]:
    """Convert a validated WGS84 (lat, lon) coordinate into projected (x, y) metres."""
    lat, lon = validate_lat_lon(latitude, longitude)
    gs = gpd.GeoSeries([Point(lon, lat)], crs=CRS_GEOGRAPHIC).to_crs(projected_crs)
    pt = gs.iloc[0]
    return float(pt.x), float(pt.y)


def get_tumakuru_center(
    cache_path: Path = GEOCODE_CACHE_PATH,
    allow_network: bool = False,
) -> dict[str, Any]:
    """Return cached OSM Nominatim centre coordinates for Tumakuru, with safe fallback."""
    if cache_path.exists():
        try:
            payload = json.loads(cache_path.read_text(encoding="utf-8"))
            lat, lon = validate_lat_lon(payload["lat"], payload["lon"])
            payload["lat"] = lat
            payload["lon"] = lon
            return payload
        except (OSError, KeyError, ValueError, json.JSONDecodeError):
            pass

    if allow_network:
        try:
            headers = {"User-Agent": "ChargeMap-Academic-GIS/0.1 (local-prototype)"}
            resp = requests.get(
                "https://nominatim.openstreetmap.org/search",
                params={"q": "Tumakuru, Karnataka, India", "format": "jsonv2", "limit": 1},
                headers=headers,
                timeout=10,
            )
            resp.raise_for_status()
            items = resp.json()
            if items:
                item = items[0]
                lat, lon = validate_lat_lon(float(item["lat"]), float(item["lon"]))
                result = {
                    "query": "Tumakuru, Karnataka, India",
                    "osm_type": item.get("osm_type", ""),
                    "osm_id": item.get("osm_id", ""),
                    "display_name": item.get("display_name", "Tumakuru, Karnataka, India"),
                    "lat": lat,
                    "lon": lon,
                    "licence": item.get("licence", "Data © OpenStreetMap contributors"),
                }
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                cache_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
                return result
        except requests.RequestException:
            pass

    return {
        "query": "Tumakuru, Karnataka, India (cached constant fallback)",
        "osm_type": "node",
        "osm_id": 571400151,
        "display_name": "Tumakuru, Tumkur taluk, Tumakuru, Karnataka, 572101, India",
        "lat": PILOT_CENTER_LAT,
        "lon": PILOT_CENTER_LON,
        "licence": "Data © OpenStreetMap contributors, ODbL 1.0",
    }
