"""Geodesic, projected metric, and optional OSRM road-network distance engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
import math
from typing import Any

import numpy as np
import pandas as pd
from pyproj import Transformer
import requests

from src.analysis.analysis_validation import (
    validate_coordinate_pair,
    validate_projected_xy,
    verify_projected_metric_crs,
)
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED

EARTH_RADIUS_MEAN_M = 6_371_008.8  # Mean Earth radius: ~6371.0088 km
OSRM_DEFAULT_BASE_URL = "https://router.project-osrm.org"
SUPPORTED_MATRIX_DISTANCE_METHODS = ("haversine", "euclidean", "manhattan")
ROAD_UNAVAILABLE_SUMMARY = (
    "Road-network distance unavailable. The routing service or valid road graph could not provide a route."
)

# In-memory cache for validated OSRM responses: key -> RoadRouteResult
_ROAD_ROUTE_CACHE: dict[tuple[str, float, float, float, float], RoadRouteResult] = {}
_MAX_ROUTE_CACHE_SIZE = 512


@dataclass(frozen=True)
class DistanceResult:
    """Structured result for a pairwise distance calculation."""

    method: str
    distance_m: float | None
    distance_km: float | None
    crs_used: str
    available: bool = True
    status: str = "AVAILABLE"
    message: str = ""
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RoadRouteResult:
    """Structured result for optional OSRM road-network routing."""

    distance_m: float | None
    distance_km: float | None
    duration_sec: float | None
    route_coords_latlon: list[tuple[float, float]]
    available: bool
    status: str  # "AVAILABLE" | "UNAVAILABLE"
    message: str
    from_cache: bool = False


@lru_cache(maxsize=8)
def _get_transformer(source_crs: str, target_crs: str) -> Transformer:
    """Cache pyproj Transformer instances for fast scalar and batch reprojection."""
    return Transformer.from_crs(source_crs, target_crs, always_xy=True)


def clear_road_route_cache() -> None:
    """Clear cached OSRM road-network responses."""
    _ROAD_ROUTE_CACHE.clear()


def project_coords_to_utm(
    latitudes: np.ndarray | list[float],
    longitudes: np.ndarray | list[float],
    projected_crs: str = CRS_PROJECTED,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Validate WGS84 (lat, lon) arrays and project to metric (x, y) coordinates.

    Uses pyproj with always_xy=True so x corresponds to Easting and y to Northing.
    """
    lats = np.asarray(latitudes, dtype=float)
    lons = np.asarray(longitudes, dtype=float)
    if lats.shape != lons.shape:
        raise ValueError("Latitude and longitude arrays must have identical shapes.")
    if lats.size == 0:
        return np.array([], dtype=float), np.array([], dtype=float)
    if not (np.all(np.isfinite(lats)) and np.all(np.isfinite(lons))):
        raise ValueError("Coordinates must not contain NaN or Inf values.")
    if np.any((lats < -90.0) | (lats > 90.0)):
        raise ValueError("All latitudes must lie within [-90, 90] degrees.")
    if np.any((lons < -180.0) | (lons > 180.0)):
        raise ValueError("All longitudes must lie within [-180, 180] degrees.")

    verify_projected_metric_crs(projected_crs)
    transformer = _get_transformer(CRS_GEOGRAPHIC, projected_crs)
    xs, ys = transformer.transform(lons, lats)
    return np.asarray(xs, dtype=float), np.asarray(ys, dtype=float)


def project_point_to_wgs84(
    x: float,
    y: float,
    projected_crs: str = CRS_PROJECTED,
) -> tuple[float, float]:
    """Convert projected (x, y) metres back to WGS84 (latitude, longitude)."""
    verify_projected_metric_crs(projected_crs)
    fx, fy = validate_projected_xy(x, y)
    transformer = _get_transformer(projected_crs, CRS_GEOGRAPHIC)
    lon, lat = transformer.transform(fx, fy)
    return validate_coordinate_pair(float(lat), float(lon))


