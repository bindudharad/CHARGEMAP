"""Pairwise distance matrix and road-network routing service for Coverage Analysis."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
import json
import logging
import math
from pathlib import Path
from typing import Any, Sequence

import networkx as nx
import numpy as np
import pandas as pd
from pyproj import Transformer
import requests
from scipy.spatial import cKDTree

from src.analysis.analysis_validation import (
    AnalysisValidationError,
    validate_required_columns,
    verify_projected_metric_crs,
)
from src.analysis.distance_engine import (
    OSRM_DEFAULT_BASE_URL,
    compute_distance_matrix,
    project_coords_to_utm,
    road_network_distance,
)
from src.utils.config import RAW_ROADS_DIR
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED

logger = logging.getLogger(__name__)

COVERAGE_DISTANCE_METHODS: dict[str, str] = {
    "haversine": "Haversine (Great-Circle, EPSG:4326)",
    "euclidean": "Euclidean (Projected Planar, EPSG:32643)",
    "road_network_local": "Road Network (Local OSM Graph, EPSG:32643)",
    "road_network_osrm": "Road Network (OSRM Table API, Online)",
}

PAIR_AVAILABLE = "AVAILABLE"
PAIR_UNREACHABLE = "UNREACHABLE"
PAIR_UNAVAILABLE = "UNAVAILABLE"

# In-memory cache for distance matrices and OSRM table batches
_DISTANCE_MATRIX_CACHE: dict[tuple[Any, ...], "CoverageDistanceMatrix"] = {}
_OSRM_TABLE_CACHE: dict[tuple[Any, ...], dict[str, Any]] = {}


@dataclass(frozen=True)
class LocalRoadGraph:
    """Routable directed OSM street graph in projected metric coordinates."""

    graph: nx.DiGraph
    node_ids: np.ndarray
    node_xy_m: np.ndarray
    node_latlon: dict[int, tuple[float, float]]
    kdtree: cKDTree
    projected_crs: str
    way_count: int
    edge_count: int
    source_path: str
    snapping_note: str


@dataclass
class CoverageDistanceMatrix:
    """Pairwise origin-to-station distance matrix with explicit per-pair availability states."""

    matrix_km: pd.DataFrame
    status_matrix: pd.DataFrame
    method: str
    method_label: str
    crs_used: str
    unit: str
    total_pairs: int
    available_pairs: int
    unreachable_pairs: int
    unavailable_pairs: int
    overall_status: str  # "COMPLETE" | "PARTIAL" | "UNAVAILABLE"
    status_message: str
    snapping_info: dict[str, Any] = field(default_factory=dict)
    from_cache: bool = False


@dataclass(frozen=True)
class RoadRouteGeometryResult:
    """Actual road-network polyline and distance between an origin and station."""

    available: bool
    status: str  # "AVAILABLE" | "UNREACHABLE" | "UNAVAILABLE"
    distance_km: float | None
    route_coords_latlon: list[tuple[float, float]]
    method: str
    message: str


def clear_coverage_distance_cache() -> None:
    """Clear cached coverage distance matrices, OSRM table responses, and road graph."""
    _DISTANCE_MATRIX_CACHE.clear()
    _OSRM_TABLE_CACHE.clear()
    load_local_osm_road_graph.cache_clear()


@lru_cache(maxsize=2)
def load_local_osm_road_graph(
    raw_osm_path_str: str | None = None,
    projected_crs: str = CRS_PROJECTED,
) -> LocalRoadGraph | None:
    """
    Build a directed NetworkX street graph from cached raw OSM Overpass JSON.

    Uses actual OSM node topology (shared node IDs across ways), metric edge lengths
    in EPSG:32643, and OSM oneway tags ('yes'/'true'/'1'/'-1'). Returns None if file
    is missing or contains no routable ways.
    """
    verify_projected_metric_crs(projected_crs)
    path = Path(raw_osm_path_str) if raw_osm_path_str else (RAW_ROADS_DIR / "tumakuru_osm_roads_raw.json")
    if not path.exists():
        return None

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("Failed to parse raw OSM road file %s: %s", path, exc)
        return None

    elements = payload.get("elements") or []
    raw_nodes: dict[int, tuple[float, float]] = {}
    for el in elements:
        if el.get("type") == "node" and "lat" in el and "lon" in el:
            raw_nodes[int(el["id"])] = (float(el["lat"]), float(el["lon"]))

    if not raw_nodes:
        return None

    transformer = Transformer.from_crs(CRS_GEOGRAPHIC, projected_crs, always_xy=True)
    node_xy: dict[int, tuple[float, float]] = {}
    for nid, (lat, lon) in raw_nodes.items():
        x, y = transformer.transform(lon, lat)
        node_xy[nid] = (float(x), float(y))

    graph = nx.DiGraph()
    way_count = 0
    for el in elements:
        if el.get("type") != "way":
            continue
        tags = el.get("tags") or {}
        if not tags.get("highway"):
            continue
        nds = el.get("nodes") or []
        if len(nds) < 2:
            continue
        way_count += 1
        oneway_val = str(tags.get("oneway", "no")).strip().lower()
        is_forward_only = oneway_val in ("yes", "true", "1")
        is_reverse_only = oneway_val == "-1"
        hwy = str(tags.get("highway", ""))

        for u_raw, v_raw in zip(nds[:-1], nds[1:]):
            u, v = int(u_raw), int(v_raw)
            if u not in node_xy or v not in node_xy or u == v:
                continue
            ux, uy = node_xy[u]
            vx, vy = node_xy[v]
            seg_len_m = math.hypot(vx - ux, vy - uy)
            if is_reverse_only:
                graph.add_edge(v, u, weight=seg_len_m, highway=hwy)
            elif is_forward_only:
                graph.add_edge(u, v, weight=seg_len_m, highway=hwy)
            else:
                graph.add_edge(u, v, weight=seg_len_m, highway=hwy)
                graph.add_edge(v, u, weight=seg_len_m, highway=hwy)

    if graph.number_of_nodes() == 0 or graph.number_of_edges() == 0:
        return None

    node_ids = np.array(list(graph.nodes()), dtype=np.int64)
    coords_xy = np.array([node_xy[int(nid)] for nid in node_ids], dtype=float)
    kdtree = cKDTree(coords_xy)

    return LocalRoadGraph(
        graph=graph,
        node_ids=node_ids,
        node_xy_m=coords_xy,
        node_latlon=raw_nodes,
        kdtree=kdtree,
        projected_crs=projected_crs,
        way_count=way_count,
        edge_count=graph.number_of_edges(),
        source_path=str(path),
        snapping_note=(
            "Origins and stations are snapped in projected EPSG:32643 metres to the nearest OSM "
            "road graph node via Euclidean cKDTree lookup; total route distance includes "
            "origin-to-node + shortest-path + node-to-destination snapping connectors."
        ),
    )


def _compute_local_road_matrix(
    origins_df: pd.DataFrame,
    stations_df: pd.DataFrame,
    origin_id_col: str,
    station_id_col: str,
    road_graph: LocalRoadGraph | None,
    projected_crs: str,
) -> CoverageDistanceMatrix:
    o_ids = origins_df[origin_id_col].astype(str).tolist()
    s_ids = stations_df[station_id_col].astype(str).tolist()
    n_o, n_s = len(o_ids), len(s_ids)
    total_pairs = n_o * n_s

    if road_graph is None:
        nan_mat = pd.DataFrame(np.full((n_o, n_s), np.nan, dtype=float), index=o_ids, columns=s_ids)
        stat_mat = pd.DataFrame(np.full((n_o, n_s), PAIR_UNAVAILABLE, dtype=object), index=o_ids, columns=s_ids)
        return CoverageDistanceMatrix(
            matrix_km=nan_mat,
            status_matrix=stat_mat,
            method="road_network_local",
            method_label=COVERAGE_DISTANCE_METHODS["road_network_local"],
            crs_used="Road Graph Unavailable",
            unit="km",
            total_pairs=total_pairs,
            available_pairs=0,
            unreachable_pairs=0,
            unavailable_pairs=total_pairs,
            overall_status="UNAVAILABLE",
            status_message=(
                "Local OSM road graph could not be built (raw OSM road topology missing or invalid). "
                "No straight-line fallback was substituted."
            ),
        )

    ox, oy = project_coords_to_utm(
        origins_df["latitude"].to_numpy(dtype=float),
        origins_df["longitude"].to_numpy(dtype=float),
        projected_crs=projected_crs,
    )
    sx, sy = project_coords_to_utm(
        stations_df["latitude"].to_numpy(dtype=float),
        stations_df["longitude"].to_numpy(dtype=float),
        projected_crs=projected_crs,
    )

    o_snap_m, o_node_idx = road_graph.kdtree.query(np.column_stack([ox, oy]))
    s_snap_m, s_node_idx = road_graph.kdtree.query(np.column_stack([sx, sy]))
    o_nodes = [int(road_graph.node_ids[idx]) for idx in o_node_idx]
    s_nodes = [int(road_graph.node_ids[idx]) for idx in s_node_idx]

    dist_km = np.full((n_o, n_s), np.nan, dtype=float)
    status_arr = np.full((n_o, n_s), PAIR_UNREACHABLE, dtype=object)

    g_rev = road_graph.graph.reverse(copy=False)
    avail_count = 0
    unreach_count = 0
    dijkstra_cache: dict[int, dict[int, float]] = {}

    for j, sn in enumerate(s_nodes):
        if sn not in dijkstra_cache:
            dijkstra_cache[sn] = nx.single_source_dijkstra_path_length(g_rev, sn, weight="weight")
        lengths = dijkstra_cache[sn]
        for i, dn in enumerate(o_nodes):
            if dn in lengths:
                total_m = float(lengths[dn] + o_snap_m[i] + s_snap_m[j])
                dist_km[i, j] = total_m / 1000.0
                status_arr[i, j] = PAIR_AVAILABLE
                avail_count += 1
            else:
                unreach_count += 1

    overall = "COMPLETE" if avail_count == total_pairs else ("PARTIAL" if avail_count > 0 else "UNAVAILABLE")
    msg = (
        f"Local OSM NetworkX shortest paths: {avail_count:,}/{total_pairs:,} pairs routed "
        f"({unreach_count:,} unreachable on directed graph)."
    )

    return CoverageDistanceMatrix(
        matrix_km=pd.DataFrame(dist_km, index=o_ids, columns=s_ids),
        status_matrix=pd.DataFrame(status_arr, index=o_ids, columns=s_ids),
        method="road_network_local",
        method_label=COVERAGE_DISTANCE_METHODS["road_network_local"],
        crs_used=f"{projected_crs} (OSM NetworkX DiGraph)",
        unit="km",
        total_pairs=total_pairs,
        available_pairs=avail_count,
        unreachable_pairs=unreach_count,
        unavailable_pairs=0,
        overall_status=overall,
        status_message=msg,
        snapping_info={
            "graph_nodes": road_graph.graph.number_of_nodes(),
            "graph_edges": road_graph.edge_count,
            "graph_ways": road_graph.way_count,
            "max_origin_snap_m": round(float(np.max(o_snap_m)) if len(o_snap_m) else 0.0, 2),
            "mean_origin_snap_m": round(float(np.mean(o_snap_m)) if len(o_snap_m) else 0.0, 2),
            "max_station_snap_m": round(float(np.max(s_snap_m)) if len(s_snap_m) else 0.0, 2),
            "snapping_note": road_graph.snapping_note,
        },
    )


def _query_osrm_table_batch(
    o_coords: list[tuple[float, float]],
    d_coords: list[tuple[float, float]],
    base_url: str,
    timeout_sec: float,
) -> dict[str, Any]:
    """Query OSRM /table/v1/driving endpoint with caching and explicit failure classification."""
    clean_base = base_url.rstrip("/")
    cache_key = (
        clean_base,
        tuple((round(la, 6), round(lo, 6)) for la, lo in o_coords),
        tuple((round(la, 6), round(lo, 6)) for la, lo in d_coords),
    )
    if cache_key in _OSRM_TABLE_CACHE:
        return _OSRM_TABLE_CACHE[cache_key]

    all_coords = o_coords + d_coords
    coord_str = ";".join(f"{lo:.6f},{la:.6f}" for la, lo in all_coords)
    sources_str = ";".join(str(idx) for idx in range(len(o_coords)))
    dests_str = ";".join(str(len(o_coords) + idx) for idx in range(len(d_coords)))
    url = f"{clean_base}/table/v1/driving/{coord_str}"
    params = {
        "sources": sources_str,
        "destinations": dests_str,
        "annotations": "distance",
    }
    headers = {"User-Agent": "ChargeMap-Coverage-GIS/0.7"}

    try:
        resp = requests.get(url, params=params, headers=headers, timeout=float(timeout_sec))
        resp.raise_for_status()
        payload = resp.json()
    except requests.Timeout:
        return {"ok": False, "reason": f"OSRM table request timed out after {timeout_sec:.1f}s."}
    except (requests.RequestException, ValueError) as exc:
        return {"ok": False, "reason": f"OSRM table request failed: {exc}"}

    if not isinstance(payload, dict) or payload.get("code") != "Ok":
        code = payload.get("code", "INVALID") if isinstance(payload, dict) else "INVALID"
        return {"ok": False, "reason": f"OSRM table returned status '{code}'."}

    distances = payload.get("distances")
    if not isinstance(distances, list) or len(distances) != len(o_coords):
        return {"ok": False, "reason": "OSRM table response returned malformed distances matrix."}

    res = {"ok": True, "distances_m": distances}
    if len(_OSRM_TABLE_CACHE) < 256:
        _OSRM_TABLE_CACHE[cache_key] = res
    return res


def _compute_osrm_road_matrix(
    origins_df: pd.DataFrame,
    stations_df: pd.DataFrame,
    origin_id_col: str,
    station_id_col: str,
    allow_network: bool,
    osrm_base_url: str,
    timeout_sec: float,
    batch_size: int = 40,
    max_requests: int = 25,
) -> CoverageDistanceMatrix:
    o_ids = origins_df[origin_id_col].astype(str).tolist()
    s_ids = stations_df[station_id_col].astype(str).tolist()
    n_o, n_s = len(o_ids), len(s_ids)
    total_pairs = n_o * n_s

    dist_km = np.full((n_o, n_s), np.nan, dtype=float)
    status_arr = np.full((n_o, n_s), PAIR_UNAVAILABLE, dtype=object)

    if not allow_network:
        return CoverageDistanceMatrix(
            matrix_km=pd.DataFrame(dist_km, index=o_ids, columns=s_ids),
            status_matrix=pd.DataFrame(status_arr, index=o_ids, columns=s_ids),
            method="road_network_osrm",
            method_label=COVERAGE_DISTANCE_METHODS["road_network_osrm"],
            crs_used="OSRM Road Network (Disabled)",
            unit="km",
            total_pairs=total_pairs,
            available_pairs=0,
            unreachable_pairs=0,
            unavailable_pairs=total_pairs,
            overall_status="UNAVAILABLE",
            status_message=(
                "Online OSRM routing is disabled (allow_network=False). "
                "Switch to Local OSM Graph or enable OSRM network routing; no Haversine fallback was applied."
            ),
        )

    o_coords = [(float(r["latitude"]), float(r["longitude"])) for _, r in origins_df.iterrows()]
    s_coords = [(float(r["latitude"]), float(r["longitude"])) for _, r in stations_df.iterrows()]

    req_count = 0
    avail_count = 0
    unreach_count = 0
    unavail_count = 0
    failure_reasons: list[str] = []

    effective_batch = max(1, min(int(batch_size), 90 - min(n_s, 50)))
    for start in range(0, n_o, effective_batch):
        end = min(n_o, start + effective_batch)
        if req_count >= max_requests:
            unavail_count += (end - start) * n_s
            failure_reasons.append(f"Request cap ({max_requests}) reached.")
            continue

        req_count += 1
        batch_res = _query_osrm_table_batch(
            o_coords[start:end],
            s_coords,
            base_url=osrm_base_url,
            timeout_sec=timeout_sec,
        )
        if not batch_res.get("ok"):
            unavail_count += (end - start) * n_s
            failure_reasons.append(str(batch_res.get("reason", "Unknown OSRM error")))
            continue

        mat_m = batch_res["distances_m"]
        for local_i, row_vals in enumerate(mat_m):
            global_i = start + local_i
            if not isinstance(row_vals, list) or len(row_vals) != n_s:
                unavail_count += n_s
                continue
            for j, val in enumerate(row_vals):
                if val is None:
                    # OSRM returns null when no drivable route exists between valid coordinates
                    status_arr[global_i, j] = PAIR_UNREACHABLE
                    unreach_count += 1
                elif isinstance(val, (int, float)) and math.isfinite(val) and val >= 0.0:
                    dist_km[global_i, j] = float(val) / 1000.0
                    status_arr[global_i, j] = PAIR_AVAILABLE
                    avail_count += 1
                else:
                    status_arr[global_i, j] = PAIR_UNAVAILABLE
                    unavail_count += 1

    if unavail_count == total_pairs:
        overall = "UNAVAILABLE"
    elif unavail_count > 0 or unreach_count > 0:
        overall = "PARTIAL"
    else:
        overall = "COMPLETE"

    reason_note = f" Issues: {'; '.join(sorted(set(failure_reasons)))}" if failure_reasons else ""
    msg = (
        f"OSRM batched table routing ({req_count} request(s)): "
        f"{avail_count:,} available, {unreach_count:,} unreachable, {unavail_count:,} unavailable.{reason_note}"
    )

    return CoverageDistanceMatrix(
        matrix_km=pd.DataFrame(dist_km, index=o_ids, columns=s_ids),
        status_matrix=pd.DataFrame(status_arr, index=o_ids, columns=s_ids),
        method="road_network_osrm",
        method_label=COVERAGE_DISTANCE_METHODS["road_network_osrm"],
        crs_used="OSRM Driving Network",
        unit="km",
        total_pairs=total_pairs,
        available_pairs=avail_count,
        unreachable_pairs=unreach_count,
        unavailable_pairs=unavail_count,
        overall_status=overall,
        status_message=msg,
    )


def compute_coverage_distance_matrix(
    origins_df: pd.DataFrame,
    stations_df: pd.DataFrame,
    method: str = "haversine",
    origin_id_col: str = "cell_id",
    station_id_col: str = "station_id",
    projected_crs: str = CRS_PROJECTED,
    use_cache: bool = True,
    dataset_fingerprint: str = "",
    road_graph: LocalRoadGraph | None = None,
    allow_osrm_network: bool = False,
    osrm_base_url: str = OSRM_DEFAULT_BASE_URL,
    osrm_timeout_sec: float = 5.0,
    osrm_batch_size: int = 40,
    osrm_max_requests: int = 25,
) -> CoverageDistanceMatrix:
    """
    Compute a pairwise demand-cell-to-station distance matrix in kilometres.

    Explicitly separates AVAILABLE, UNREACHABLE, and UNAVAILABLE pair statuses and
    never silently substitutes Haversine when road routing fails or is unavailable.
    """
    validate_required_columns(origins_df, "Demand Cells", [origin_id_col, "latitude", "longitude"])
    validate_required_columns(stations_df, "Stations", [station_id_col, "latitude", "longitude"])

    method_key = method.strip().lower()
    if method_key not in COVERAGE_DISTANCE_METHODS:
        raise AnalysisValidationError(
            f"Unsupported coverage distance method '{method}'. "
            f"Supported: {list(COVERAGE_DISTANCE_METHODS.keys())}."
        )

    o_ids = origins_df[origin_id_col].astype(str).tolist()
    s_ids = stations_df[station_id_col].astype(str).tolist()
    cache_key = (
        dataset_fingerprint,
        method_key,
        projected_crs,
        tuple(o_ids),
        tuple(s_ids),
        allow_osrm_network if method_key == "road_network_osrm" else None,
        osrm_base_url if method_key == "road_network_osrm" else None,
    )
    if use_cache and road_graph is None and cache_key in _DISTANCE_MATRIX_CACHE:
        cached = _DISTANCE_MATRIX_CACHE[cache_key]
        return CoverageDistanceMatrix(
            matrix_km=cached.matrix_km.copy(),
            status_matrix=cached.status_matrix.copy(),
            method=cached.method,
            method_label=cached.method_label,
            crs_used=cached.crs_used,
            unit=cached.unit,
            total_pairs=cached.total_pairs,
            available_pairs=cached.available_pairs,
            unreachable_pairs=cached.unreachable_pairs,
            unavailable_pairs=cached.unavailable_pairs,
            overall_status=cached.overall_status,
            status_message=cached.status_message,
            snapping_info=dict(cached.snapping_info),
            from_cache=True,
        )

    if method_key in ("haversine", "euclidean"):
        mat_df = compute_distance_matrix(
            origins_df=origins_df,
            destinations_df=stations_df,
            origin_id_col=origin_id_col,
            dest_id_col=station_id_col,
            method=method_key,
            projected_crs=projected_crs,
            unit="km",
        )
        stat_df = pd.DataFrame(
            np.full(mat_df.shape, PAIR_AVAILABLE, dtype=object),
            index=mat_df.index,
            columns=mat_df.columns,
        )
        total_pairs = int(mat_df.size)
        crs_used = CRS_GEOGRAPHIC if method_key == "haversine" else projected_crs
        result = CoverageDistanceMatrix(
            matrix_km=mat_df,
            status_matrix=stat_df,
            method=method_key,
            method_label=COVERAGE_DISTANCE_METHODS[method_key],
            crs_used=crs_used,
            unit="km",
            total_pairs=total_pairs,
            available_pairs=total_pairs,
            unreachable_pairs=0,
            unavailable_pairs=0,
            overall_status="COMPLETE",
            status_message=(
                f"Complete {COVERAGE_DISTANCE_METHODS[method_key]} matrix across "
                f"{len(o_ids)} cells × {len(s_ids)} stations ({total_pairs:,} pairs)."
            ),
        )
    elif method_key == "road_network_local":
        active_graph = road_graph if road_graph is not None else load_local_osm_road_graph(projected_crs=projected_crs)
        result = _compute_local_road_matrix(
            origins_df=origins_df,
            stations_df=stations_df,
            origin_id_col=origin_id_col,
            station_id_col=station_id_col,
            road_graph=active_graph,
            projected_crs=projected_crs,
        )
    else:  # road_network_osrm
        result = _compute_osrm_road_matrix(
            origins_df=origins_df,
            stations_df=stations_df,
            origin_id_col=origin_id_col,
            station_id_col=station_id_col,
            allow_network=allow_osrm_network,
            osrm_base_url=osrm_base_url,
            timeout_sec=osrm_timeout_sec,
            batch_size=osrm_batch_size,
            max_requests=osrm_max_requests,
        )

    if use_cache and road_graph is None and result.overall_status != "UNAVAILABLE":
        if len(_DISTANCE_MATRIX_CACHE) >= 32:
            _DISTANCE_MATRIX_CACHE.pop(next(iter(_DISTANCE_MATRIX_CACHE)))
        _DISTANCE_MATRIX_CACHE[cache_key] = result

    return result


def compute_route_geometry(
    origin_lat: float,
    origin_lon: float,
    dest_lat: float,
    dest_lon: float,
    method: str = "road_network_local",
    projected_crs: str = CRS_PROJECTED,
    road_graph: LocalRoadGraph | None = None,
    allow_osrm_network: bool = False,
    osrm_base_url: str = OSRM_DEFAULT_BASE_URL,
) -> RoadRouteGeometryResult:
    """Compute an actual road-network polyline between one cell and one station for map display."""
    method_key = method.strip().lower()
    if method_key == "road_network_osrm":
        res = road_network_distance(
            origin_lat,
            origin_lon,
            dest_lat,
            dest_lon,
            base_url=osrm_base_url,
            allow_network=allow_osrm_network,
        )
        return RoadRouteGeometryResult(
            available=res.available,
            status=res.status,
            distance_km=res.distance_km,
            route_coords_latlon=res.route_coords_latlon,
            method="road_network_osrm",
            message=res.message,
        )

    active_graph = road_graph if road_graph is not None else load_local_osm_road_graph(projected_crs=projected_crs)
    if active_graph is None:
        return RoadRouteGeometryResult(
            available=False,
            status=PAIR_UNAVAILABLE,
            distance_km=None,
            route_coords_latlon=[],
            method="road_network_local",
            message="Local OSM road graph unavailable; cannot render street route.",
        )

    ox, oy = project_coords_to_utm([origin_lat], [origin_lon], projected_crs=projected_crs)
    dx, dy = project_coords_to_utm([dest_lat], [dest_lon], projected_crs=projected_crs)
    o_snap, o_idx = active_graph.kdtree.query([ox[0], oy[0]])
    d_snap, d_idx = active_graph.kdtree.query([dx[0], dy[0]])
    o_node = int(active_graph.node_ids[int(o_idx)])
    d_node = int(active_graph.node_ids[int(d_idx)])

    try:
        path_nodes = nx.shortest_path(active_graph.graph, source=o_node, target=d_node, weight="weight")
        path_len_m = nx.path_weight(active_graph.graph, path_nodes, weight="weight")
        total_km = (float(path_len_m) + float(o_snap) + float(d_snap)) / 1000.0
        coords = [(float(origin_lat), float(origin_lon))]
        coords.extend(active_graph.node_latlon[int(nid)] for nid in path_nodes)
        coords.append((float(dest_lat), float(dest_lon)))
        return RoadRouteGeometryResult(
            available=True,
            status=PAIR_AVAILABLE,
            distance_km=round(total_km, 4),
            route_coords_latlon=coords,
            method="road_network_local",
            message="Shortest path calculated on local OSM NetworkX DiGraph.",
        )
    except nx.NetworkXNoPath:
        return RoadRouteGeometryResult(
            available=False,
            status=PAIR_UNREACHABLE,
            distance_km=None,
            route_coords_latlon=[],
            method="road_network_local",
            message="Destination node is unreachable from origin node on the directed OSM road graph.",
        )
