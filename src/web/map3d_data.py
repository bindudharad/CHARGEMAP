"""Data payload builder for the ChargeMap 3D EV Infrastructure Intelligence Map.

All values are read from existing ChargeMap datasets and the latest completed integrated
analysis run (``data/analysis_runs/<RUN_ID>``). Station/candidate intelligence metrics are
deterministic re-derivations using the run's own configuration (Haversine distance,
coverage threshold, demand weight field). Nothing here alters stored analytical outputs.

Missing attributes are reported explicitly as unavailable; they are never guessed.
"""

from __future__ import annotations

import json
import math
import threading
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import Point

from src.utils.config import DATA_DIR, PROCESSED_DATA_DIR, PROCESSED_ROADS_DIR, SYNTHETIC_DATA_DIR
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED
from src.web.map3d_real_data import build_real_world_modes

EARTH_RADIUS_KM = 6371.0088  # identical to src/analysis/distance_engine.EARTH_RADIUS_MEAN_M
ANALYSIS_RUNS_DIR = DATA_DIR / "analysis_runs"
NOT_AVAILABLE = "Not available in current dataset"

REQUIRED_RUN_FILES: tuple[str, ...] = (
    "01_master_analytical_dataset.csv",
    "04_clustering_assignments.csv",
    "05_cluster_summaries.csv",
    "06_coverage_results.csv",
    "07_underserved_areas.csv",
    "08_optimization_selected_locations.csv",
    "09_optimization_coverage_improvement.csv",
    "12_workflow_configuration.json",
    "17_candidate_cell_traceability.csv",
)

DISTANCE_BANDS_KM: tuple[float, ...] = (0.0, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0)
MAJOR_ROAD_TYPES = {
    "motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link",
    "secondary", "secondary_link", "tertiary", "tertiary_link",
}

_CACHE_LOCK = threading.Lock()
_CACHE: dict[str, Any] = {}