def haversine_distance(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    earth_radius_m: float = EARTH_RADIUS_MEAN_M,
) -> DistanceResult:
    """
    Calculate great-circle Haversine distance between two WGS84 points.

    Accepts latitude and longitude in degrees, converts to radians internally,
    validates ranges, handles identical coordinates cleanly, and returns metres & km.
    """
    p_lat1, p_lon1 = validate_coordinate_pair(lat1, lon1)
    p_lat2, p_lon2 = validate_coordinate_pair(lat2, lon2)

    if p_lat1 == p_lat2 and p_lon1 == p_lon2:
        phi = math.radians(p_lat1)
        return DistanceResult(
            method="Haversine",
            distance_m=0.0,
            distance_km=0.0,
            crs_used=CRS_GEOGRAPHIC,
            available=True,
            status="AVAILABLE",
            message=(
                "Haversine calculates the shortest surface distance between two points on Earth "
                "(identical coordinates yield 0.000 km; does not follow roads)."
            ),
            details={
                "lat1_deg": p_lat1,
                "lon1_deg": p_lon1,
                "lat2_deg": p_lat2,
                "lon2_deg": p_lon2,
                "phi1_rad": phi,
                "phi2_rad": phi,
                "delta_phi_rad": 0.0,
                "delta_lambda_rad": 0.0,
                "a": 0.0,
                "sqrt_a": 0.0,
                "c": 0.0,
                "earth_radius_m": float(earth_radius_m),
            },
        )

    phi1 = math.radians(p_lat1)
    phi2 = math.radians(p_lat2)
    dphi = math.radians(p_lat2 - p_lat1)
    dlam = math.radians(p_lon2 - p_lon1)

    sin_dphi = math.sin(dphi / 2.0)
    sin_dlam = math.sin(dlam / 2.0)
    a_raw = sin_dphi * sin_dphi + math.cos(phi1) * math.cos(phi2) * sin_dlam * sin_dlam
    # Clamp numerical overshoot slightly past [0, 1] for antipodal coordinates
    a = min(1.0, max(0.0, a_raw))
    sqrt_a = math.sqrt(a)
    c = 2.0 * math.asin(sqrt_a)
    dist_m = float(earth_radius_m * c)
    dist_km = dist_m / 1000.0

    return DistanceResult(
        method="Haversine",
        distance_m=dist_m,
        distance_km=dist_km,
        crs_used=CRS_GEOGRAPHIC,
        available=True,
        status="AVAILABLE",
        message=(
            f"Haversine calculates the shortest surface distance between two points on Earth "
            f"(R = {earth_radius_m / 1000.0:.4f} km); approximates Earth as a sphere and does not follow roads."
        ),
        details={
            "lat1_deg": p_lat1,
            "lon1_deg": p_lon1,
            "lat2_deg": p_lat2,
            "lon2_deg": p_lon2,
            "phi1_rad": phi1,
            "phi2_rad": phi2,
            "delta_phi_rad": dphi,
            "delta_lambda_rad": dlam,
            "a": a,
            "sqrt_a": sqrt_a,
            "c": c,
            "earth_radius_m": float(earth_radius_m),
        },
    )


def euclidean_from_xy(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    projected_crs: str = CRS_PROJECTED,
) -> DistanceResult:
    """Compute straight-line Euclidean distance from projected metric (x, y) coordinates."""
    verify_projected_metric_crs(projected_crs)
    fx1, fy1 = validate_projected_xy(x1, y1)
    fx2, fy2 = validate_projected_xy(x2, y2)
    dx = fx2 - fx1
    dy = fy2 - fy1
    dx_sq = dx * dx
    dy_sq = dy * dy
    dist_m = math.hypot(dx, dy)
    return DistanceResult(
        method="Euclidean",
        distance_m=dist_m,
        distance_km=dist_m / 1000.0,
        crs_used=projected_crs,
        available=True,
        status="AVAILABLE",
        message=f"Euclidean distance calculates the straight-line distance in the {projected_crs} plane (metres).",
        details={
            "x1_m": fx1,
            "y1_m": fy1,
            "x2_m": fx2,
            "y2_m": fy2,
            "dx_m": dx,
            "dy_m": dy,
            "dx_sq_m2": dx_sq,
            "dy_sq_m2": dy_sq,
            "sum_sq_m2": dx_sq + dy_sq,
        },
    )


