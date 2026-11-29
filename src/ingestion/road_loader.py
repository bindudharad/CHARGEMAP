"""OpenStreetMap road-network reference loader with local caching and graceful fallback."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import geopandas as gpd
import requests
from shapely.geometry import LineString

from src.geospatial.spatial_helpers import ensure_crs
from src.utils.config import PROCESSED_ROADS_DIR, RAW_ROADS_DIR
from src.utils.constants import CRS_GEOGRAPHIC

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
RELEVANT_HIGHWAY_REGEX = (
    "^(motorway|motorway_link|trunk|trunk_link|primary|primary_link|"
    "secondary|secondary_link|tertiary|tertiary_link|unclassified|residential)$"
)
REQUIRED_ROAD_COLUMNS = [
    "road_id",
    "highway_type",
    "road_name",
    "oneway",
    "maxspeed",
    "source",
    "geometry",
]


@dataclass
class RoadLoadResult:
    """Result container for road-network reference loading."""

    gdf: gpd.GeoDataFrame | None
    status: str  # "LOADED_CACHE" | "LOADED_OVERPASS" | "UNAVAILABLE"
    message: str
    source: str
    road_count: int = 0


def parse_overpass_ways_to_gdf(
    overpass_json: dict[str, Any],
    clip_boundary_wgs84: gpd.GeoDataFrame | None = None,
) -> gpd.GeoDataFrame:
    """Convert an Overpass JSON response (`out body; >; out skel qt;`) into a road GeoDataFrame."""
    elements = overpass_json.get("elements", [])
    nodes: dict[int, tuple[float, float]] = {}
    for el in elements:
        if el.get("type") == "node" and "lat" in el and "lon" in el:
            nodes[int(el["id"])] = (float(el["lon"]), float(el["lat"]))

    records: list[dict[str, Any]] = []
    for el in elements:
        if el.get("type") != "way":
            continue
        tags = el.get("tags") or {}
        highway = tags.get("highway")
        if not highway:
            continue
        coords = [nodes[int(nid)] for nid in el.get("nodes", []) if int(nid) in nodes]
        if len(coords) < 2:
            continue
        geom = LineString(coords)
        if geom.is_empty or not geom.is_valid:
            continue

        records.append(
            {
                "road_id": f"osm_way_{el['id']}",
                "highway_type": str(highway),
                "road_name": str(tags.get("name", "")).strip() or "Unnamed road",
                "oneway": str(tags.get("oneway", "no")),
                "maxspeed": str(tags.get("maxspeed", "")).strip() or None,
                "source": "OpenStreetMap Overpass API (ODbL 1.0)",
                "geometry": geom,
            }
        )

    if not records:
        return gpd.GeoDataFrame(columns=REQUIRED_ROAD_COLUMNS, geometry="geometry", crs=CRS_GEOGRAPHIC)

    gdf = gpd.GeoDataFrame(records, geometry="geometry", crs=CRS_GEOGRAPHIC)
    if clip_boundary_wgs84 is not None and len(clip_boundary_wgs84) > 0:
        boundary_wgs = ensure_crs(clip_boundary_wgs84, CRS_GEOGRAPHIC)
        gdf = gpd.clip(gdf, boundary_wgs)
        gdf = gdf[~gdf.geometry.is_empty].reset_index(drop=True)
    return gdf[REQUIRED_ROAD_COLUMNS]


def load_cached_roads(
    processed_dir: Path = PROCESSED_ROADS_DIR,
) -> RoadLoadResult | None:
    """Load locally cached processed road GeoJSON or GeoPackage if present."""
    for filename in ("tumakuru_roads.geojson", "tumakuru_roads.gpkg"):
        candidate = processed_dir / filename
        if candidate.exists():
            try:
                gdf = gpd.read_file(candidate)
                if len(gdf) == 0:
                    continue
                gdf = ensure_crs(gdf, CRS_GEOGRAPHIC)
                for col in REQUIRED_ROAD_COLUMNS:
                    if col not in gdf.columns:
                        gdf[col] = None
                return RoadLoadResult(
                    gdf=gdf[REQUIRED_ROAD_COLUMNS],
                    status="LOADED_CACHE",
                    message=f"Loaded {len(gdf)} cached OSM road segments from {candidate.name}.",
                    source="OpenStreetMap (cached local extract, ODbL 1.0)",
                    road_count=len(gdf),
                )
            except Exception as exc:
                return RoadLoadResult(
                    gdf=None,
                    status="UNAVAILABLE",
                    message=f"Failed to read cached road file {candidate.name}: {exc}",
                    source="Local cache",
                )
    return None


def fetch_osm_roads_overpass(
    boundary_wgs84: gpd.GeoDataFrame,
    raw_dir: Path = RAW_ROADS_DIR,
    processed_dir: Path = PROCESSED_ROADS_DIR,
    timeout_sec: int = 30,
) -> RoadLoadResult:
    """Query Overpass API within boundary bbox, clip to polygon, and cache locally."""
    boundary_wgs = ensure_crs(boundary_wgs84, CRS_GEOGRAPHIC)
    minx, miny, maxx, maxy = boundary_wgs.total_bounds

    query = (
        f"[out:json][timeout:{max(10, timeout_sec - 5)}];"
        f'(way["highway"~"{RELEVANT_HIGHWAY_REGEX}"]({miny:.6f},{minx:.6f},{maxy:.6f},{maxx:.6f}););'
        "out body;>;out skel qt;"
    )
    headers = {"User-Agent": "ChargeMap-Academic-GIS/0.1 (local-prototype)"}

    try:
        resp = requests.post(
            OVERPASS_URL,
            data={"data": query},
            headers=headers,
            timeout=timeout_sec,
        )
        if resp.status_code == 429:
            return RoadLoadResult(
                gdf=None,
                status="UNAVAILABLE",
                message="Overpass API rate limit reached (HTTP 429). Try again later; basemap remains usable.",
                source="OpenStreetMap Overpass API",
            )
        resp.raise_for_status()
        payload = resp.json()
    except requests.Timeout:
        return RoadLoadResult(
            gdf=None,
            status="UNAVAILABLE",
            message="Overpass API request timed out. Continuing without local road overlay.",
            source="OpenStreetMap Overpass API",
        )
    except (requests.RequestException, ValueError) as exc:
        return RoadLoadResult(
            gdf=None,
            status="UNAVAILABLE",
            message=f"Road reference download unavailable: {exc}",
            source="OpenStreetMap Overpass API",
        )

    gdf = parse_overpass_ways_to_gdf(payload, clip_boundary_wgs84=boundary_wgs)
    if len(gdf) == 0:
        return RoadLoadResult(
            gdf=None,
            status="UNAVAILABLE",
            message="Overpass returned no mapped road ways inside the study boundary.",
            source="OpenStreetMap Overpass API",
        )

    raw_dir.mkdir(parents=True, exist_ok=True)
    processed_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / "tumakuru_osm_roads_raw.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )
    out_geojson = processed_dir / "tumakuru_roads.geojson"
    gdf.to_file(out_geojson, driver="GeoJSON")

    return RoadLoadResult(
        gdf=gdf,
        status="LOADED_OVERPASS",
        message=f"Downloaded and cached {len(gdf)} OpenStreetMap road segments inside the study boundary.",
        source="OpenStreetMap Overpass API (ODbL 1.0)",
        road_count=len(gdf),
    )


def load_road_reference(
    boundary_wgs84: gpd.GeoDataFrame | None = None,
    allow_network: bool = False,
) -> RoadLoadResult:
    """Return cached local road reference data, optionally fetching from Overpass if missing."""
    cached = load_cached_roads()
    if cached is not None:
        return cached

    if allow_network and boundary_wgs84 is not None and len(boundary_wgs84) > 0:
        return fetch_osm_roads_overpass(boundary_wgs84)

    return RoadLoadResult(
        gdf=None,
        status="UNAVAILABLE",
        message=(
            "No local road-network reference file is cached. The interactive OpenStreetMap "
            "basemap remains fully functional, and you can optionally fetch OSM roads when online."
        ),
        source="None",
    )