# --------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------
def _f(value: Any, ndigits: int | None = 4) -> float | None:
    """Convert to a JSON-safe float (None when missing/non-finite)."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    return round(v, ndigits) if ndigits is not None else v


def _jsonable(obj: Any) -> Any:
    """Recursively convert numpy scalars/arrays and non-finite floats into JSON-safe values."""
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return [_jsonable(v) for v in obj.tolist()]
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        v = float(obj)
        return v if math.isfinite(v) else None
    return obj


def _s(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    text = str(value).strip()
    return text if text and text.lower() not in {"nan", "none"} else None


def haversine_matrix_km(lat_a: np.ndarray, lon_a: np.ndarray, lat_b: np.ndarray, lon_b: np.ndarray) -> np.ndarray:
    """Pairwise great-circle distance matrix (len(a) x len(b)) in km, R = 6371.0088 km."""
    la1 = np.radians(np.asarray(lat_a, dtype=float))[:, None]
    lo1 = np.radians(np.asarray(lon_a, dtype=float))[:, None]
    la2 = np.radians(np.asarray(lat_b, dtype=float))[None, :]
    lo2 = np.radians(np.asarray(lon_b, dtype=float))[None, :]
    a = np.sin((la2 - la1) / 2.0) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def speed_classification(power_kw: float | None, charger_type: str | None) -> str | None:
    """ChargeMap display rule deriving a speed class from power_kw (documented, not measured)."""
    if power_kw is None:
        return None
    ct = (charger_type or "").upper()
    if power_kw <= 7.4:
        return "Slow AC (≤ 7.4 kW)"
    if power_kw <= 22.0:
        return "Fast AC (11–22 kW)"
    if power_kw < 100.0:
        return f"DC Fast (50–99 kW){'' if ct == 'DC' else ' — type mismatch'}"
    return "DC High-Power (≥ 100 kW)"


def find_latest_run(runs_root: Path = ANALYSIS_RUNS_DIR) -> Path | None:
    """Newest analysis run directory whose manifest reports completion and has all required exports."""
    if not runs_root.exists():
        return None
    for child in sorted((p for p in runs_root.iterdir() if p.is_dir()), reverse=True):
        manifest = child / "logs" / "workflow_manifest.json"
        if not manifest.exists():
            continue
        try:
            status = str(json.loads(manifest.read_text(encoding="utf-8")).get("overall_status", ""))
        except (OSError, ValueError):
            continue
        if not status.upper().startswith("COMPLETED"):
            continue
        if all((child / "exports" / name).exists() for name in REQUIRED_RUN_FILES):
            return child
    return None


def _source_signature(run_dir: Path | None, grid_path: Path) -> tuple:
    rw_dir = DATA_DIR / "processed" / "real_world"
    paths = [
        SYNTHETIC_DATA_DIR / "charging_stations.csv",
        SYNTHETIC_DATA_DIR / "candidate_sites.csv",
        SYNTHETIC_DATA_DIR / "ev_demand.csv",
        SYNTHETIC_DATA_DIR / "scenario_metadata.json",
        PROCESSED_DATA_DIR / "boundaries" / "study_area.geojson",
        grid_path,
        rw_dir / "charging_stations" / "tumakuru_bee_sites_municipal.csv",
        rw_dir / "charging_stations" / "tumakuru_bee_duplicate_review.csv",
        rw_dir / "master_real_dataset" / "tumakuru_master_real_grid.csv",
        rw_dir / "feasibility" / "candidate_feasibility_assessment.csv",
    ]
    if run_dir is not None:
        paths += [run_dir / "exports" / n for n in REQUIRED_RUN_FILES]
    sig = [str(run_dir)]
    for p in paths:
        sig.append((str(p), p.stat().st_mtime_ns if p.exists() else None))
    return tuple(sig)


def _geom_to_geojson(geom: Any, ndigits: int = 6) -> dict[str, Any]:
    mapping = json.loads(gpd.GeoSeries([geom], crs=CRS_GEOGRAPHIC).to_json())["features"][0]["geometry"]

    def _round(obj: Any) -> Any:
        if isinstance(obj, (list, tuple)):
            if obj and isinstance(obj[0], (int, float)):
                return [round(float(v), ndigits) for v in obj]
            return [_round(o) for o in obj]
        return obj

    mapping["coordinates"] = _round(mapping["coordinates"])
    return mapping


# --------------------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------------------
def _load_inputs() -> dict[str, Any]:
    meta_path = SYNTHETIC_DATA_DIR / "scenario_metadata.json"
    scenario_meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    grid_size = int(scenario_meta.get("grid_size_m", 500))
    grid_path = PROCESSED_DATA_DIR / f"grid_cells_{grid_size}m.geojson"
    run_dir = find_latest_run()

    stations = pd.read_csv(SYNTHETIC_DATA_DIR / "charging_stations.csv")
    candidates = pd.read_csv(SYNTHETIC_DATA_DIR / "candidate_sites.csv")
    demand = pd.read_csv(SYNTHETIC_DATA_DIR / "ev_demand.csv")
    grid = gpd.read_file(grid_path)
    if grid.crs is None or grid.crs.to_string() != CRS_GEOGRAPHIC:
        grid = grid.to_crs(CRS_GEOGRAPHIC)
    boundary = gpd.read_file(PROCESSED_DATA_DIR / "boundaries" / "study_area.geojson")
    if boundary.crs is None or boundary.crs.to_string() != CRS_GEOGRAPHIC:
        boundary = boundary.to_crs(CRS_GEOGRAPHIC)
    boundary_meta_path = PROCESSED_DATA_DIR / "boundaries" / "study_area_metadata.json"
    boundary_meta = json.loads(boundary_meta_path.read_text(encoding="utf-8")) if boundary_meta_path.exists() else {}

    run: dict[str, Any] = {}
    if run_dir is not None:
        ex = run_dir / "exports"
        run = {
            "dir": run_dir,
            "id": run_dir.name,
            "master": pd.read_csv(ex / "01_master_analytical_dataset.csv"),
            "clusters": pd.read_csv(ex / "04_clustering_assignments.csv"),
            "cluster_summaries": pd.read_csv(ex / "05_cluster_summaries.csv"),
            "coverage": pd.read_csv(ex / "06_coverage_results.csv"),
            "underserved": pd.read_csv(ex / "07_underserved_areas.csv"),
            "opt_selected": pd.read_csv(ex / "08_optimization_selected_locations.csv"),
            "opt_improvement": pd.read_csv(ex / "09_optimization_coverage_improvement.csv"),
            "config": json.loads((ex / "12_workflow_configuration.json").read_text(encoding="utf-8")),
            "traceability": pd.read_csv(ex / "17_candidate_cell_traceability.csv"),
            "manifest": json.loads((run_dir / "logs" / "workflow_manifest.json").read_text(encoding="utf-8")),
        }
    return {
        "scenario_meta": scenario_meta,
        "grid_size": grid_size,
        "grid_path": grid_path,
        "run_dir": run_dir,
        "stations": stations,
        "candidates": candidates,
        "demand": demand,
        "grid": grid,
        "boundary": boundary,
        "boundary_meta": boundary_meta,
        "run": run,
    }


def _load_roads_gdf() -> gpd.GeoDataFrame | None:
    path = PROCESSED_ROADS_DIR / "tumakuru_roads.geojson"
    if not path.exists():
        return None
    gdf = gpd.read_file(path)
    if gdf.crs is None or gdf.crs.to_string() != CRS_GEOGRAPHIC:
        gdf = gdf.to_crs(CRS_GEOGRAPHIC)
    return gdf


# --------------------------------------------------------------------------------------
# Payload construction
# --------------------------------------------------------------------------------------
def build_map3d_payload(mode: str | None = None) -> dict[str, Any]:
    """Assemble the complete (cached) 3D-map payload, optionally returning a single isolated mode."""
    meta_path = SYNTHETIC_DATA_DIR / "scenario_metadata.json"
    grid_size = 500
    if meta_path.exists():
        try:
            grid_size = int(json.loads(meta_path.read_text(encoding="utf-8")).get("grid_size_m", 500))
        except (OSError, ValueError):
            pass
    signature = _source_signature(find_latest_run(), PROCESSED_DATA_DIR / f"grid_cells_{grid_size}m.geojson")
    with _CACHE_LOCK:
        if _CACHE.get("signature") == signature and "payload" in _CACHE:
            payload = _CACHE["payload"]
        else:
            payload = None
    if payload is None:
        payload = _jsonable(_build_payload_uncached())
        with _CACHE_LOCK:
            _CACHE["signature"] = signature
            _CACHE["payload"] = payload
    if mode in {"real_locations", "real_modelled"}:
        return payload["modes"][mode]
    return payload


def _build_payload_uncached() -> dict[str, Any]:
    inp = _load_inputs()
    stations: pd.DataFrame = inp["stations"].copy()
    candidates: pd.DataFrame = inp["candidates"].copy()
    demand: pd.DataFrame = inp["demand"].copy()
    grid: gpd.GeoDataFrame = inp["grid"].copy()
    boundary: gpd.GeoDataFrame = inp["boundary"]
    run = inp["run"]
    warnings: list[str] = []

    config = run.get("config", {}) if run else {}
    threshold_km = float(config.get("coverage_threshold_km", 2.0)) if run else None
    weight_field = str(config.get("weight_field", "demand_score")) if run else "demand_score"
    local_area_km = threshold_km * 2.0 if threshold_km else 4.0

    # ---------------- Cell table (representative points from run master dataset) ----------
    if run:
        master = run["master"]
        cells = master[["cell_id", "row_index", "column_index", "latitude", "longitude", "zone_type",
                        "demand_score", "demand_category", "demand_weight", "area_sqkm",
                        "rep_point_method"]].copy()
    else:
        cells = grid[["cell_id", "row_index", "column_index", "centroid_latitude", "centroid_longitude",
                      "area_sqkm"]].rename(columns={"centroid_latitude": "latitude", "centroid_longitude": "longitude"})
        cells = cells.merge(demand[["cell_id", "zone_type", "demand_score", "demand_category"]], on="cell_id", how="left")
        cells["demand_weight"] = cells["demand_score"]
        cells["rep_point_method"] = "centroid"
    cells = cells.set_index("cell_id", drop=False)

    if run:
        cov = run["coverage"].set_index("cell_id")
        clu = run["clusters"].set_index("cell_id")
        und = run["underserved"].set_index("cell_id")
        trace = run["traceability"]
        cells["is_covered"] = cov["is_covered"].reindex(cells.index).astype(bool)
        cells["nearest_station_id"] = cov["nearest_station_id"].reindex(cells.index)
        cells["nearest_distance_km"] = cov["nearest_distance_km"].reindex(cells.index)
        cells["covering_station_count"] = cov["covering_station_count"].reindex(cells.index)
        cells["cluster_id"] = clu["cluster_id"].reindex(cells.index)
        cells["cluster_label"] = clu["cluster_label"].reindex(cells.index)
        cells["is_underserved"] = cells.index.isin(und.index)
        cells["gap_classification"] = und["gap_classification"].reindex(cells.index)
        cells["gap_rank"] = und["gap_rank"].reindex(cells.index)
        newly = trace.drop_duplicates("newly_covered_cell_id").set_index("newly_covered_cell_id")["selected_candidate_id"]
        cells["newly_covered_by"] = newly.reindex(cells.index)
    else:
        for col in ("is_covered", "nearest_station_id", "nearest_distance_km", "covering_station_count",
                    "cluster_id", "cluster_label", "is_underserved", "gap_classification", "gap_rank",
                    "newly_covered_by"):
            cells[col] = np.nan

    cell_ids = cells.index.to_numpy()
    cell_lat = cells["latitude"].to_numpy(dtype=float)
    cell_lon = cells["longitude"].to_numpy(dtype=float)
    cell_w = cells["demand_weight"].to_numpy(dtype=float)
    cell_cat = cells["demand_category"].astype(str).to_numpy()
    cell_cov = cells["is_covered"].fillna(False).to_numpy(dtype=bool)
    total_weight = float(np.nansum(cell_w))
    total_covered_weight = float(np.nansum(cell_w[cell_cov]))

    # ---------------- Distances ----------------
    st_lat = stations["latitude"].to_numpy(dtype=float)
    st_lon = stations["longitude"].to_numpy(dtype=float)
    ca_lat = candidates["latitude"].to_numpy(dtype=float)
    ca_lon = candidates["longitude"].to_numpy(dtype=float)
    d_sc = haversine_matrix_km(st_lat, st_lon, cell_lat, cell_lon)  # stations x cells
    d_ss = haversine_matrix_km(st_lat, st_lon, st_lat, st_lon)
    d_sk = haversine_matrix_km(st_lat, st_lon, ca_lat, ca_lon)      # stations x candidates
    d_kc = haversine_matrix_km(ca_lat, ca_lon, cell_lat, cell_lon)  # candidates x cells

    thr = threshold_km if threshold_km else 2.0
    within_sc = d_sc <= thr
    recomputed_counts = within_sc.sum(axis=0)

    consistency: dict[str, Any] = {}
    if run:
        run_counts = cells["covering_station_count"].to_numpy(dtype=float)
        mismatches = int(np.sum(recomputed_counts != run_counts))
        run_nearest = cells["nearest_station_id"].astype(str).to_numpy()
        recomputed_nearest = stations["station_id"].to_numpy()[np.argmin(d_sc, axis=0)]
        nearest_mismatch = int(np.sum(run_nearest != recomputed_nearest))
        consistency = {
            "covering_count_mismatches": mismatches,
            "nearest_station_mismatches": nearest_mismatch,
            "covered_cells_run": int(cell_cov.sum()),
            "covered_cells_recomputed": int(np.sum(recomputed_counts > 0)),
            "station_ids_match_run": bool(set(run_nearest) <= set(stations["station_id"])),
        }
        if mismatches or nearest_mismatch:
            warnings.append(
                f"Recomputed coverage differs from run {run['id']} for {mismatches} cell(s) "
                f"(covering count) / {nearest_mismatch} cell(s) (nearest station). Displayed per-station metrics "
                "use the recomputation; network totals use the stored run."
            )

    # ---------------- Point-in-polygon cell membership ----------------
    grid_idx = grid.set_index("cell_id")
    st_pts = gpd.GeoDataFrame(stations[["station_id"]], geometry=[Point(xy) for xy in zip(st_lon, st_lat)], crs=CRS_GEOGRAPHIC)
    ca_pts = gpd.GeoDataFrame(candidates[["candidate_id"]], geometry=[Point(xy) for xy in zip(ca_lon, ca_lat)], crs=CRS_GEOGRAPHIC)
    st_join = gpd.sjoin(st_pts, grid[["cell_id", "geometry"]], how="left", predicate="within")
    ca_join = gpd.sjoin(ca_pts, grid[["cell_id", "geometry"]], how="left", predicate="within")
    st_cell = st_join.groupby("station_id")["cell_id"].first().to_dict()
    ca_cell = ca_join.groupby("candidate_id")["cell_id"].first().to_dict()
    boundary_geom = boundary.geometry.union_all() if hasattr(boundary.geometry, "union_all") else boundary.geometry.unary_union

    # ---------------- Nearest roads (EPSG:32643 metric) ----------------
    roads = _load_roads_gdf()
    st_road: dict[str, dict[str, Any]] = {}
    ca_road: dict[str, dict[str, Any]] = {}
    if roads is not None and len(roads):
        roads_p = roads.to_crs(CRS_PROJECTED)
        sindex = roads_p.sindex

        def _road_ctx(pt_wgs: Point) -> dict[str, Any]:
            pt = gpd.GeoSeries([pt_wgs], crs=CRS_GEOGRAPHIC).to_crs(CRS_PROJECTED).iloc[0]
            idx = sindex.nearest(pt, return_all=False)[1][0]
            nearest = roads_p.iloc[int(idx)]
            near_buf = pt.buffer(500.0)
            cand_idx = list(sindex.query(near_buf, predicate="intersects"))
            nearby = roads_p.iloc[cand_idx]
            major_near = nearby[nearby["highway_type"].isin(MAJOR_ROAD_TYPES)]
            major_names = sorted({str(n) for n in major_near["road_name"] if _s(n) and not str(n).lower().startswith("unnamed")})
            length_km = float(nearby.geometry.intersection(near_buf).length.sum()) / 1000.0
            return {
                "nearest_road_name": _s(nearest["road_name"]),
                "nearest_road_class": _s(nearest["highway_type"]),
                "nearest_road_distance_m": _f(nearest.geometry.distance(pt), 1),
                "road_length_within_500m_km": _f(length_km, 2),
                "major_roads_within_500m": major_names[:6],
                "major_road_segments_within_500m": int(len(major_near)),
                "source": "OpenStreetMap (ODbL) cached road reference; distances in EPSG:32643",
            }

        for sid, la, lo in zip(stations["station_id"], st_lat, st_lon):
            st_road[str(sid)] = _road_ctx(Point(lo, la))
        for cid, la, lo in zip(candidates["candidate_id"], ca_lat, ca_lon):
            ca_road[str(cid)] = _road_ctx(Point(lo, la))

    # ---------------- Lookups ----------------
    rc_lookup = {(int(r), int(c)): cid for cid, r, c in zip(cells["cell_id"], cells["row_index"], cells["column_index"])}
    opt_sel = run["opt_selected"].set_index("candidate_id") if run else pd.DataFrame()
    selected_ids = set(opt_sel.index.astype(str)) if run else set()
    und_df = run["underserved"] if run else pd.DataFrame()

    def _neighbour_cells(cid: str | None) -> list[dict[str, Any]]:
        if not cid or cid not in cells.index:
            return []
        r0, c0 = int(cells.at[cid, "row_index"]), int(cells.at[cid, "column_index"])
        out = []
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if dr == 0 and dc == 0:
                    continue
                nid = rc_lookup.get((r0 + dr, c0 + dc))
                if nid:
                    out.append({
                        "cell_id": nid,
                        "demand_score": _f(cells.at[nid, "demand_score"], 2),
                        "demand_category": _s(cells.at[nid, "demand_category"]),
                        "is_covered": bool(cells.at[nid, "is_covered"]) if run else None,
                    })
        return out

    def _cell_summary(cid: str | None) -> dict[str, Any] | None:
        if not cid or cid not in cells.index:
            return None
        row = cells.loc[cid]
        return {
            "cell_id": cid,
            "zone_type": _s(row["zone_type"]),
            "demand_score": _f(row["demand_score"], 2),
            "demand_category": _s(row["demand_category"]),
            "cluster_label": _s(row["cluster_label"]),
            "is_covered": bool(row["is_covered"]) if run else None,
            "area_sqkm": _f(row["area_sqkm"], 4),
        }

    def _bands(dist_row: np.ndarray) -> list[dict[str, Any]]:
        out = []
        for lo_b, hi_b in zip(DISTANCE_BANDS_KM[:-1], DISTANCE_BANDS_KM[1:]):
            m = (dist_row > lo_b) & (dist_row <= hi_b) if lo_b > 0 else (dist_row <= hi_b)
            out.append({
                "band": f"{lo_b:g}–{hi_b:g} km",
                "cells": int(m.sum()),
                "weight": _f(np.nansum(cell_w[m]), 2),
                "covered_weight": _f(np.nansum(cell_w[m & cell_cov]), 2),
                "uncovered_weight": _f(np.nansum(cell_w[m & ~cell_cov]), 2),
                "high_cells": int(np.sum(m & (cell_cat == "High"))),
            })
        return out

    cluster_tiers: dict[str, str] = {}
    if run:
        for _, r in run["cluster_summaries"].iterrows():
            cluster_tiers[str(r["cluster_label"])] = str(r.get("relative_demand_tier", ""))

    # ---------------- Station records ----------------
    station_records: list[dict[str, Any]] = []
    st_ids = stations["station_id"].astype(str).to_numpy()
    covered_weight_within = np.array([np.nansum(cell_w[within_sc[i]]) for i in range(len(stations))])
    order_rank = (-covered_weight_within).argsort(kind="mergesort")
    rank_of = {int(i): pos + 1 for pos, i in enumerate(order_rank)}
    mean_station_weight = float(np.mean(covered_weight_within)) if len(stations) else None

    for i, row in stations.reset_index(drop=True).iterrows():
        sid = str(row["station_id"])
        dist_row = d_sc[i]
        within = within_sc[i]
        unique = within & (recomputed_counts == 1)
        catchment = cells["nearest_station_id"].astype(str).to_numpy() == sid if run else (np.argmin(d_sc, axis=0) == i)
        local = dist_row <= local_area_km
        local_uncov = local & ~cell_cov
        ss = d_ss[i].copy()
        ss[i] = np.inf
        nn_order = np.argsort(ss, kind="mergesort")
        nearest_j = int(nn_order[0]) if len(stations) > 1 else None
        nearby_stations = []
        for j in nn_order[: min(6, len(stations) - 1)]:
            srow = stations.iloc[int(j)]
            nearby_stations.append({
                "station_id": str(srow["station_id"]),
                "station_name": _s(srow["station_name"]),
                "distance_km": _f(ss[j], 3),
                "charger_type": _s(srow["charger_type"]),
                "power_kw": _f(srow["power_kw"], 1),
                "within_radius": bool(ss[j] <= thr),
                "overlapping_cells": int(np.sum(within & within_sc[int(j)])),
            })
        cand_order = np.argsort(d_sk[i], kind="mergesort")
        nearby_candidates = []
        for k in cand_order[:6]:
            crow = candidates.iloc[int(k)]
            nearby_candidates.append({
                "candidate_id": str(crow["candidate_id"]),
                "site_type": _s(crow["site_type"]),
                "distance_km": _f(d_sk[i, k], 3),
                "optimizer_selected": str(crow["candidate_id"]) in selected_ids,
            })
        local_gaps = []
        if run and len(und_df):
            und_ids = set(und_df["cell_id"].astype(str))
            gap_mask = local & np.isin(cell_ids, list(und_ids))
            gap_cells = und_df[und_df["cell_id"].isin(cell_ids[gap_mask])].sort_values("gap_rank").head(5)
            for _, g in gap_cells.iterrows():
                gi = int(np.where(cell_ids == g["cell_id"])[0][0])
                local_gaps.append({
                    "cell_id": str(g["cell_id"]),
                    "gap_rank": int(g["gap_rank"]),
                    "gap_classification": _s(g["gap_classification"]),
                    "demand_score": _f(g["demand_score"], 2),
                    "distance_km": _f(dist_row[gi], 3),
                })
            underserved_local = int(gap_mask.sum())
        else:
            underserved_local = None

        sel_cands_local = [c["candidate_id"] for c in nearby_candidates if c["optimizer_selected"] and (c["distance_km"] or 99) <= local_area_km]
        for k in range(len(candidates)):
            cid_k = str(candidates.iloc[k]["candidate_id"])
            if cid_k in selected_ids and d_sk[i, k] <= local_area_km and cid_k not in sel_cands_local:
                sel_cands_local.append(cid_k)

        pin_cell = st_cell.get(sid)
        assoc = _s(row.get("associated_cell_id"))
        cluster_mix: dict[str, int] = {}
        if run:
            for lbl in cells["cluster_label"].to_numpy()[within]:
                cluster_mix[str(lbl)] = cluster_mix.get(str(lbl), 0) + 1
        power = _f(row.get("power_kw"), 1)
        ctype = _s(row.get("charger_type"))
        status_raw = _s(row.get("operational_status"))
        station_records.append({
            "id": sid,
            "kind": "existing",
            "name": _s(row.get("station_name")),
            "latitude": _f(row["latitude"], 6),
            "longitude": _f(row["longitude"], 6),
            "data_origin": _s(row.get("data_origin")) or "UNKNOWN",
            "record_type": _s(row.get("record_type")),
            "basic": {
                "address": None,
                "operator": _s(row.get("operator")),
                "operational_status_raw": status_raw,
                "operational_status_verified": False,
                "public_private": None,
                "existing_or_proposed": "Existing (SYNTHETIC demonstration station)",
            },
            "infrastructure": {
                "charger_current_type": ctype,
                "power_kw": power,
                "speed_class": speed_classification(power, ctype),
                "charging_units": None,
                "connector_types": None,
                "availability": None,
            },
            "geo": {
                "cell_id_point_in_polygon": pin_cell,
                "associated_cell_id_dataset": assoc,
                "cell_match": bool(pin_cell == assoc) if pin_cell and assoc else None,
                "inside_study_boundary": bool(boundary_geom.contains(Point(float(row["longitude"]), float(row["latitude"])))),
                "cell": _cell_summary(pin_cell or assoc),
                "neighbour_cells": _neighbour_cells(pin_cell or assoc),
                "nearest_station_id": str(stations.iloc[nearest_j]["station_id"]) if nearest_j is not None else None,
                "nearest_station_name": _s(stations.iloc[nearest_j]["station_name"]) if nearest_j is not None else None,
                "nearest_station_distance_km": _f(ss[nearest_j], 3) if nearest_j is not None else None,
                "stations_within_radius": int(np.sum(ss <= thr)),
                "candidates_within_radius": int(np.sum(d_sk[i] <= thr)),
                "coverage_radius_km": threshold_km,
                "road": st_road.get(sid),
            },
            "bi": {
                "cells_within_radius": int(within.sum()),
                "demand_weight_within_radius": _f(np.nansum(cell_w[within]), 2),
                "mean_demand_within_radius": _f(np.nanmean(cell_w[within]) if within.any() else None, 2),
                "high_demand_cells_within_radius": int(np.sum(within & (cell_cat == "High"))),
                "unique_cells": int(unique.sum()),
                "unique_weight": _f(np.nansum(cell_w[unique]), 2),
                "shared_cells": int(np.sum(within & ~unique)),
                "shared_weight": _f(np.nansum(cell_w[within & ~unique]), 2),
                "unique_share_of_network_covered_pct": _f(100.0 * np.nansum(cell_w[unique]) / total_covered_weight if total_covered_weight else None, 2),
                "catchment_cells": int(catchment.sum()),
                "catchment_weight": _f(np.nansum(cell_w[catchment]), 2),
                "catchment_uncovered_cells": int(np.sum(catchment & ~cell_cov)),
                "catchment_uncovered_weight": _f(np.nansum(cell_w[catchment & ~cell_cov]), 2),
                "catchment_mean_distance_km": _f(np.mean(dist_row[catchment]) if catchment.any() else None, 3),
                "local_area_km": local_area_km,
                "local_cells": int(local.sum()),
                "local_weight": _f(np.nansum(cell_w[local]), 2),
                "local_uncovered_cells": int(local_uncov.sum()),
                "local_uncovered_weight": _f(np.nansum(cell_w[local_uncov]), 2),
                "local_underserved_cells": underserved_local,
                "local_gap_cells": local_gaps,
                "optimizer_selected_candidates_in_local_area": sel_cands_local,
                "rank_by_demand_within_radius": rank_of[int(i)],
                "station_count": int(len(stations)),
                "network_mean_demand_within_radius": _f(mean_station_weight, 2),
                "distance_bands": _bands(dist_row),
                "cluster_mix_within_radius": cluster_mix,
                "cells_within_radius_ids": [str(c) for c in cell_ids[within]],
                "unique_cell_ids": [str(c) for c in cell_ids[unique]],
                "catchment_cell_ids": [str(c) for c in cell_ids[catchment]],
            },
            "nearby_stations": nearby_stations,
            "nearby_candidates": nearby_candidates,
        })

    # ---------------- Candidate records ----------------
    candidate_records: list[dict[str, Any]] = []
    for k, row in candidates.reset_index(drop=True).iterrows():
        cid = str(row["candidate_id"])
        dist_row = d_kc[k]
        within = dist_row <= thr
        newly = within & ~cell_cov
        nearest_i = int(np.argmin(d_sk[:, k])) if len(stations) else None
        sel = cid in selected_ids
        sel_row = opt_sel.loc[cid] if sel else None
        traced = []
        if sel and run:
            traced = run["traceability"].loc[run["traceability"]["selected_candidate_id"] == cid, "newly_covered_cell_id"].astype(str).tolist()
        pin_cell = ca_cell.get(cid)
        assoc = _s(row.get("associated_cell_id"))
        candidate_records.append({
            "id": cid,
            "kind": "candidate",
            "name": _s(row.get("site_type")),
            "latitude": _f(row["latitude"], 6),
            "longitude": _f(row["longitude"], 6),
            "data_origin": _s(row.get("data_origin")) or "UNKNOWN",
            "site_type": _s(row.get("site_type")),
            "generation_method": _s(row.get("candidate_generation_method")),
            "land_feasibility": _s(row.get("land_feasibility")),
            "grid_feasibility": _s(row.get("grid_feasibility")),
            "nearby_demand_score_dataset": _f(row.get("nearby_demand_score"), 2),
            "nearest_station_distance_m_dataset": _f(row.get("nearest_station_distance"), 1),
            "nearest_road_distance_m_dataset": _f(row.get("nearest_road_distance_m"), 1),
            "optimizer_selected": sel,
            "geo": {
                "cell_id_point_in_polygon": pin_cell,
                "associated_cell_id_dataset": assoc,
                "cell_match": bool(pin_cell == assoc) if pin_cell and assoc else None,
                "inside_study_boundary": bool(boundary_geom.contains(Point(float(row["longitude"]), float(row["latitude"])))),
                "cell": _cell_summary(pin_cell or assoc),
                "neighbour_cells": _neighbour_cells(pin_cell or assoc),
                "nearest_station_id": str(stations.iloc[nearest_i]["station_id"]) if nearest_i is not None else None,
                "nearest_station_distance_km": _f(d_sk[nearest_i, k], 3) if nearest_i is not None else None,
                "stations_within_radius": int(np.sum(d_sk[:, k] <= thr)),
                "coverage_radius_km": threshold_km,
                "road": ca_road.get(cid),
            },
            "bi": {
                "cells_within_radius": int(within.sum()),
                "demand_weight_within_radius": _f(np.nansum(cell_w[within]), 2),
                "baseline_uncovered_cells_within_radius": int(newly.sum()),
                "baseline_uncovered_weight_within_radius": _f(np.nansum(cell_w[newly]), 2),
                "distance_bands": _bands(dist_row),
                "cells_within_radius_ids": [str(c) for c in cell_ids[within]],
                "newly_coverable_cell_ids": [str(c) for c in cell_ids[newly]],
            },
            "optimization": {
                "selected": sel,
                "marginal_removal_loss_cells": int(sel_row["marginal_removal_loss_cells"]) if sel else None,
                "marginal_removal_loss_weight": _f(sel_row["marginal_removal_loss_weight"], 2) if sel else None,
                "standalone_newly_coverable_cells_run": int(sel_row["standalone_newly_coverable_cells"]) if sel else None,
                "standalone_newly_coverable_weight_run": _f(sel_row["standalone_newly_coverable_weight"], 2) if sel else None,
                "overlap_with_co_selected_cells": int(sel_row["overlap_with_co_selected_cells"]) if sel else None,
                "run_explanation": _s(sel_row["explanation"]) if sel else None,
                "traced_newly_covered_cell_ids": traced,
            },
        })

    # ---------------- Grid features ----------------
    grid_features = []
    for _, g in grid.iterrows():
        cid = str(g["cell_id"])
        c = cells.loc[cid] if cid in cells.index else None
        props: dict[str, Any] = {"cell_id": cid, "area_sqkm": _f(g["area_sqkm"], 4)}
        if c is not None:
            props.update({
                "row": int(c["row_index"]),
                "col": int(c["column_index"]),
                "zone_type": _s(c["zone_type"]),
                "demand_score": _f(c["demand_score"], 2),
                "demand_category": _s(c["demand_category"]),
                "is_covered": bool(c["is_covered"]) if run else None,
                "nearest_station_id": _s(c["nearest_station_id"]),
                "nearest_distance_km": _f(c["nearest_distance_km"], 3),
                "covering_station_count": int(c["covering_station_count"]) if run and pd.notna(c["covering_station_count"]) else None,
                "cluster_id": int(c["cluster_id"]) if run and pd.notna(c["cluster_id"]) else None,
                "cluster_label": _s(c["cluster_label"]),
                "is_underserved": bool(c["is_underserved"]) if run else None,
                "gap_classification": _s(c["gap_classification"]),
                "gap_rank": int(c["gap_rank"]) if run and pd.notna(c["gap_rank"]) else None,
                "newly_covered_by": _s(c["newly_covered_by"]),
                "rep_lat": _f(c["latitude"], 6),
                "rep_lon": _f(c["longitude"], 6),
            })
        grid_features.append({"type": "Feature", "id": cid, "properties": props, "geometry": _geom_to_geojson(g.geometry)})

    # ---------------- Coverage radius polygons (EPSG:32643 buffer) ----------------
    def _circles(df: pd.DataFrame, id_col: str, kind: str) -> list[dict[str, Any]]:
        if not threshold_km or not len(df):
            return []
        pts = gpd.GeoSeries([Point(xy) for xy in zip(df["longitude"], df["latitude"])], crs=CRS_GEOGRAPHIC).to_crs(CRS_PROJECTED)
        buf = pts.buffer(threshold_km * 1000.0, quad_segs=32).to_crs(CRS_GEOGRAPHIC)
        return [
            {"type": "Feature", "properties": {"id": str(i_), "kind": kind}, "geometry": _geom_to_geojson(geom, 6)}
            for i_, geom in zip(df[id_col], buf)
        ]

    station_circles = _circles(stations, "station_id", "existing")
    sel_df = candidates[candidates["candidate_id"].astype(str).isin(selected_ids)]
    candidate_circles = _circles(sel_df, "candidate_id", "optimized")

    # ---------------- Summaries ----------------
    run_summary: dict[str, Any] | None = None
    if run:
        improvement = []
        for _, r in run["opt_improvement"].iterrows():
            improvement.append({
                "metric": _s(r["metric"]),
                "existing": _f(r["existing"], 2),
                "proposed": _f(r["proposed"], 2),
                "change": _f(r["change"], 2),
                "relative_change_pct": _f(r["relative_change_pct"], 2),
            })
        clusters_out = []
        for _, r in run["cluster_summaries"].iterrows():
            clusters_out.append({
                "cluster_id": int(r["cluster_id"]),
                "cluster_label": _s(r["cluster_label"]),
                "cell_count": int(r["cell_count"]),
                "pct_of_cells": _f(r["pct_of_cells"], 2),
                "dominant_zone_type": _s(r["dominant_zone_type"]),
                "relative_demand_tier": _s(r["relative_demand_tier"]),
                "mean_ev_demand_proxy": _f(r.get("mean_ev_demand_proxy"), 2),
            })
        manifest = run["manifest"]
        run_summary = {
            "run_id": run["id"],
            "timestamp_utc": manifest.get("timestamp_utc"),
            "overall_status": manifest.get("overall_status"),
            "dataset_fingerprint": manifest.get("dataset_fingerprint"),
            "coverage_threshold_km": threshold_km,
            "distance_method": config.get("distance_method"),
            "weight_field": weight_field,
            "weight_definition": manifest.get("demand_weight_definition", {}),
            "clustering_algorithm": config.get("clustering_algorithm"),
            "clustering_mode": config.get("clustering_mode"),
            "clustering_k": config.get("clustering_k"),
            "station_budget_p": config.get("station_budget_p"),
            "covered_cells": int(cell_cov.sum()),
            "total_cells": int(len(cells)),
            "covered_weight": _f(total_covered_weight, 2),
            "total_weight": _f(total_weight, 2),
            "demand_weighted_coverage_pct": _f(100.0 * total_covered_weight / total_weight if total_weight else None, 2),
            "underserved_cells": int(len(run["underserved"])),
            "optimizer_selected_ids": sorted(selected_ids),
            "newly_covered_cells": int(run["traceability"]["newly_covered_cell_id"].nunique()),
            "improvement": improvement,
            "clusters": clusters_out,
            "consistency": consistency,
            "stage_warnings": {k: v.get("warnings", []) for k, v in manifest.get("stage_statuses", {}).items()},
        }

    scenario_meta = inp["scenario_meta"]
    boundary_meta = inp["boundary_meta"]
    minx, miny, maxx, maxy = boundary.total_bounds
    centroid = boundary_geom.representative_point() if boundary_geom is not None else None
    center = boundary_geom.centroid if boundary_geom is not None else centroid

    availability = {
        "stations": len(station_records) > 0,
        "candidates": len(candidate_records) > 0,
        "boundary": len(boundary) > 0,
        "grid": len(grid_features) > 0,
        "demand": bool(cells["demand_score"].notna().any()),
        "roads": (PROCESSED_ROADS_DIR / "tumakuru_roads.geojson").exists(),
        "coverage": bool(run),
        "underserved": bool(run) and len(run["underserved"]) > 0,
        "clusters": bool(run) and cells["cluster_id"].notna().any(),
        "optimization": bool(run) and len(selected_ids) > 0,
        "buildings_project_data": False,
    }

    real_modes = build_real_world_modes(
        grid=grid,
        boundary=boundary,
        boundary_geom=boundary_geom,
        boundary_meta=boundary_meta,
        roads=roads,
        data_dir=DATA_DIR,
    )

    return {
        "schema_version": "1.0",
        "data_mode": "synthetic",
        "data_mode_label": "Mode C — SYNTHETIC DEMONSTRATION",
        "provenance_banner": f"SYNTHETIC DEMONSTRATION DATA · {len(station_records)} Synthetic Stations · {len(candidate_records)} Candidates · MCLP Demo",
        "demand_disclaimer": "SYNTHETIC DEMONSTRATION DATA — Demand scores, stations, and candidates are deterministic planning prototypes, not observed charging sessions.",
        "study_area": {
            "name": boundary_meta.get("boundary_name") or scenario_meta.get("geographical_area"),
            "verification_status": boundary_meta.get("verification_status"),
            "source": boundary_meta.get("source_organization"),
            "license": boundary_meta.get("license"),
            "collection_date": boundary_meta.get("collection_date"),
            "bounds": [_f(minx, 6), _f(miny, 6), _f(maxx, 6), _f(maxy, 6)],
            "center": [_f(center.x, 6), _f(center.y, 6)] if center is not None else None,
            "crs_storage": CRS_GEOGRAPHIC,
            "crs_metric": CRS_PROJECTED,
        },
        "scenario": {
            "scenario_id": scenario_meta.get("scenario_id"),
            "data_origin": scenario_meta.get("data_origin"),
            "grid_size_m": inp["grid_size"],
            "random_seed": scenario_meta.get("random_seed"),
            "station_distribution_scenario": scenario_meta.get("station_distribution_scenario"),
            "limitations": scenario_meta.get("limitations", []),
            "demand_category_thresholds": scenario_meta.get("demand_category_thresholds", {}),
        },
        "run": run_summary,
        "availability": availability,
        "not_available_label": NOT_AVAILABLE,
        "stations": station_records,
        "candidates": candidate_records,
        "boundary_geojson": {
            "type": "FeatureCollection",
            "features": [{"type": "Feature", "properties": {"name": boundary_meta.get("boundary_name")},
                          "geometry": _geom_to_geojson(boundary_geom)}],
        },
        "grid_geojson": {"type": "FeatureCollection", "features": grid_features},
        "coverage_circles_geojson": {"type": "FeatureCollection", "features": station_circles + candidate_circles},
        "provenance": [
            {"layer": "Study boundary", "source": boundary_meta.get("source_organization"), "license": boundary_meta.get("license"), "status": "REAL / VERIFIED"},
            {"layer": f"Analytical grid ({inp['grid_size']} m)", "source": "Derived from KGIS boundary in EPSG:32643", "license": "Derived", "status": "REAL GEOMETRY"},
            {"layer": "Road network", "source": "OpenStreetMap contributors (cached Overpass extract)", "license": "ODbL 1.0", "status": "REAL"},
            {"layer": "EV demand score", "source": "ChargeMap synthetic generator", "license": "Project", "status": "SYNTHETIC"},
            {"layer": "Existing charging stations", "source": "ChargeMap synthetic generator", "license": "Project", "status": "SYNTHETIC"},
            {"layer": "Candidate locations", "source": "ChargeMap synthetic generator (OSM road-aligned)", "license": "Project", "status": "SYNTHETIC"},
            {"layer": "Coverage / clusters / optimisation", "source": f"Integrated workflow run {run['id']}" if run else "Not available", "license": "Project", "status": "CALCULATED"},
            {"layer": "Basemap & 3D buildings", "source": "OpenFreeMap vector tiles (OpenMapTiles schema)", "license": "© OpenMapTiles, © OpenStreetMap contributors (ODbL)", "status": "REAL (coverage varies)"},
        ],
        "modes": {
            "real_locations": real_modes["real_locations"],
            "real_modelled": real_modes["real_modelled"],
        },
        "real_validation": real_modes["validation_summary"],
        "warnings": warnings,
    }


def build_roads_geojson(simplify_tolerance_deg: float = 0.00002) -> dict[str, Any] | None:
    """Return the cached OSM road reference as compact GeoJSON (lazy-loaded by the 3D map)."""
    with _CACHE_LOCK:
        if "roads" in _CACHE:
            return _CACHE["roads"]
    roads = _load_roads_gdf()
    if roads is None or not len(roads):
        return None
    sub = roads[["road_id", "road_name", "highway_type", "geometry"]].copy()
    sub["geometry"] = sub.geometry.simplify(simplify_tolerance_deg, preserve_topology=False)
    sub["major"] = sub["highway_type"].isin(MAJOR_ROAD_TYPES)
    gj = json.loads(sub.to_json(drop_id=True))
    for feat in gj["features"]:
        geom = feat["geometry"]
        if geom and geom.get("coordinates") is not None:
            def _r(obj: Any) -> Any:
                if obj and isinstance(obj[0], (int, float)):
                    return [round(obj[0], 5), round(obj[1], 5)]
                return [_r(o) for o in obj]
            geom["coordinates"] = _r(geom["coordinates"])
    with _CACHE_LOCK:
        _CACHE["roads"] = gj
    return gj