def euclidean_distance(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    projected_crs: str = CRS_PROJECTED,
) -> DistanceResult:
    """
    Calculate planar Euclidean distance after projecting WGS84 points to verified metric CRS.

    Rejects geographic/unprojected CRSs such as EPSG:4326.
    """
    verify_projected_metric_crs(projected_crs)
    p_lat1, p_lon1 = validate_coordinate_pair(lat1, lon1)
    p_lat2, p_lon2 = validate_coordinate_pair(lat2, lon2)
    xs, ys = project_coords_to_utm([p_lat1, p_lat2], [p_lon1, p_lon2], projected_crs=projected_crs)
    return euclidean_from_xy(xs[0], ys[0], xs[1], ys[1], projected_crs=projected_crs)


def manhattan_from_xy(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    projected_crs: str = CRS_PROJECTED,
) -> DistanceResult:
    """Compute L1 Manhattan distance |x2 - x1| + |y2 - y1| from projected (x, y) metres."""
    verify_projected_metric_crs(projected_crs)
    fx1, fy1 = validate_projected_xy(x1, y1)
    fx2, fy2 = validate_projected_xy(x2, y2)
    abs_dx = abs(fx2 - fx1)
    abs_dy = abs(fy2 - fy1)
    dist_m = abs_dx + abs_dy
    corner_lat, corner_lon = project_point_to_wgs84(fx2, fy1, projected_crs=projected_crs)
    return DistanceResult(
        method="Manhattan",
        distance_m=dist_m,
        distance_km=dist_m / 1000.0,
        crs_used=projected_crs,
        available=True,
        status="AVAILABLE",
        message=(
            f"Manhattan distance adds horizontal and vertical {projected_crs} coordinate differences "
            "(mathematical L1 distance, not actual road-network travel distance)."
        ),
        details={
            "x1_m": fx1,
            "y1_m": fy1,
            "x2_m": fx2,
            "y2_m": fy2,
            "abs_dx_m": abs_dx,
            "abs_dy_m": abs_dy,
            "elbow_lat": corner_lat,
            "elbow_lon": corner_lon,
        },
    )


def manhattan_distance(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    projected_crs: str = CRS_PROJECTED,
) -> DistanceResult:
    """
    Calculate L1 Manhattan distance after projecting WGS84 coordinates to verified metric CRS.

    Rejects unprojected degree coordinates.
    """
    verify_projected_metric_crs(projected_crs)
    p_lat1, p_lon1 = validate_coordinate_pair(lat1, lon1)
    p_lat2, p_lon2 = validate_coordinate_pair(lat2, lon2)
    xs, ys = project_coords_to_utm([p_lat1, p_lat2], [p_lon1, p_lon2], projected_crs=projected_crs)
    return manhattan_from_xy(xs[0], ys[0], xs[1], ys[1], projected_crs=projected_crs)


def road_network_distance(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    base_url: str = OSRM_DEFAULT_BASE_URL,
    timeout_sec: float = 5.0,
    use_cache: bool = True,
    allow_network: bool = True,
) -> RoadRouteResult:
    """
    Query an optional OSRM routing service for real road-network driving distance.

    Never invents routes or substitutes Haversine distance when offline or errored;
    instead returns available=False with an explicit unavailable status and reason.
    """
    p_lat1, p_lon1 = validate_coordinate_pair(lat1, lon1)
    p_lat2, p_lon2 = validate_coordinate_pair(lat2, lon2)

    if p_lat1 == p_lat2 and p_lon1 == p_lon2:
        return RoadRouteResult(
            distance_m=0.0,
            distance_km=0.0,
            duration_sec=0.0,
            route_coords_latlon=[(p_lat1, p_lon1)],
            available=True,
            status="AVAILABLE",
            message="Origin and destination are identical (0.000 km road travel).",
            from_cache=False,
        )

    clean_base = base_url.rstrip("/")
    cache_key = (
        clean_base,
        round(p_lat1, 6),
        round(p_lon1, 6),
        round(p_lat2, 6),
        round(p_lon2, 6),
    )
    if use_cache and cache_key in _ROAD_ROUTE_CACHE:
        cached = _ROAD_ROUTE_CACHE[cache_key]
        return RoadRouteResult(
            distance_m=cached.distance_m,
            distance_km=cached.distance_km,
            duration_sec=cached.duration_sec,
            route_coords_latlon=cached.route_coords_latlon,
            available=cached.available,
            status=cached.status,
            message=cached.message,
            from_cache=True,
        )

    if not allow_network:
        return RoadRouteResult(
            distance_m=None,
            distance_km=None,
            duration_sec=None,
            route_coords_latlon=[],
            available=False,
            status="UNAVAILABLE",
            message=f"{ROAD_UNAVAILABLE_SUMMARY} (Network routing disabled.)",
            from_cache=False,
        )

    url = f"{clean_base}/route/v1/driving/{p_lon1:.6f},{p_lat1:.6f};{p_lon2:.6f},{p_lat2:.6f}"
    params = {"overview": "full", "geometries": "geojson"}
    headers = {"User-Agent": "ChargeMap-Academic-GIS/0.4"}

    try:
        resp = requests.get(url, params=params, headers=headers, timeout=float(timeout_sec))
        resp.raise_for_status()
        payload = resp.json()
    except requests.Timeout:
        return RoadRouteResult(
            distance_m=None,
            distance_km=None,
            duration_sec=None,
            route_coords_latlon=[],
            available=False,
            status="UNAVAILABLE",
            message=f"{ROAD_UNAVAILABLE_SUMMARY} (Timed out after {timeout_sec:.1f}s.)",
        )
    except (requests.RequestException, ValueError) as exc:
        return RoadRouteResult(
            distance_m=None,
            distance_km=None,
            duration_sec=None,
            route_coords_latlon=[],
            available=False,
            status="UNAVAILABLE",
            message=f"{ROAD_UNAVAILABLE_SUMMARY} ({exc})",
        )

    if not isinstance(payload, dict) or payload.get("code") != "Ok":
        code = payload.get("code", "INVALID") if isinstance(payload, dict) else "INVALID"
        return RoadRouteResult(
            distance_m=None,
            distance_km=None,
            duration_sec=None,
            route_coords_latlon=[],
            available=False,
            status="UNAVAILABLE",
            message=f"{ROAD_UNAVAILABLE_SUMMARY} (OSRM status: {code}.)",
        )

    routes = payload.get("routes")
    if not isinstance(routes, list) or len(routes) == 0 or not isinstance(routes[0], dict):
        return RoadRouteResult(
            distance_m=None,
            distance_km=None,
            duration_sec=None,
            route_coords_latlon=[],
            available=False,
            status="UNAVAILABLE",
            message=f"{ROAD_UNAVAILABLE_SUMMARY} (No route geometry returned.)",
        )

    top_route = routes[0]
    raw_dist = top_route.get("distance")
    raw_dur = top_route.get("duration")
    if not isinstance(raw_dist, (int, float)) or not math.isfinite(raw_dist) or raw_dist < 0:
        return RoadRouteResult(
            distance_m=None,
            distance_km=None,
            duration_sec=None,
            route_coords_latlon=[],
            available=False,
            status="UNAVAILABLE",
            message=f"{ROAD_UNAVAILABLE_SUMMARY} (Invalid route distance.)",
        )

    duration_sec = (
        float(raw_dur)
        if isinstance(raw_dur, (int, float)) and math.isfinite(raw_dur) and raw_dur >= 0
        else None
    )

    coords_latlon: list[tuple[float, float]] = []
    geom = top_route.get("geometry")
    if isinstance(geom, dict) and isinstance(geom.get("coordinates"), list):
        for pt in geom["coordinates"]:
            if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                try:
                    rlat, rlon = validate_coordinate_pair(float(pt[1]), float(pt[0]))
                    coords_latlon.append((rlat, rlon))
                except ValueError:
                    continue

    result = RoadRouteResult(
        distance_m=float(raw_dist),
        distance_km=float(raw_dist) / 1000.0,
        duration_sec=duration_sec,
        route_coords_latlon=coords_latlon,
        available=True,
        status="AVAILABLE",
        message="Actual driving route retrieved from OSRM road-network router.",
        from_cache=False,
    )

    if use_cache:
        if len(_ROAD_ROUTE_CACHE) >= _MAX_ROUTE_CACHE_SIZE:
            # Evict oldest entry (Python 3.7+ dict preserves insertion order)
            _ROAD_ROUTE_CACHE.pop(next(iter(_ROAD_ROUTE_CACHE)))
        _ROAD_ROUTE_CACHE[cache_key] = result

    return result


def compute_road_detour_ratio(
    road_distance_m: float | None,
    haversine_distance_m: float | None,
) -> float | None:
    """
    Compute Road Detour Ratio = Road Network Distance / Haversine Distance.

    Handles unavailable road routes and zero-distance pairs safely by returning None.
    A higher ratio indicates the road path is longer relative to direct separation
    (not a travel-time or traffic measurement).
    """
    if road_distance_m is None or haversine_distance_m is None:
        return None
    if not (math.isfinite(road_distance_m) and math.isfinite(haversine_distance_m)):
        return None
    if haversine_distance_m <= 0.0 or road_distance_m < 0.0:
        return None
    return float(road_distance_m / haversine_distance_m)


def compare_all_distances(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    projected_crs: str = CRS_PROJECTED,
    include_road: bool = True,
    allow_road_network: bool = True,
    osrm_base_url: str = OSRM_DEFAULT_BASE_URL,
    timeout_sec: float = 5.0,
) -> dict[str, Any]:
    """
    Compute all supported distance measures for a single coordinate pair.

    Returns both structured DistanceResult/RoadRouteResult objects, optional
    detour ratio, and a standardized comparison DataFrame.
    """
    hav = haversine_distance(lat1, lon1, lat2, lon2)
    euc = euclidean_distance(lat1, lon1, lat2, lon2, projected_crs=projected_crs)
    man = manhattan_distance(lat1, lon1, lat2, lon2, projected_crs=projected_crs)

    if include_road:
        road = road_network_distance(
            lat1,
            lon1,
            lat2,
            lon2,
            base_url=osrm_base_url,
            timeout_sec=timeout_sec,
            allow_network=allow_road_network,
        )
    else:
        road = RoadRouteResult(
            distance_m=None,
            distance_km=None,
            duration_sec=None,
            route_coords_latlon=[],
            available=False,
            status="UNAVAILABLE",
            message=f"{ROAD_UNAVAILABLE_SUMMARY} (Not requested.)",
        )

    detour_ratio = (
        compute_road_detour_ratio(road.distance_m, hav.distance_m)
        if road.available
        else None
    )

    rows = [
        {
            "method": "Haversine",
            "category": "Straight-line (Geodesic)",
            "distance_km": round(hav.distance_km, 4) if hav.distance_km is not None else None,
            "distance_m": round(hav.distance_m, 2) if hav.distance_m is not None else None,
            "unit": "km",
            "availability": "Available",
            "crs_or_source": CRS_GEOGRAPHIC,
            "notes": hav.message,
        },
        {
            "method": "Euclidean",
            "category": "Straight-line (Projected Planar)",
            "distance_km": round(euc.distance_km, 4) if euc.distance_km is not None else None,
            "distance_m": round(euc.distance_m, 2) if euc.distance_m is not None else None,
            "unit": "km",
            "availability": "Available",
            "crs_or_source": projected_crs,
            "notes": euc.message,
        },
        {
            "method": "Manhattan",
            "category": "Axis-aligned L1 (Projected Grid)",
            "distance_km": round(man.distance_km, 4) if man.distance_km is not None else None,
            "distance_m": round(man.distance_m, 2) if man.distance_m is not None else None,
            "unit": "km",
            "availability": "Available",
            "crs_or_source": projected_crs,
            "notes": man.message,
        },
        {
            "method": "Road network",
            "category": "Road-network travel (OSRM)",
            "distance_km": round(road.distance_km, 4) if road.available and road.distance_km is not None else None,
            "distance_m": round(road.distance_m, 2) if road.available and road.distance_m is not None else None,
            "unit": "km",
            "availability": "Available" if road.available else "Unavailable",
            "crs_or_source": "OSRM Routing API" if road.available else "Offline / Unavailable",
            "notes": road.message,
        },
    ]

    return {
        "haversine": hav,
        "euclidean": euc,
        "manhattan": man,
        "road_network": road,
        "detour_ratio": detour_ratio,
        "comparison_df": pd.DataFrame(rows),
    }


def compute_distance_matrix(
    origins_df: pd.DataFrame,
    destinations_df: pd.DataFrame,
    origin_id_col: str,
    dest_id_col: str,
    method: str = "haversine",
    lat_col: str = "latitude",
    lon_col: str = "longitude",
    projected_crs: str = CRS_PROJECTED,
    unit: str = "km",
) -> pd.DataFrame:
    """
    Compute a vectorized pairwise distance matrix between origins and destinations.

    Supports 'haversine', 'euclidean' (projected UTM), and 'manhattan' (projected UTM).
    Returns a DataFrame indexed by origin IDs with destination IDs as columns.
    """
    method_key = method.strip().lower()
    if method_key not in SUPPORTED_MATRIX_DISTANCE_METHODS:
        raise ValueError(
            f"Unsupported matrix distance method '{method}'. "
            f"Supported methods: {SUPPORTED_MATRIX_DISTANCE_METHODS}."
        )
    if unit not in ("km", "m"):
        raise ValueError("Unit must be 'km' or 'm'.")
    if origins_df is None or len(origins_df) == 0:
        raise ValueError("origins_df must contain at least one location.")
    if destinations_df is None or len(destinations_df) == 0:
        raise ValueError("destinations_df must contain at least one location.")

    o_lats = origins_df[lat_col].to_numpy(dtype=float)
    o_lons = origins_df[lon_col].to_numpy(dtype=float)
    d_lats = destinations_df[lat_col].to_numpy(dtype=float)
    d_lons = destinations_df[lon_col].to_numpy(dtype=float)

    # Validate coordinates
    if not (np.all(np.isfinite(o_lats)) and np.all(np.isfinite(o_lons))):
        raise ValueError("Origin coordinates contain NaN or Inf.")
    if not (np.all(np.isfinite(d_lats)) and np.all(np.isfinite(d_lons))):
        raise ValueError("Destination coordinates contain NaN or Inf.")
    if np.any((o_lats < -90.0) | (o_lats > 90.0)) or np.any((d_lats < -90.0) | (d_lats > 90.0)):
        raise ValueError("Latitudes must lie within [-90, 90] degrees.")
    if np.any((o_lons < -180.0) | (o_lons > 180.0)) or np.any((d_lons < -180.0) | (d_lons > 180.0)):
        raise ValueError("Longitudes must lie within [-180, 180] degrees.")

    if method_key == "haversine":
        phi1 = np.radians(o_lats)[:, None]
        lam1 = np.radians(o_lons)[:, None]
        phi2 = np.radians(d_lats)[None, :]
        lam2 = np.radians(d_lons)[None, :]
        dphi = phi2 - phi1
        dlam = lam2 - lam1
        a = np.sin(dphi / 2.0) ** 2 + np.cos(phi1) * np.cos(phi2) * (np.sin(dlam / 2.0) ** 2)
        a = np.clip(a, 0.0, 1.0)
        dist_m = 2.0 * EARTH_RADIUS_MEAN_M * np.arcsin(np.sqrt(a))
    else:
        verify_projected_metric_crs(projected_crs)
        ox, oy = project_coords_to_utm(o_lats, o_lons, projected_crs=projected_crs)
        dx, dy = project_coords_to_utm(d_lats, d_lons, projected_crs=projected_crs)
        diff_x = dx[None, :] - ox[:, None]
        diff_y = dy[None, :] - oy[:, None]
        if method_key == "euclidean":
            dist_m = np.hypot(diff_x, diff_y)
        else:  # manhattan
            dist_m = np.abs(diff_x) + np.abs(diff_y)

    values = dist_m / 1000.0 if unit == "km" else dist_m
    origin_ids = origins_df[origin_id_col].astype(str).tolist()
    dest_ids = destinations_df[dest_id_col].astype(str).tolist()
    return pd.DataFrame(values, index=origin_ids, columns=dest_ids)
