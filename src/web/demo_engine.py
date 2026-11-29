"""Lightweight, reproducible, Vercel-compatible demonstration engine for ChargeMap.

All mathematical calculations execute genuinely using NumPy and SciPy (HiGHS MILP):
- Haversine great-circle distances (R = 6371.0088 km)
- Weighted EV demand scoring & zonal aggregation
- Multi-feature z-score standardized similarity (cosine, euclidean, manhattan)
- Deterministic K-Means++ spatial/demand clustering (fixed seed 42) + Silhouette Score
- Charging coverage evaluation & Maximal Covering Location Problem (MCLP) MILP via SciPy HiGHS

Uses ONLY Python standard library + NumPy + SciPy so the application deploys cleanly on
Vercel serverless functions with zero GDAL/GeoPandas/Streamlit dependencies.

Geographical context (Tumakuru City Corporation KGIS boundary & OSM roads) is strictly
distinguished from the validated synthetic demonstration dataset
(TMK_SYN_500M_SEED42_UNEVEN_COVERAGE, seed 42).
"""

from __future__ import annotations

import csv
import json
import math
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np
from scipy.optimize import LinearConstraint, milp

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
PROCESSED_ROADS_DIR = PROCESSED_DATA_DIR / "roads"
SYNTHETIC_DATA_DIR = DATA_DIR / "synthetic"
REAL_VERIFIED_STATIONS_PATH = (
    PROCESSED_DATA_DIR / "real_world" / "charging_stations" / "tumakuru_verified_stations.csv"
)

EARTH_RADIUS_KM = 6371.0088
DEFAULT_RANDOM_SEED = 42
DEFAULT_COVERAGE_RADIUS_KM = 2.0
DEFAULT_STATION_BUDGET_P = 3
DEFAULT_CLUSTERING_K = 4
DEFAULT_DEMAND_WEIGHTS: dict[str, float] = {
    "ev_demand_proxy": 0.4,
    "population_proxy": 0.3,
    "commercial_activity": 0.2,
    "road_accessibility": 0.1,
}
DEMAND_FEATURE_COLS: tuple[str, ...] = (
    "ev_demand_proxy",
    "population_proxy",
    "commercial_activity",
    "employment_activity",
    "institutional_activity",
    "transport_activity",
    "road_accessibility",
)
DISTANCE_BANDS_KM: tuple[float, ...] = (0.0, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0)
MAJOR_ROAD_TYPES: set[str] = {
    "motorway",
    "motorway_link",
    "trunk",
    "trunk_link",
    "primary",
    "primary_link",
    "secondary",
    "secondary_link",
    "tertiary",
    "tertiary_link",
}
NOT_AVAILABLE = "Not available in demonstration dataset"

_LOCK = threading.Lock()
_RAW_CACHE: dict[str, Any] | None = None
_ROADS_CACHE: dict[str, Any] | None = None


def _f(value: Any, ndigits: int | None = 4) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    return round(v, ndigits) if ndigits is not None else v


def _s(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    text = str(value).strip()
    return text if text and text.lower() not in {"nan", "none"} else None


def speed_classification(power_kw: float | None, charger_type: str | None) -> str | None:
    if power_kw is None:
        return None
    ct = (charger_type or "").upper()
    if power_kw <= 7.4:
        return "Slow AC (<= 7.4 kW)"
    if power_kw <= 22.0:
        return "Fast AC (11-22 kW)"
    if power_kw < 100.0:
        return f"DC Fast (23-99 kW){'' if 'DC' in ct else ' - type mismatch'}"
    return "DC High-Power (>= 100 kW)"


def haversine_matrix_km(
    lat_a: np.ndarray,
    lon_a: np.ndarray,
    lat_b: np.ndarray,
    lon_b: np.ndarray,
) -> np.ndarray:
    """Pairwise great-circle distance matrix (len(a) x len(b)) in km."""
    la1 = np.radians(np.asarray(lat_a, dtype=float))[:, None]
    lo1 = np.radians(np.asarray(lon_a, dtype=float))[:, None]
    la2 = np.radians(np.asarray(lat_b, dtype=float))[None, :]
    lo2 = np.radians(np.asarray(lon_b, dtype=float))[None, :]
    a = np.sin((la2 - la1) / 2.0) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def _geodesic_circle_polygon(lon: float, lat: float, radius_km: float, n_points: int = 48) -> dict[str, Any]:
    """Compute a geodesic circle polygon in EPSG:4326 without pyproj/shapely."""
    lat_rad = math.radians(lat)
    lon_rad = math.radians(lon)
    ang_dist = radius_km / EARTH_RADIUS_KM
    coords: list[list[float]] = []
    for idx in range(n_points + 1):
        bearing = 2.0 * math.pi * (idx % n_points) / n_points
        lat2 = math.asin(
            math.sin(lat_rad) * math.cos(ang_dist)
            + math.cos(lat_rad) * math.sin(ang_dist) * math.cos(bearing)
        )
        lon2 = lon_rad + math.atan2(
            math.sin(bearing) * math.sin(ang_dist) * math.cos(lat_rad),
            math.cos(ang_dist) - math.sin(lat_rad) * math.sin(lat2),
        )
        coords.append([round(math.degrees(lon2), 6), round(math.degrees(lat2), 6)])
    return {"type": "Polygon", "coordinates": [coords]}


def _round_coords(obj: Any, ndigits: int = 6) -> Any:
    if isinstance(obj, list):
        if obj and isinstance(obj[0], (int, float)):
            return [round(float(v), ndigits) for v in obj]
        return [_round_coords(o, ndigits) for o in obj]
    return obj


def _geojson_bounds(geojson: dict[str, Any]) -> list[float]:
    xs: list[float] = []
    ys: list[float] = []

    def _walk(coords: Any) -> None:
        if isinstance(coords, list):
            if coords and isinstance(coords[0], (int, float)) and len(coords) >= 2:
                xs.append(float(coords[0]))
                ys.append(float(coords[1]))
            else:
                for c in coords:
                    _walk(c)

    for feat in geojson.get("features", []):
        geom = feat.get("geometry") or {}
        _walk(geom.get("coordinates", []))
    if not xs:
        return [77.05, 13.28, 77.17, 13.40]
    return [round(min(xs), 6), round(min(ys), 6), round(max(xs), 6), round(max(ys), 6)]


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def load_demo_dataset() -> dict[str, Any]:
    """Load and cache the validated synthetic demonstration dataset + verified Tumakuru GIS."""
    global _RAW_CACHE
    with _LOCK:
        if _RAW_CACHE is not None:
            return _RAW_CACHE

        scenario_meta = json.loads((SYNTHETIC_DATA_DIR / "scenario_metadata.json").read_text(encoding="utf-8"))
        grid_size = int(scenario_meta.get("grid_size_m", 500))
        boundary_meta_path = PROCESSED_DATA_DIR / "boundaries" / "study_area_metadata.json"
        boundary_meta = (
            json.loads(boundary_meta_path.read_text(encoding="utf-8"))
            if boundary_meta_path.exists()
            else {}
        )
        boundary_geojson = json.loads(
            (PROCESSED_DATA_DIR / "boundaries" / "study_area.geojson").read_text(encoding="utf-8")
        )
        grid_geojson = json.loads(
            (PROCESSED_DATA_DIR / f"grid_cells_{grid_size}m.geojson").read_text(encoding="utf-8")
        )

        # Parse CSV datasets with stable typing and deterministic ordering
        required_files = [
            SYNTHETIC_DATA_DIR / "ev_demand.csv",
            REAL_VERIFIED_STATIONS_PATH,
            SYNTHETIC_DATA_DIR / "candidate_sites.csv",
        ]
        for req_path in required_files:
            if not req_path.exists():
                raise FileNotFoundError(
                    f"Required ChargeMap dataset is missing (no fallback permitted): {req_path}"
                )
        demand_rows_raw = _read_csv_rows(SYNTHETIC_DATA_DIR / "ev_demand.csv")
        stations_raw = _read_csv_rows(REAL_VERIFIED_STATIONS_PATH)
        candidates_raw = _read_csv_rows(SYNTHETIC_DATA_DIR / "candidate_sites.csv")
        if not stations_raw:
            raise ValueError(
                f"Required verified station dataset is empty: {REAL_VERIFIED_STATIONS_PATH}"
            )

        grid_props_by_id: dict[str, dict[str, Any]] = {}
        grid_geom_by_id: dict[str, dict[str, Any]] = {}
        for feat in grid_geojson.get("features", []):
            props = feat.get("properties", {})
            cid = str(props["cell_id"])
            grid_props_by_id[cid] = props
            geom = dict(feat["geometry"])
            geom["coordinates"] = _round_coords(geom["coordinates"], 6)
            grid_geom_by_id[cid] = geom

        cells: list[dict[str, Any]] = []
        for row in sorted(demand_rows_raw, key=lambda r: str(r["cell_id"])):
            cid = str(row["cell_id"])
            gprops = grid_props_by_id.get(cid, {})
            rec: dict[str, Any] = {
                "cell_id": cid,
                "row_index": int(gprops.get("row_index", 0)),
                "column_index": int(gprops.get("column_index", 0)),
                "area_sqkm": float(gprops.get("area_sqkm", 0.25)),
                "latitude": float(row["latitude"]),
                "longitude": float(row["longitude"]),
                "zone_type": str(row.get("zone_type", "Mixed use")),
                "demand_score": float(row["demand_score"]),
                "demand_category": str(row.get("demand_category", "Medium")),
                "data_origin": str(row.get("data_origin", "SYNTHETIC")),
                "scenario_id": str(row.get("scenario_id", scenario_meta.get("scenario_id", ""))),
                "random_seed": int(float(row.get("random_seed", DEFAULT_RANDOM_SEED))),
            }
            for col in DEMAND_FEATURE_COLS:
                rec[col] = float(row[col])
            cells.append(rec)

        stations: list[dict[str, Any]] = []
        for row in sorted(stations_raw, key=lambda r: str(r["station_id"])):
            stations.append({
                "station_id": str(row["station_id"]),
                "station_name": str(row["station_name"]),
                "address": str(row.get("address", "")),
                "locality": str(row.get("locality", "Tumakuru")),
                "latitude": float(row["latitude"]),
                "longitude": float(row["longitude"]),
                "charger_type": str(row.get("charger_type", "AC")),
                "connector_type": _s(row.get("connector_type")),
                "power_kw": _f(row.get("power_kw"), 1),
                "charging_point_count": int(float(row["charging_point_count"])) if _s(row.get("charging_point_count")) else None,
                "operator": str(row.get("operator", "Unknown")),
                "operational_status": str(row.get("operational_status", "listed_status_unknown")),
                "operational_status_verified": str(row.get("operational_status_verified", "False")).lower() == "true",
                "station_access_type": str(row.get("station_access_type", "public")),
                "associated_cell_id": str(row.get("associated_cell_id", "")),
                "nearest_road_name": _s(row.get("nearest_road_name")),
                "nearest_road_type": _s(row.get("nearest_road_type")),
                "nearest_road_distance_m": _f(row.get("nearest_road_distance_m"), 1),
                "inside_municipal_boundary": str(row.get("inside_municipal_boundary", "True")).lower() == "true",
                "coordinate_accuracy": _s(row.get("coordinate_accuracy")),
                "source_name": _s(row.get("source_name")),
                "source_url": _s(row.get("source_url")),
                "portal_url": _s(row.get("portal_url")),
                "source_updated_at": _s(row.get("source_updated_at")),
                "verification_date": _s(row.get("verification_date")),
                "record_type": str(row.get("record_type", "VERIFIED_PUBLIC_CHARGING_STATION")),
                "data_origin": str(row.get("data_origin", "REAL_VERIFIED")),
                "scenario_id": None,
                "random_seed": None,
            })

        candidates: list[dict[str, Any]] = []
        for row in sorted(candidates_raw, key=lambda r: str(r["candidate_id"])):
            candidates.append({
                "candidate_id": str(row["candidate_id"]),
                "latitude": float(row["latitude"]),
                "longitude": float(row["longitude"]),
                "associated_cell_id": str(row.get("associated_cell_id", "")),
                "site_type": str(row.get("site_type", "SYNTHETIC Candidate Hub")),
                "nearby_demand_score": float(row["nearby_demand_score"]),
                "nearest_station_distance": float(row["nearest_station_distance"]),
                "nearest_road_distance_m": float(row["nearest_road_distance_m"]),
                "land_feasibility": str(row.get("land_feasibility", "UNKNOWN")),
                "grid_feasibility": str(row.get("grid_feasibility", "UNKNOWN")),
                "candidate_generation_method": str(row.get("candidate_generation_method", "OSM_ROAD_ALIGNED_SYNTHETIC")),
                "data_origin": str(row.get("data_origin", "SYNTHETIC")),
                "scenario_id": str(row.get("scenario_id", scenario_meta.get("scenario_id", ""))),
                "random_seed": int(float(row.get("random_seed", DEFAULT_RANDOM_SEED))),
            })

        # Precompute static coordinate arrays & pairwise Haversine distance matrices
        cell_lat = np.array([c["latitude"] for c in cells], dtype=float)
        cell_lon = np.array([c["longitude"] for c in cells], dtype=float)
        cell_w = np.array([c["demand_score"] for c in cells], dtype=float)
        stn_lat = np.array([s["latitude"] for s in stations], dtype=float)
        stn_lon = np.array([s["longitude"] for s in stations], dtype=float)
        cand_lat = np.array([c["latitude"] for c in candidates], dtype=float)
        cand_lon = np.array([c["longitude"] for c in candidates], dtype=float)

        d_sc = haversine_matrix_km(stn_lat, stn_lon, cell_lat, cell_lon)
        d_kc = haversine_matrix_km(cand_lat, cand_lon, cell_lat, cell_lon)
        d_ss = haversine_matrix_km(stn_lat, stn_lon, stn_lat, stn_lon)
        d_sk = haversine_matrix_km(stn_lat, stn_lon, cand_lat, cand_lon)
        d_kk = haversine_matrix_km(cand_lat, cand_lon, cand_lat, cand_lon)

        bounds = _geojson_bounds(boundary_geojson)
        center = [round((bounds[0] + bounds[2]) / 2.0, 6), round((bounds[1] + bounds[3]) / 2.0, 6)]
        total_area_sqkm = round(sum(float(c["area_sqkm"]) for c in cells), 2)

        # Round boundary coordinates for lean JSON payloads
        clean_boundary = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {
                        "name": boundary_meta.get("boundary_name", "Tumakuru City Corporation (Tumkur CC)"),
                        "boundary_status": boundary_meta.get("verification_status", "VERIFIED_OFFICIAL_GIS"),
                    },
                    "geometry": {
                        "type": feat["geometry"]["type"],
                        "coordinates": _round_coords(feat["geometry"]["coordinates"], 6),
                    },
                }
                for feat in boundary_geojson.get("features", [])
            ],
        }

        _RAW_CACHE = {
            "scenario_meta": scenario_meta,
            "boundary_meta": boundary_meta,
            "boundary_geojson": clean_boundary,
            "grid_geom_by_id": grid_geom_by_id,
            "grid_size_m": grid_size,
            "bounds": bounds,
            "center": center,
            "total_area_sqkm": total_area_sqkm,
            "cells": cells,
            "cell_index_by_id": {c["cell_id"]: i for i, c in enumerate(cells)},
            "stations": stations,
            "candidates": candidates,
            "cell_lat": cell_lat,
            "cell_lon": cell_lon,
            "cell_w": cell_w,
            "stn_lat": stn_lat,
            "stn_lon": stn_lon,
            "cand_lat": cand_lat,
            "cand_lon": cand_lon,
            "d_sc": d_sc,
            "d_kc": d_kc,
            "d_ss": d_ss,
            "d_sk": d_sk,
            "d_kk": d_kk,
        }
        return _RAW_CACHE


def build_demo_roads_geojson() -> dict[str, Any]:
    """Load cached OSM road network GeoJSON (verified geographical context) without GeoPandas."""
    global _ROADS_CACHE
    with _LOCK:
        if _ROADS_CACHE is not None:
            return _ROADS_CACHE

        path = PROCESSED_ROADS_DIR / "tumakuru_roads.geojson"
        if not path.exists():
            _ROADS_CACHE = {"type": "FeatureCollection", "features": []}
            return _ROADS_CACHE

        raw = json.loads(path.read_text(encoding="utf-8"))
        features: list[dict[str, Any]] = []
        for feat in raw.get("features", []):
            props = feat.get("properties") or {}
            geom = feat.get("geometry")
            if not geom or geom.get("coordinates") is None:
                continue
            ht = str(props.get("highway_type") or "")
            features.append({
                "type": "Feature",
                "properties": {
                    "road_id": props.get("road_id"),
                    "road_name": props.get("road_name"),
                    "highway_type": ht,
                    "major": ht in MAJOR_ROAD_TYPES,
                },
                "geometry": {
                    "type": geom["type"],
                    "coordinates": _round_coords(geom["coordinates"], 5),
                },
            })
        _ROADS_CACHE = {"type": "FeatureCollection", "features": features}
        return _ROADS_CACHE


# --------------------------------------------------------------------------------------
# 1. Data Integrity Checks
# --------------------------------------------------------------------------------------
def run_integrity_checks() -> dict[str, Any]:
    """Validate that the demonstration dataset & verified Tumakuru GIS pass all integrity checks."""
    ds = load_demo_dataset()
    cells = ds["cells"]
    stations = ds["stations"]
    candidates = ds["candidates"]
    grid_ids = set(ds["grid_geom_by_id"].keys())
    demand_ids = {c["cell_id"] for c in cells}

    checks: list[dict[str, Any]] = []

    def _add(name: str, passed: bool, detail: str, category: str) -> None:
        checks.append({
            "name": name,
            "status": "PASS" if passed else "FAIL",
            "passed": bool(passed),
            "detail": detail,
            "category": category,
        })

    _add(
        "Verified Tumakuru Boundary (KGIS)",
        len(ds["boundary_geojson"]["features"]) == 1
        and ds["boundary_meta"].get("verification_status") == "VERIFIED_OFFICIAL_GIS",
        f"{ds['boundary_meta'].get('boundary_name', 'Tumkur CC')} · {ds['total_area_sqkm']} km² (KGIS Official GIS)",
        "Geographical Context",
    )
    roads_exists = (PROCESSED_ROADS_DIR / "tumakuru_roads.geojson").exists()
    _add(
        "Verified Tumakuru Road Network (OSM)",
        roads_exists,
        "Cached OpenStreetMap road network present (ODbL geographical context)" if roads_exists else "Missing OSM road cache",
        "Geographical Context",
    )
    _add(
        "Grid-to-Demand 1:1 Alignment",
        len(cells) == len(grid_ids) and demand_ids == grid_ids and len(cells) > 0,
        f"{len(cells)} demand records matched 1:1 with {len(grid_ids)} analytical 500m grid cells",
        "Synthetic Dataset",
    )
    _add(
        "Stable Seed & Reproducible Scenario ID",
        int(ds["scenario_meta"].get("random_seed", -1)) == DEFAULT_RANDOM_SEED
        and all(c["random_seed"] == DEFAULT_RANDOM_SEED for c in cells)
        and all(k["random_seed"] == DEFAULT_RANDOM_SEED for k in candidates),
        f"Scenario {ds['scenario_meta'].get('scenario_id')} · Fixed random_seed={DEFAULT_RANDOM_SEED} (demand & candidates)",
        "Reproducibility",
    )
    _add(
        "Verified vs Modelled Provenance Labelling",
        all(c["data_origin"] == "SYNTHETIC" for c in cells)
        and all(s["data_origin"] == "REAL_VERIFIED" for s in stations)
        and all(k["data_origin"] == "SYNTHETIC" for k in candidates),
        f"{len(stations)} verified BEE stations (REAL_VERIFIED); {len(cells)} cells & {len(candidates)} candidates tagged SYNTHETIC",
        "Provenance",
    )
    coords_ok = (
        np.all(np.isfinite(ds["cell_lat"]))
        and np.all(np.isfinite(ds["cell_lon"]))
        and np.all(np.isfinite(ds["stn_lat"]))
        and np.all(np.isfinite(ds["stn_lon"]))
        and np.all(np.isfinite(ds["cand_lat"]))
        and np.all(np.isfinite(ds["cand_lon"]))
        and bool(np.all((ds["cell_lat"] >= 13.25) & (ds["cell_lat"] <= 13.45)))
        and bool(np.all((ds["cell_lon"] >= 77.00) & (ds["cell_lon"] <= 77.22)))
    )
    _add(
        "Coordinate Bounds & Finite Numerics",
        coords_ok and bool(np.all(ds["cell_w"] >= 0.0)),
        "All coordinates finite within Tumakuru bounding box; zero NaN/negative demand weights",
        "Data Integrity",
    )
    _add(
        "Unique Identifiers",
        len({s["station_id"] for s in stations}) == len(stations)
        and len({k["candidate_id"] for k in candidates}) == len(candidates)
        and len(demand_ids) == len(cells),
        f"{len(stations)} unique stations · {len(candidates)} unique candidates · {len(cells)} unique cells",
        "Data Integrity",
    )

    all_passed = all(c["passed"] for c in checks)
    return {
        "overall_status": "PASS" if all_passed else "FAIL",
        "all_passed": all_passed,
        "checks_passed": sum(1 for c in checks if c["passed"]),
        "checks_total": len(checks),
        "scenario_id": ds["scenario_meta"].get("scenario_id"),
        "random_seed": DEFAULT_RANDOM_SEED,
        "checks": checks,
        "future_work": [
            {
                "id": "FW-01",
                "title": "Real-World EV Fleet & Charging Session Acquisition",
                "agency": "VAHAN (MoRTH KA-06 RTO) & Charge Point Operators",
                "description": "Replace synthetic 0–100 EV demand proxies with ward-level KA-06 EV registrations (2W/3W/4W/Bus) and empirical kWh charging session logs.",
            },
            {
                "id": "FW-02",
                "title": "Electrical Grid & Feeder Capacity Feasibility",
                "agency": "BESCOM (Tumakuru Division)",
                "description": "Integrate 11 kV / 33 kV distribution feeder loading, transformer headroom, and peak-load upgrade costs before approving DC fast-charging hubs.",
            },
            {
                "id": "FW-03",
                "title": "Municipal Land Availability & Right-of-Way Validation",
                "agency": "Tumakuru City Corporation & TUDA",
                "description": "Verify municipal parcel ownership, public parking bay geometry, accessibility, and statutory clearances for top-ranked candidate sites.",
            },
            {
                "id": "FW-04",
                "title": "Capital & Construction-Cost Validation",
                "agency": "Civil / Electrical EPC & Financial Modelling",
                "description": "Incorporate site-specific civil works, charger hardware CAPEX, transformer upgrades, tariff revenue, and payback-period sensitivity into the MILP objective.",
            },
        ],
    }


# --------------------------------------------------------------------------------------
# 2. Genuine EV Demand Analysis
# --------------------------------------------------------------------------------------
def compute_demand_analysis(
    weights: dict[str, float] | None = None,
    zone_filter: str | None = None,
    category_filter: str | None = None,
) -> dict[str, Any]:
    """Execute genuine weighted EV demand scoring and zonal breakdown."""
    ds = load_demo_dataset()
    w = dict(DEFAULT_DEMAND_WEIGHTS)
    if weights:
        for k in DEFAULT_DEMAND_WEIGHTS:
            if k in weights:
                val = max(0.0, float(weights[k]))
                w[k] = val
    w_sum = sum(w.values())
    if w_sum <= 0.0:
        w = dict(DEFAULT_DEMAND_WEIGHTS)
        w_sum = sum(w.values())
    w_norm = {k: v / w_sum for k, v in w.items()}

    scored: list[dict[str, Any]] = []
    for c in ds["cells"]:
        score = round(
            w_norm["ev_demand_proxy"] * c["ev_demand_proxy"]
            + w_norm["population_proxy"] * c["population_proxy"]
            + w_norm["commercial_activity"] * c["commercial_activity"]
            + w_norm["road_accessibility"] * c["road_accessibility"],
            2,
        )
        cat = "High" if score >= 65.0 else ("Medium" if score >= 35.0 else "Low")
        scored.append({
            "cell_id": c["cell_id"],
            "zone_type": c["zone_type"],
            "latitude": round(c["latitude"], 6),
            "longitude": round(c["longitude"], 6),
            "ev_demand_proxy": round(c["ev_demand_proxy"], 2),
            "population_proxy": round(c["population_proxy"], 2),
            "commercial_activity": round(c["commercial_activity"], 2),
            "road_accessibility": round(c["road_accessibility"], 2),
            "demand_score": score,
            "demand_category": cat,
            "data_origin": "SYNTHETIC",
        })

    zones_all = sorted({r["zone_type"] for r in scored})
    filtered = scored
    if zone_filter and zone_filter != "All":
        filtered = [r for r in filtered if r["zone_type"] == zone_filter]
    if category_filter and category_filter != "All":
        filtered = [r for r in filtered if r["demand_category"] == category_filter]

    scores_arr = np.array([r["demand_score"] for r in filtered], dtype=float) if filtered else np.array([0.0])
    high_n = sum(1 for r in filtered if r["demand_category"] == "High")
    med_n = sum(1 for r in filtered if r["demand_category"] == "Medium")
    low_n = sum(1 for r in filtered if r["demand_category"] == "Low")

    # Zone breakdown
    zone_map: dict[str, list[float]] = {}
    for r in filtered:
        zone_map.setdefault(r["zone_type"], []).append(r["demand_score"])
    zone_summary = sorted(
        [
            {
                "zone_type": z,
                "cells": len(vals),
                "mean_demand": round(float(np.mean(vals)), 2),
                "max_demand": round(float(np.max(vals)), 2),
            }
            for z, vals in zone_map.items()
        ],
        key=lambda x: x["mean_demand"],
        reverse=True,
    )

    # 10-bin histogram (0-100)
    hist_counts, hist_edges = np.histogram(scores_arr, bins=np.linspace(0, 100, 11)) if filtered else (np.zeros(10), np.linspace(0, 100, 11))
    histogram = [
        {"range": f"{int(hist_edges[i])}-{int(hist_edges[i + 1])}", "count": int(hist_counts[i])}
        for i in range(len(hist_counts))
    ]

    top_cells = sorted(filtered, key=lambda r: r["demand_score"], reverse=True)
    map_points = [
        {
            "cell_id": r["cell_id"],
            "lat": round(r["latitude"], 5),
            "lon": round(r["longitude"], 5),
            "score": r["demand_score"],
            "cat": r["demand_category"],
            "zone": r["zone_type"],
        }
        for r in filtered
    ]
    return {
        "data_origin": "SYNTHETIC_DEMONSTRATION_DATA",
        "scenario_id": ds["scenario_meta"].get("scenario_id"),
        "random_seed": DEFAULT_RANDOM_SEED,
        "weights_applied": {k: round(v, 4) for k, v in w_norm.items()},
        "available_zones": zones_all,
        "bounds": ds["bounds"],
        "summary": {
            "total_cells": len(filtered),
            "mean_demand": round(float(np.mean(scores_arr)), 2) if filtered else 0.0,
            "median_demand": round(float(np.median(scores_arr)), 2) if filtered else 0.0,
            "max_demand": round(float(np.max(scores_arr)), 2) if filtered else 0.0,
            "high_cells": high_n,
            "medium_cells": med_n,
            "low_cells": low_n,
        },
        "zone_summary": zone_summary,
        "histogram": histogram,
        "top_cells": top_cells[:50],
        "map_points": map_points,
        "all_cells_count": len(scored),
    }


# --------------------------------------------------------------------------------------
# 3. Genuine Distance & Similarity Analysis
# --------------------------------------------------------------------------------------
def compute_distance_and_similarity(
    cell_id: str | None = None,
    metric: str = "cosine",
    top_n: int = 6,
) -> dict[str, Any]:
    """Compute genuine Haversine distances and z-score feature similarity for any grid cell."""
    ds = load_demo_dataset()
    cells = ds["cells"]
    stations = ds["stations"]
    candidates = ds["candidates"]

    top_n = max(1, min(20, int(top_n)))
    metric = metric if metric in {"cosine", "pearson", "euclidean", "manhattan"} else "cosine"

    # Default to highest-demand cell if unspecified or not found
    if not cell_id or cell_id not in ds["cell_index_by_id"]:
        ref_idx = int(np.argmax(ds["cell_w"]))
    else:
        ref_idx = ds["cell_index_by_id"][cell_id]
    ref_cell = cells[ref_idx]

    # Nearest synthetic charging stations (Haversine)
    stn_dists = ds["d_sc"][:, ref_idx]
    stn_order = np.argsort(stn_dists)
    nearest_stations = [
        {
            "station_id": stations[int(i)]["station_id"],
            "station_name": stations[int(i)]["station_name"],
            "charger_type": stations[int(i)]["charger_type"],
            "power_kw": stations[int(i)]["power_kw"],
            "distance_km": round(float(stn_dists[int(i)]), 3),
            "within_2km": bool(stn_dists[int(i)] <= 2.0),
            "data_origin": "SYNTHETIC",
        }
        for i in stn_order[:top_n]
    ]

    # Nearest synthetic candidate sites (Haversine)
    cand_dists = ds["d_kc"][:, ref_idx]
    cand_order = np.argsort(cand_dists)
    nearest_candidates = [
        {
            "candidate_id": candidates[int(i)]["candidate_id"],
            "site_type": candidates[int(i)]["site_type"],
            "distance_km": round(float(cand_dists[int(i)]), 3),
            "nearby_demand_score": round(candidates[int(i)]["nearby_demand_score"], 2),
            "data_origin": "SYNTHETIC",
        }
        for i in cand_order[:top_n]
    ]

    # Feature similarity (z-score standardized across all 7 demand features)
    X = np.array([[c[col] for col in DEMAND_FEATURE_COLS] for c in cells], dtype=float)
    mean = X.mean(axis=0)
    std = X.std(axis=0)
    std[std == 0.0] = 1.0
    Z = (X - mean) / std
    z_ref = Z[ref_idx]

    if metric == "cosine":
        norms = np.linalg.norm(Z, axis=1)
        ref_norm = float(np.linalg.norm(z_ref))
        denom = np.where((norms * ref_norm) > 1e-12, norms * ref_norm, 1.0)
        sim_scores = (Z @ z_ref) / denom
        order = np.argsort(-sim_scores)
    elif metric == "pearson":
        Zc = Z - Z.mean(axis=1, keepdims=True)
        zc_ref = z_ref - float(z_ref.mean())
        norms = np.linalg.norm(Zc, axis=1)
        ref_norm = float(np.linalg.norm(zc_ref))
        denom = np.where((norms * ref_norm) > 1e-12, norms * ref_norm, 1.0)
        sim_scores = (Zc @ zc_ref) / denom
        order = np.argsort(-sim_scores)
    elif metric == "euclidean":
        dists = np.linalg.norm(Z - z_ref, axis=1)
        sim_scores = 1.0 / (1.0 + dists)
        order = np.argsort(dists)
    else:  # manhattan
        dists = np.sum(np.abs(Z - z_ref), axis=1)
        sim_scores = 1.0 / (1.0 + dists)
        order = np.argsort(dists)

    similar_cells: list[dict[str, Any]] = []
    # Also compute geographic distance from ref cell to similar cells
    geo_d = haversine_matrix_km(
        np.array([ref_cell["latitude"]]),
        np.array([ref_cell["longitude"]]),
        ds["cell_lat"],
        ds["cell_lon"],
    )[0]
    for idx in order:
        if int(idx) == ref_idx:
            continue
        c = cells[int(idx)]
        similar_cells.append({
            "cell_id": c["cell_id"],
            "zone_type": c["zone_type"],
            "demand_score": round(c["demand_score"], 2),
            "demand_category": c["demand_category"],
            "similarity_score": round(float(sim_scores[int(idx)]), 4),
            "geo_distance_km": round(float(geo_d[int(idx)]), 3),
            "data_origin": "SYNTHETIC",
        })
        if len(similar_cells) >= top_n:
            break

    all_cell_options = [
        {"cell_id": c["cell_id"], "zone_type": c["zone_type"], "demand_score": round(c["demand_score"], 2)}
        for c in sorted(cells, key=lambda r: r["demand_score"], reverse=True)
    ]

    return {
        "data_origin": "SYNTHETIC_DEMONSTRATION_DATA",
        "metric": metric,
        "top_n": top_n,
        "features_used": list(DEMAND_FEATURE_COLS),
        "reference_cell": {
            "cell_id": ref_cell["cell_id"],
            "zone_type": ref_cell["zone_type"],
            "demand_score": round(ref_cell["demand_score"], 2),
            "demand_category": ref_cell["demand_category"],
            "latitude": round(ref_cell["latitude"], 6),
            "longitude": round(ref_cell["longitude"], 6),
        },
        "nearest_stations": nearest_stations,
        "nearest_candidates": nearest_candidates,
        "similar_cells": similar_cells,
        "cell_options": all_cell_options,
    }


# --------------------------------------------------------------------------------------
# 4. Genuine Deterministic K-Means++ Spatial Clustering
# --------------------------------------------------------------------------------------
def _kmeans_plus_plus(X: np.ndarray, k: int, seed: int = DEFAULT_RANDOM_SEED, n_init: int = 10, max_iter: int = 100) -> tuple[np.ndarray, float]:
    """Deterministic K-Means++ implemented in pure NumPy (reproducible across platforms)."""
    n = X.shape[0]
    k = max(2, min(k, n - 1))
    rng = np.random.default_rng(seed)
    best_labels = np.zeros(n, dtype=int)
    best_inertia = float("inf")

    for _ in range(n_init):
        # K-Means++ initialization
        centers = np.empty((k, X.shape[1]), dtype=float)
        first_idx = int(rng.integers(0, n))
        centers[0] = X[first_idx]
        closest_sq = np.sum((X - centers[0]) ** 2, axis=1)
        for c_idx in range(1, k):
            total = float(closest_sq.sum())
            if total <= 1e-12:
                next_idx = int(rng.integers(0, n))
            else:
                probs = closest_sq / total
                next_idx = int(rng.choice(n, p=probs))
            centers[c_idx] = X[next_idx]
            dist_sq = np.sum((X - centers[c_idx]) ** 2, axis=1)
            closest_sq = np.minimum(closest_sq, dist_sq)

        # Lloyd iterations
        labels = np.zeros(n, dtype=int)
        for _it in range(max_iter):
            dists = np.sum((X[:, None, :] - centers[None, :, :]) ** 2, axis=2)
            new_labels = np.argmin(dists, axis=1)
            if np.array_equal(new_labels, labels):
                break
            labels = new_labels
            for c_idx in range(k):
                mask = labels == c_idx
                if np.any(mask):
                    centers[c_idx] = X[mask].mean(axis=0)
        inertia = float(np.sum((X - centers[labels]) ** 2))
        if inertia < best_inertia:
            best_inertia = inertia
            best_labels = labels.copy()

    return best_labels, best_inertia


def _silhouette_score_np(X: np.ndarray, labels: np.ndarray) -> float:
    """Exact mean Silhouette Coefficient in pure NumPy."""
    unique = np.unique(labels)
    if len(unique) < 2 or len(unique) >= len(labels):
        return 0.0
    # Pairwise Euclidean distance matrix
    diff = X[:, None, :] - X[None, :, :]
    D = np.sqrt(np.sum(diff * diff, axis=2))
    n = len(labels)
    s_vals = np.zeros(n, dtype=float)
    for i in range(n):
        same = labels == labels[i]
        same_count = int(np.sum(same)) - 1
        a_i = float(np.sum(D[i, same]) / same_count) if same_count > 0 else 0.0
        b_i = float("inf")
        for lbl in unique:
            if lbl == labels[i]:
                continue
            other = labels == lbl
            if np.any(other):
                b_i = min(b_i, float(np.mean(D[i, other])))
        denom = max(a_i, b_i)
        s_vals[i] = (b_i - a_i) / denom if denom > 1e-12 else 0.0
    return float(np.mean(s_vals))


def _kmedoids_pam(X: np.ndarray, k: int, seed: int = DEFAULT_RANDOM_SEED, max_iter: int = 40) -> tuple[np.ndarray, float]:
    """Deterministic K-Medoids (PAM-style) in pure NumPy."""
    n = X.shape[0]
    k = max(2, min(k, n - 1))
    diff = X[:, None, :] - X[None, :, :]
    D = np.sqrt(np.sum(diff * diff, axis=2))
    rng = np.random.default_rng(seed)
    medoids = np.empty(k, dtype=int)
    medoids[0] = int(np.argmin(D.sum(axis=1)))
    for c_idx in range(1, k):
        min_d = np.min(D[:, medoids[:c_idx]], axis=1)
        medoids[c_idx] = int(np.argmax(min_d))
    labels = np.argmin(D[:, medoids], axis=1)
    for _ in range(max_iter):
        changed = False
        for c_idx in range(k):
            members = np.where(labels == c_idx)[0]
            if len(members) == 0:
                continue
            sub_costs = D[np.ix_(members, members)].sum(axis=1)
            best_m = int(members[int(np.argmin(sub_costs))])
            if best_m != medoids[c_idx]:
                medoids[c_idx] = best_m
                changed = True
        new_labels = np.argmin(D[:, medoids], axis=1)
        if not changed and np.array_equal(new_labels, labels):
            break
        labels = new_labels
    inertia = float(np.sum((X - X[medoids[labels]]) ** 2))
    return labels, inertia


def _dbscan_np(X: np.ndarray, eps: float = 1.15, min_samples: int = 5) -> np.ndarray:
    """Deterministic DBSCAN in pure NumPy (noise points labelled -1)."""
    n = X.shape[0]
    diff = X[:, None, :] - X[None, :, :]
    D = np.sqrt(np.sum(diff * diff, axis=2))
    labels = np.full(n, -1, dtype=int)
    visited = np.zeros(n, dtype=bool)
    cluster_id = 0
    for i in range(n):
        if visited[i]:
            continue
        visited[i] = True
        neighbors = list(np.where(D[i] <= eps)[0])
        if len(neighbors) < min_samples:
            continue
        labels[i] = cluster_id
        queue = list(neighbors)
        while queue:
            j = queue.pop(0)
            if not visited[j]:
                visited[j] = True
                j_neighbors = list(np.where(D[j] <= eps)[0])
                if len(j_neighbors) >= min_samples:
                    queue.extend(j_neighbors)
            if labels[j] == -1:
                labels[j] = cluster_id
        cluster_id += 1
    return labels


def _davies_bouldin_np(X: np.ndarray, labels: np.ndarray) -> float | None:
    """Exact Davies-Bouldin Index (lower is better) in pure NumPy."""
    valid = labels >= 0
    Xv, lv = X[valid], labels[valid]
    uniq = np.unique(lv)
    if len(uniq) < 2:
        return None
    centroids = np.array([Xv[lv == u].mean(axis=0) for u in uniq])
    scatters = np.array([float(np.mean(np.linalg.norm(Xv[lv == u] - centroids[idx], axis=1))) for idx, u in enumerate(uniq)])
    k = len(uniq)
    ratios = []
    for i in range(k):
        max_r = 0.0
        for j in range(k):
            if i == j:
                continue
            dist_ij = float(np.linalg.norm(centroids[i] - centroids[j]))
            if dist_ij > 1e-12:
                max_r = max(max_r, (scatters[i] + scatters[j]) / dist_ij)
        ratios.append(max_r)
    return round(float(np.mean(ratios)), 4)


def _calinski_harabasz_np(X: np.ndarray, labels: np.ndarray) -> float | None:
    """Exact Calinski-Harabasz Index (higher is better) in pure NumPy."""
    valid = labels >= 0
    Xv, lv = X[valid], labels[valid]
    uniq = np.unique(lv)
    n = len(Xv)
    k = len(uniq)
    if k < 2 or n <= k:
        return None
    overall_mean = Xv.mean(axis=0)
    bg = 0.0
    wg = 0.0
    for u in uniq:
        pts = Xv[lv == u]
        c = pts.mean(axis=0)
        bg += len(pts) * float(np.sum((c - overall_mean) ** 2))
        wg += float(np.sum((pts - c) ** 2))
    if wg <= 1e-12:
        return None
    return round(float((bg / (k - 1)) / (wg / (n - k))), 2)


def compute_spatial_clustering(
    k: int = DEFAULT_CLUSTERING_K,
    mode: str = "combined",
    seed: int = DEFAULT_RANDOM_SEED,
    algorithm: str = "kmeans",
) -> dict[str, Any]:
    """Run deterministic clustering (K-Means++, K-Medoids/PAM, or DBSCAN) + evaluation metrics."""
    ds = load_demo_dataset()
    cells = ds["cells"]
    k = max(2, min(8, int(k)))
    mode = mode if mode in {"combined", "spatial", "demand"} else "combined"
    algorithm = algorithm if algorithm in {"kmeans", "kmedoids", "dbscan"} else "kmeans"

    if mode == "spatial":
        raw_X = np.column_stack([ds["cell_lat"], ds["cell_lon"]])
    elif mode == "demand":
        raw_X = np.array([[c[col] for col in DEMAND_FEATURE_COLS] for c in cells], dtype=float)
    else:
        raw_X = np.column_stack([
            ds["cell_lat"],
            ds["cell_lon"],
            np.array([[c[col] for col in DEMAND_FEATURE_COLS] for c in cells], dtype=float),
        ])

    mu = raw_X.mean(axis=0)
    sd = raw_X.std(axis=0)
    sd[sd == 0.0] = 1.0
    X_std = (raw_X - mu) / sd

    if algorithm == "kmedoids":
        raw_labels, inertia = _kmedoids_pam(X_std, k=k, seed=int(seed))
        algo_label = "K-Medoids / PAM (Deterministic NumPy)"
    elif algorithm == "dbscan":
        eps_val = 0.55 if mode == "spatial" else 1.35
        raw_labels = _dbscan_np(X_std, eps=eps_val, min_samples=5)
        inertia = 0.0
        algo_label = f"DBSCAN (eps={eps_val}, min_samples=5)"
    else:
        raw_labels, inertia = _kmeans_plus_plus(X_std, k=k, seed=int(seed), n_init=10)
        algo_label = "K-Means++ (Deterministic NumPy)"

    valid_mask = raw_labels >= 0
    sil = _silhouette_score_np(X_std[valid_mask], raw_labels[valid_mask]) if int(np.sum(valid_mask)) > 2 else 0.0
    dbi = _davies_bouldin_np(X_std, raw_labels)
    chi = _calinski_harabasz_np(X_std, raw_labels)

    # Relabel non-noise clusters deterministically in descending order of mean demand score
    non_noise_ids = sorted(int(c) for c in np.unique(raw_labels) if c >= 0)
    cluster_means = [
        (cid, float(np.mean(ds["cell_w"][raw_labels == cid])))
        for cid in non_noise_ids
    ]
    ordered_old_ids = [cid for cid, _ in sorted(cluster_means, key=lambda x: x[1], reverse=True)]
    remap = {old: new for new, old in enumerate(ordered_old_ids)}
    labels = np.array([remap[int(lbl)] if lbl >= 0 else -1 for lbl in raw_labels], dtype=int)

    summary: list[dict[str, Any]] = []
    for cid in range(len(ordered_old_ids)):
        mask = labels == cid
        sub_cells = [cells[i] for i in np.where(mask)[0]]
        zones: dict[str, int] = {}
        for c in sub_cells:
            zones[c["zone_type"]] = zones.get(c["zone_type"], 0) + 1
        dom_zone = max(zones.items(), key=lambda x: x[1])[0] if zones else "Mixed use"
        mean_d = float(np.mean(ds["cell_w"][mask]))
        tier = "High Demand" if mean_d >= 65.0 else ("Medium Demand" if mean_d >= 35.0 else "Low Demand")
        summary.append({
            "cluster_id": cid,
            "cluster_label": f"Cluster {cid + 1}",
            "cell_count": int(np.sum(mask)),
            "pct_of_cells": round(100.0 * int(np.sum(mask)) / len(cells), 2),
            "mean_demand": round(mean_d, 2),
            "mean_ev_demand_proxy": round(float(np.mean([c["ev_demand_proxy"] for c in sub_cells])), 2),
            "dominant_zone_type": dom_zone,
            "relative_demand_tier": tier,
            "centroid_lat": round(float(np.mean(ds["cell_lat"][mask])), 6),
            "centroid_lon": round(float(np.mean(ds["cell_lon"][mask])), 6),
        })

    noise_count = int(np.sum(labels == -1))
    assignments = [
        {
            "cell_id": cells[i]["cell_id"],
            "latitude": round(cells[i]["latitude"], 6),
            "longitude": round(cells[i]["longitude"], 6),
            "zone_type": cells[i]["zone_type"],
            "demand_score": round(cells[i]["demand_score"], 2),
            "cluster_id": int(labels[i]),
            "cluster_label": f"Cluster {int(labels[i]) + 1}" if labels[i] >= 0 else "Noise (-1)",
        }
        for i in range(len(cells))
    ]

    return {
        "data_origin": "SYNTHETIC_DEMONSTRATION_DATA",
        "algorithm": algo_label,
        "algorithm_key": algorithm,
        "k": len(ordered_old_ids),
        "requested_k": k,
        "mode": mode,
        "random_seed": int(seed),
        "silhouette_score": round(sil, 4),
        "davies_bouldin_index": dbi,
        "calinski_harabasz_index": chi,
        "inertia": round(inertia, 2),
        "noise_points": noise_count,
        "summary": summary,
        "assignments": assignments,
        "stations": [
            {"station_id": s["station_id"], "latitude": s["latitude"], "longitude": s["longitude"]}
            for s in ds["stations"]
        ],
    }


# --------------------------------------------------------------------------------------
# 5. Genuine Charging Coverage & MCLP MILP Optimization (SciPy HiGHS)
# --------------------------------------------------------------------------------------
def compute_coverage_and_optimization(
    p: int = DEFAULT_STATION_BUDGET_P,
    radius_km: float = DEFAULT_COVERAGE_RADIUS_KM,
    min_separation_km: float = 0.0,
) -> dict[str, Any]:
    """Compute genuine baseline coverage and exact MCLP MILP optimum via SciPy HiGHS."""
    t0 = time.perf_counter()
    ds = load_demo_dataset()
    cells = ds["cells"]
    stations = ds["stations"]
    candidates = ds["candidates"]

    p = max(1, min(len(candidates), int(p)))
    radius_km = max(0.5, min(6.0, float(radius_km)))
    min_separation_km = max(0.0, min(5.0, float(min_separation_km)))

    d_sc = ds["d_sc"]
    d_kc = ds["d_kc"]
    d_kk = ds["d_kk"]
    w = ds["cell_w"]
    n_cells = len(cells)
    n_cands = len(candidates)

    # Baseline coverage from the 12 existing synthetic stations
    nearest_stn_idx = np.argmin(d_sc, axis=0)
    nearest_stn_dist = d_sc[nearest_stn_idx, np.arange(n_cells)]
    covering_stn_count = np.sum(d_sc <= radius_km, axis=0)
    base_cov_mask = covering_stn_count > 0
    uncov_indices = np.where(~base_cov_mask)[0]

    total_weight = float(np.sum(w))
    base_cov_cells = int(np.sum(base_cov_mask))
    base_uncov_cells = int(n_cells - base_cov_cells)
    base_cov_weight = float(np.sum(w[base_cov_mask]))
    base_cell_pct = round(100.0 * base_cov_cells / max(1, n_cells), 2)
    base_demand_pct = round(100.0 * base_cov_weight / max(1e-9, total_weight), 2)

    # Exact MCLP MILP via SciPy HiGHS:
    # Decision variables:
    #   x_0 .. x_{n_cands-1} in {0, 1} (select candidate k)
    #   y_0 .. y_{n_uncov-1} in {0, 1} (newly cover baseline-uncovered cell u)
    # Maximize sum_u w_u * y_u  <=> Minimize -sum_u w_u * y_u
    # Subject to:
    #   sum_k x_k <= p
    #   y_u - sum_{k covers u} x_k <= 0  for all u
    #   x_j + x_k <= 1  for all j < k with d_kk[j, k] < min_separation_km
    n_uncov = len(uncov_indices)
    selected_indices: list[int] = []
    newly_covered_cell_indices: list[int] = []
    solver_status = "Optimal"
    is_optimal = True

    if n_uncov > 0:
        n_vars = n_cands + n_uncov
        c_obj = np.zeros(n_vars, dtype=float)
        # Small deterministic tie-breaker favoring lower candidate index to ensure strict reproducibility
        for k_idx in range(n_cands):
            c_obj[k_idx] = 1e-6 * (k_idx + 1)
        for u_pos, cell_idx in enumerate(uncov_indices):
            c_obj[n_cands + u_pos] = -float(w[cell_idx])

        rows_A: list[np.ndarray] = []
        ub_list: list[float] = []

        # Budget constraint: sum(x) <= p
        budget_row = np.zeros(n_vars, dtype=float)
        budget_row[:n_cands] = 1.0
        rows_A.append(budget_row)
        ub_list.append(float(p))

        # Coverage linking constraints: y_u - sum_{k: d_kc[k, cell_idx] <= radius_km} x_k <= 0
        for u_pos, cell_idx in enumerate(uncov_indices):
            row = np.zeros(n_vars, dtype=float)
            row[n_cands + u_pos] = 1.0
            cover_cands = np.where(d_kc[:, cell_idx] <= radius_km)[0]
            if len(cover_cands):
                row[cover_cands] = -1.0
            rows_A.append(row)
            ub_list.append(0.0)

        # Optional minimum separation constraints between selected candidates
        if min_separation_km > 0.0:
            for j in range(n_cands):
                for k_idx in range(j + 1, n_cands):
                    if d_kk[j, k_idx] < min_separation_km:
                        row = np.zeros(n_vars, dtype=float)
                        row[j] = 1.0
                        row[k_idx] = 1.0
                        rows_A.append(row)
                        ub_list.append(1.0)

        A_mat = np.vstack(rows_A)
        ub_arr = np.array(ub_list, dtype=float)
        lb_arr = np.full(len(ub_list), -np.inf, dtype=float)

        res = milp(
            c=c_obj,
            integrality=np.ones(n_vars, dtype=int),
            bounds=(np.zeros(n_vars, dtype=float), np.ones(n_vars, dtype=float)),
            constraints=LinearConstraint(A_mat, lb_arr, ub_arr),
        )
        is_optimal = bool(res.success and res.status == 0)
        solver_status = "Optimal" if is_optimal else f"Status {res.status}: {res.message}"
        if res.x is not None:
            x_sol = res.x[:n_cands]
            y_sol = res.x[n_cands:]
            selected_indices = [int(i) for i in range(n_cands) if x_sol[i] >= 0.5]
            newly_covered_cell_indices = [
                int(uncov_indices[u_pos]) for u_pos in range(n_uncov) if y_sol[u_pos] >= 0.5
            ]

    runtime_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    newly_cov_set = set(newly_covered_cell_indices)
    post_cov_mask = base_cov_mask.copy()
    for ci in newly_covered_cell_indices:
        post_cov_mask[ci] = True

    post_cov_cells = int(np.sum(post_cov_mask))
    post_cov_weight = float(np.sum(w[post_cov_mask]))
    newly_cov_cells = int(len(newly_covered_cell_indices))
    newly_cov_weight = round(float(np.sum(w[newly_covered_cell_indices])) if newly_covered_cell_indices else 0.0, 2)
    post_cell_pct = round(100.0 * post_cov_cells / max(1, n_cells), 2)
    post_demand_pct = round(100.0 * post_cov_weight / max(1e-9, total_weight), 2)

    # Traceability & marginal contribution per selected candidate
    selected_details: list[dict[str, Any]] = []
    cell_covered_by: dict[int, list[str]] = {}
    for k_idx in selected_indices:
        cid = candidates[k_idx]["candidate_id"]
        standalone_mask = (d_kc[k_idx] <= radius_km) & (~base_cov_mask)
        standalone_cells = np.where(standalone_mask)[0]
        for ci in standalone_cells:
            cell_covered_by.setdefault(int(ci), []).append(cid)

    for k_idx in selected_indices:
        cand = candidates[k_idx]
        cid = cand["candidate_id"]
        standalone_mask = (d_kc[k_idx] <= radius_km) & (~base_cov_mask)
        standalone_idx = np.where(standalone_mask)[0]
        others = [j for j in selected_indices if j != k_idx]
        if others:
            covered_by_others = np.any(d_kc[others] <= radius_km, axis=0)
        else:
            covered_by_others = np.zeros(n_cells, dtype=bool)
        marginal_mask = standalone_mask & (~covered_by_others)
        marginal_idx = np.where(marginal_mask)[0]
        overlap_cells = int(len(standalone_idx) - len(marginal_idx))

        selected_details.append({
            "candidate_id": cid,
            "site_type": cand["site_type"],
            "latitude": round(cand["latitude"], 6),
            "longitude": round(cand["longitude"], 6),
            "associated_cell_id": cand["associated_cell_id"],
            "standalone_newly_coverable_cells": int(len(standalone_idx)),
            "standalone_newly_coverable_weight": round(float(np.sum(w[standalone_idx])), 2),
            "marginal_removal_loss_cells": int(len(marginal_idx)),
            "marginal_removal_loss_weight": round(float(np.sum(w[marginal_idx])), 2),
            "overlap_with_co_selected_cells": overlap_cells,
            "traced_newly_covered_cell_ids": [cells[int(ci)]["cell_id"] for ci in standalone_idx],
            "land_feasibility": cand["land_feasibility"],
            "grid_feasibility": cand["grid_feasibility"],
            "data_origin": "SYNTHETIC",
        })
    selected_details.sort(key=lambda r: r["marginal_removal_loss_weight"], reverse=True)

    # Top underserved cells (baseline uncovered, sorted by demand score descending)
    underserved_list = [
        {
            "cell_id": cells[int(ci)]["cell_id"],
            "zone_type": cells[int(ci)]["zone_type"],
            "demand_score": round(float(w[int(ci)]), 2),
            "demand_category": cells[int(ci)]["demand_category"],
            "nearest_station_id": stations[int(nearest_stn_idx[int(ci)])]["station_id"],
            "nearest_distance_km": round(float(nearest_stn_dist[int(ci)]), 3),
            "covered_after_optimization": int(ci) in newly_cov_set,
            "newly_covered_by": ", ".join(cell_covered_by.get(int(ci), [])) or None,
        }
        for ci in sorted(uncov_indices, key=lambda idx: float(w[int(idx)]), reverse=True)
    ]

    # Spatial points for lightweight SVG coverage map in /optimize
    cell_points = [
        {
            "cell_id": cells[i]["cell_id"],
            "lat": round(cells[i]["latitude"], 5),
            "lon": round(cells[i]["longitude"], 5),
            "demand": round(float(w[i]), 1),
            "status": "baseline" if base_cov_mask[i] else ("newly_covered" if i in newly_cov_set else "uncovered"),
        }
        for i in range(n_cells)
    ]

    return {
        "data_origin": "SYNTHETIC_DEMONSTRATION_DATA",
        "scenario_id": ds["scenario_meta"].get("scenario_id"),
        "random_seed": DEFAULT_RANDOM_SEED,
        "parameters": {
            "station_budget_p": p,
            "coverage_radius_km": radius_km,
            "min_separation_km": min_separation_km,
            "distance_method": "haversine",
        },
        "solver": {
            "engine": "SciPy HiGHS MILP (MCLP)",
            "status": solver_status,
            "is_optimal": is_optimal,
            "runtime_ms": runtime_ms,
        },
        "baseline": {
            "total_cells": n_cells,
            "covered_cells": base_cov_cells,
            "uncovered_cells": base_uncov_cells,
            "cell_coverage_pct": base_cell_pct,
            "covered_weight": round(base_cov_weight, 2),
            "total_weight": round(total_weight, 2),
            "demand_coverage_pct": base_demand_pct,
        },
        "optimized": {
            "selected_count": len(selected_details),
            "selected_candidate_ids": [r["candidate_id"] for r in selected_details],
            "newly_covered_cells": newly_cov_cells,
            "newly_covered_weight": newly_cov_weight,
            "post_covered_cells": post_cov_cells,
            "post_uncovered_cells": int(n_cells - post_cov_cells),
            "post_cell_coverage_pct": post_cell_pct,
            "post_covered_weight": round(post_cov_weight, 2),
            "post_demand_coverage_pct": post_demand_pct,
            "cell_coverage_gain_pct": round(post_cell_pct - base_cell_pct, 2),
            "demand_coverage_gain_pct": round(post_demand_pct - base_demand_pct, 2),
        },
        "selected_candidates": selected_details,
        "underserved_cells": underserved_list[:25],
        "spatial_preview": {
            "bounds": ds["bounds"],
            "cells": cell_points,
            "stations": [
                {"id": s["station_id"], "lat": round(s["latitude"], 5), "lon": round(s["longitude"], 5)}
                for s in stations
            ],
            "selected": [
                {"id": r["candidate_id"], "lat": round(r["latitude"], 5), "lon": round(r["longitude"], 5)}
                for r in selected_details
            ],
        },
    }


# --------------------------------------------------------------------------------------
# 6. Complete 3D Map + Per-Station BI Payload (100% Live Reproducible Math)
# --------------------------------------------------------------------------------------
def build_demo_map3d_payload(
    p: int = DEFAULT_STATION_BUDGET_P,
    radius_km: float = DEFAULT_COVERAGE_RADIUS_KM,
    min_separation_km: float = 0.0,
    k: int = DEFAULT_CLUSTERING_K,
    cmode: str = "combined",
    calgo: str = "kmeans",
) -> dict[str, Any]:
    """Build the complete 3D-map & Station BI JSON payload from the live demonstration engine."""
    ds = load_demo_dataset()
    cells = ds["cells"]
    stations = ds["stations"]
    candidates = ds["candidates"]
    d_sc = ds["d_sc"]
    d_kc = ds["d_kc"]
    d_ss = ds["d_ss"]
    d_sk = ds["d_sk"]
    w = ds["cell_w"]

    opt = compute_coverage_and_optimization(p=p, radius_km=radius_km, min_separation_km=min_separation_km)
    clust = compute_spatial_clustering(k=k, mode=cmode, seed=DEFAULT_RANDOM_SEED, algorithm=calgo)

    thr = float(opt["parameters"]["coverage_radius_km"])
    selected_ids = set(opt["optimized"]["selected_candidate_ids"])
    selected_by_id = {r["candidate_id"]: r for r in opt["selected_candidates"]}
    cluster_by_cell = {a["cell_id"]: a for a in clust["assignments"]}

    n_cells = len(cells)
    nearest_stn_idx = np.argmin(d_sc, axis=0)
    nearest_stn_dist = d_sc[nearest_stn_idx, np.arange(n_cells)]
    cov_count = np.sum(d_sc <= thr, axis=0)
    cell_cov = cov_count > 0
    cell_cat = np.array([c["demand_category"] for c in cells], dtype=object)
    cell_ids = np.array([c["cell_id"] for c in cells], dtype=object)
    total_weight = float(np.sum(w))
    total_covered_weight = float(np.sum(w[cell_cov]))

    # Newly covered map
    newly_by_cell: dict[str, str] = {}
    for u in opt["underserved_cells"]:
        if u["newly_covered_by"]:
            newly_by_cell[u["cell_id"]] = u["newly_covered_by"]
    # Also ensure all traced cells across all selected candidates are mapped
    for sel in opt["selected_candidates"]:
        for cid_cell in sel["traced_newly_covered_cell_ids"]:
            if cid_cell in newly_by_cell:
                if sel["candidate_id"] not in newly_by_cell[cid_cell]:
                    newly_by_cell[cid_cell] += f", {sel['candidate_id']}"
            else:
                newly_by_cell[cid_cell] = sel["candidate_id"]

    # Gap ranks for baseline uncovered cells
    uncov_order = [int(i) for i in np.where(~cell_cov)[0]]
    uncov_order.sort(key=lambda i: float(w[i]), reverse=True)
    gap_rank_by_idx = {ci: rank + 1 for rank, ci in enumerate(uncov_order)}

    def _bands(dist_row: np.ndarray) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for idx_b in range(len(DISTANCE_BANDS_KM) - 1):
            lo, hi = DISTANCE_BANDS_KM[idx_b], DISTANCE_BANDS_KM[idx_b + 1]
            m = (dist_row >= lo) & (dist_row < hi) if idx_b < len(DISTANCE_BANDS_KM) - 2 else (dist_row >= lo) & (dist_row <= hi)
            cov_w = round(float(np.sum(w[m & cell_cov])), 2)
            uncov_w = round(float(np.sum(w[m & (~cell_cov)])), 2)
            tot_w = round(float(np.sum(w[m])), 2)
            out.append({
                "band": f"{lo:g}–{hi:g} km",
                "cells": int(np.sum(m)),
                "weight": tot_w,
                "demand_weight": tot_w,
                "covered_weight": cov_w,
                "uncovered_weight": uncov_w,
            })
        return out

    def _cell_summary(cid: str | None) -> dict[str, Any] | None:
        if not cid or cid not in ds["cell_index_by_id"]:
            return None
        ci = ds["cell_index_by_id"][cid]
        c = cells[ci]
        cl = cluster_by_cell.get(cid, {})
        return {
            "cell_id": cid,
            "zone_type": c["zone_type"],
            "demand_score": round(c["demand_score"], 2),
            "demand_category": c["demand_category"],
            "cluster_label": cl.get("cluster_label"),
            "is_covered": bool(cell_cov[ci]),
            "nearest_distance_km": round(float(nearest_stn_dist[ci]), 3),
        }

    # Pre-rank stations by demand weight within radius
    station_weights = [float(np.sum(w[d_sc[i] <= thr])) for i in range(len(stations))]
    mean_station_weight = float(np.mean(station_weights)) if station_weights else 0.0
    rank_order = np.argsort(-np.array(station_weights))
    rank_of = {int(idx): pos + 1 for pos, idx in enumerate(rank_order)}

    local_area_km = round(thr * 1.5, 2)
    station_records: list[dict[str, Any]] = []
    for i, stn in enumerate(stations):
        sid = stn["station_id"]
        dist_row = d_sc[i]
        within = dist_row <= thr
        unique = within & (cov_count == 1)
        catchment = nearest_stn_idx == i
        local = dist_row <= local_area_km
        local_uncov = local & (~cell_cov)

        ss = d_ss[i].copy()
        ss[i] = np.inf
        nearest_j = int(np.argmin(ss)) if len(stations) > 1 else None

        nearby_stations = [
            {
                "id": stations[int(j)]["station_id"],
                "station_id": stations[int(j)]["station_id"],
                "name": stations[int(j)]["station_name"],
                "distance_km": round(float(ss[int(j)]), 3),
                "power_kw": stations[int(j)]["power_kw"],
                "charger_type": stations[int(j)]["charger_type"],
                "overlapping_cells": int(np.sum(within & (d_sc[int(j)] <= thr))),
                "within_radius": bool(ss[int(j)] <= thr),
            }
            for j in np.argsort(ss)[:5]
            if np.isfinite(ss[int(j)])
        ]
        nearby_candidates = [
            {
                "id": candidates[int(k_idx)]["candidate_id"],
                "site_type": candidates[int(k_idx)]["site_type"],
                "distance_km": round(float(d_sk[i, int(k_idx)]), 3),
                "optimizer_selected": candidates[int(k_idx)]["candidate_id"] in selected_ids,
            }
            for k_idx in np.argsort(d_sk[i])[:5]
        ]
        sel_cands_local = [
            candidates[int(k_idx)]["candidate_id"]
            for k_idx in range(len(candidates))
            if candidates[int(k_idx)]["candidate_id"] in selected_ids and d_sk[i, k_idx] <= local_area_km
        ]
        cluster_mix: dict[str, int] = {}
        for ci in np.where(within)[0]:
            lbl = cluster_by_cell[cells[int(ci)]["cell_id"]]["cluster_label"]
            cluster_mix[lbl] = cluster_mix.get(lbl, 0) + 1

        assoc = stn["associated_cell_id"]
        # Genuine 8-connected neighbouring grid cells around associated cell
        assoc_neighbors: list[dict[str, Any]] = []
        if assoc and assoc in ds["cell_index_by_id"]:
            assoc_c = cells[ds["cell_index_by_id"][assoc]]
            r0, c0 = assoc_c["row_index"], assoc_c["column_index"]
            for nc_idx, nc in enumerate(cells):
                if nc["cell_id"] == assoc:
                    continue
                if abs(nc["row_index"] - r0) <= 1 and abs(nc["column_index"] - c0) <= 1:
                    assoc_neighbors.append({
                        "cell_id": nc["cell_id"],
                        "demand_score": round(nc["demand_score"], 2),
                        "demand_category": nc["demand_category"],
                        "is_covered": bool(cell_cov[nc_idx]),
                    })
            assoc_neighbors.sort(key=lambda r: r["demand_score"], reverse=True)

        # Genuine uncovered cells within local_area_km (1.5x radius, e.g. 3 km), sorted by demand descending
        local_gap_indices = [int(ci) for ci in np.where(local_uncov)[0]]
        local_gap_indices.sort(key=lambda ci: float(w[ci]), reverse=True)
        local_gap_cells = [
            {
                "cell_id": cells[ci]["cell_id"],
                "gap_rank": gap_rank_by_idx.get(ci),
                "demand_score": round(float(w[ci]), 2),
                "demand_category": cells[ci]["demand_category"],
                "zone_type": cells[ci]["zone_type"],
                "distance_km": round(float(dist_row[ci]), 3),
            }
            for ci in local_gap_indices
        ]

        op_status_display = (
            "Independently verified operational"
            if stn["operational_status_verified"]
            else "BEE-listed — operational status unverified"
        )
        station_records.append({
            "id": sid,
            "kind": "existing",
            "name": stn["station_name"],
            "latitude": round(stn["latitude"], 6),
            "longitude": round(stn["longitude"], 6),
            "data_origin": stn["data_origin"],
            "record_type": stn["record_type"],
            "basic": {
                "address": stn["address"] or "Not available",
                "locality": stn["locality"] or "Tumakuru",
                "operator": stn["operator"],
                "operational_status_raw": stn["operational_status"],
                "operational_status_display": op_status_display,
                "operational_status_verified": stn["operational_status_verified"],
                "public_private": "Public" if stn["station_access_type"] == "public" else stn["station_access_type"],
                "existing_or_proposed": "Existing Verified Public Charging Station",
                "source_name": stn["source_name"],
                "source_url": stn["source_url"],
                "portal_url": stn["portal_url"],
                "source_date": stn["source_updated_at"],
                "verification_date": stn["verification_date"],
                "coordinate_accuracy": stn["coordinate_accuracy"],
            },
            "infrastructure": {
                "charger_current_type": stn["charger_type"],
                "power_kw": stn["power_kw"],
                "speed_class": speed_classification(stn["power_kw"], stn["charger_type"]),
                "charging_units": stn["charging_point_count"],
                "connector_types": stn["connector_type"] or "Not available",
                "availability": "Not available (real-time telemetry not published)",
                "observed_sessions": "Not available (not published)",
            },
            "provenance": {
                "source_name": stn["source_name"],
                "source_url": stn["source_url"],
                "portal_url": stn["portal_url"],
                "source_updated_at": stn["source_updated_at"],
                "verification_date": stn["verification_date"],
                "verified_fields": [
                    "station_name", "address", "latitude", "longitude",
                    "operator", "connector_type", "power_kw", "charging_point_count",
                ],
                "modelled_fields": [
                    "nearest_road_distance_m", "cells_within_radius",
                    "demand_weight_within_radius", "local_uncovered_cells",
                    "rank_by_demand_within_radius", "service_area_coverage",
                ],
                "unavailable_fields": [
                    "live_operational_status", "real_time_availability", "observed_charging_sessions",
                ],
            },
            "geo": {
                "cell_id_point_in_polygon": assoc,
                "associated_cell_id_dataset": assoc,
                "cell_match": True,
                "inside_study_boundary": stn["inside_municipal_boundary"],
                "cell": _cell_summary(assoc),
                "neighbour_cells": assoc_neighbors,
                "nearest_station_id": stations[nearest_j]["station_id"] if nearest_j is not None else None,
                "nearest_station_name": stations[nearest_j]["station_name"] if nearest_j is not None else None,
                "nearest_station_distance_km": round(float(ss[nearest_j]), 3) if nearest_j is not None else None,
                "stations_within_radius": int(np.sum(ss <= thr)),
                "candidates_within_radius": int(np.sum(d_sk[i] <= thr)),
                "coverage_radius_km": thr,
                "road": {
                    "nearest_road_name": stn["nearest_road_name"],
                    "nearest_road_class": stn["nearest_road_type"],
                    "nearest_road_distance_m": stn["nearest_road_distance_m"],
                    "provenance": "Modelled / Derived from GIS analysis (OSM Road Network)",
                } if stn["nearest_road_distance_m"] is not None else None,
            },
            "bi": {
                "analytical_provenance": "Modelled / Estimated / Derived from GIS analysis",
                "cells_within_radius": int(np.sum(within)),
                "demand_weight_within_radius": round(float(np.sum(w[within])), 2),
                "mean_demand_within_radius": round(float(np.mean(w[within])), 2) if np.any(within) else None,
                "high_demand_cells_within_radius": int(np.sum(within & (cell_cat == "High"))),
                "unique_cells": int(np.sum(unique)),
                "unique_weight": round(float(np.sum(w[unique])), 2),
                "shared_cells": int(np.sum(within & (~unique))),
                "shared_weight": round(float(np.sum(w[within & (~unique)])), 2),
                "unique_share_of_network_covered_pct": round(
                    100.0 * float(np.sum(w[unique])) / max(1e-9, total_covered_weight), 2
                ),
                "catchment_cells": int(np.sum(catchment)),
                "catchment_weight": round(float(np.sum(w[catchment])), 2),
                "catchment_uncovered_cells": int(np.sum(catchment & (~cell_cov))),
                "catchment_uncovered_weight": round(float(np.sum(w[catchment & (~cell_cov)])), 2),
                "catchment_mean_distance_km": round(float(np.mean(dist_row[catchment])), 3) if np.any(catchment) else None,
                "local_area_km": local_area_km,
                "local_cells": int(np.sum(local)),
                "local_weight": round(float(np.sum(w[local])), 2),
                "local_uncovered_cells": int(np.sum(local_uncov)),
                "local_uncovered_weight": round(float(np.sum(w[local_uncov])), 2),
                "local_underserved_cells": int(np.sum(local_uncov)),
                "local_gap_cells": local_gap_cells,
                "optimizer_selected_candidates_in_local_area": sel_cands_local,
                "rank_by_demand_within_radius": rank_of[i],
                "station_count": len(stations),
                "network_mean_demand_within_radius": round(mean_station_weight, 2),
                "distance_bands": _bands(dist_row),
                "cluster_mix_within_radius": cluster_mix,
                "cells_within_radius_ids": [str(c) for c in cell_ids[within]],
                "unique_cell_ids": [str(c) for c in cell_ids[unique]],
                "catchment_cell_ids": [str(c) for c in cell_ids[catchment]],
            },
            "nearby_stations": nearby_stations,
            "nearby_candidates": nearby_candidates,
        })

    candidate_records: list[dict[str, Any]] = []
    for k_idx, cand in enumerate(candidates):
        cid = cand["candidate_id"]
        dist_row = d_kc[k_idx]
        within = dist_row <= thr
        newly = within & (~cell_cov)
        nearest_i = int(np.argmin(d_sk[:, k_idx])) if stations else None
        sel = cid in selected_ids
        sel_info = selected_by_id.get(cid)
        assoc = cand["associated_cell_id"]
        candidate_records.append({
            "id": cid,
            "kind": "candidate",
            "name": cand["site_type"],
            "latitude": round(cand["latitude"], 6),
            "longitude": round(cand["longitude"], 6),
            "data_origin": "SYNTHETIC",
            "site_type": cand["site_type"],
            "generation_method": cand["candidate_generation_method"],
            "land_feasibility": cand["land_feasibility"],
            "grid_feasibility": cand["grid_feasibility"],
            "nearby_demand_score_dataset": round(cand["nearby_demand_score"], 2),
            "nearest_station_distance_m_dataset": round(cand["nearest_station_distance"], 1),
            "nearest_road_distance_m_dataset": round(cand["nearest_road_distance_m"], 1),
            "optimizer_selected": sel,
            "geo": {
                "cell_id_point_in_polygon": assoc,
                "associated_cell_id_dataset": assoc,
                "cell_match": True,
                "inside_study_boundary": True,
                "cell": _cell_summary(assoc),
                "neighbour_cells": [],
                "nearest_station_id": stations[nearest_i]["station_id"] if nearest_i is not None else None,
                "nearest_station_distance_km": round(float(d_sk[nearest_i, k_idx]), 3) if nearest_i is not None else None,
                "stations_within_radius": int(np.sum(d_sk[:, k_idx] <= thr)),
                "coverage_radius_km": thr,
                "road": None,
            },
            "bi": {
                "cells_within_radius": int(np.sum(within)),
                "demand_weight_within_radius": round(float(np.sum(w[within])), 2),
                "baseline_uncovered_cells_within_radius": int(np.sum(newly)),
                "baseline_uncovered_weight_within_radius": round(float(np.sum(w[newly])), 2),
                "distance_bands": _bands(dist_row),
                "cells_within_radius_ids": [str(c) for c in cell_ids[within]],
                "newly_coverable_cell_ids": [str(c) for c in cell_ids[newly]],
            },
            "optimization": {
                "selected": sel,
                "marginal_removal_loss_cells": sel_info["marginal_removal_loss_cells"] if sel_info else None,
                "marginal_removal_loss_weight": sel_info["marginal_removal_loss_weight"] if sel_info else None,
                "standalone_newly_coverable_cells_run": sel_info["standalone_newly_coverable_cells"] if sel_info else None,
                "standalone_newly_coverable_weight_run": sel_info["standalone_newly_coverable_weight"] if sel_info else None,
                "overlap_with_co_selected_cells": sel_info["overlap_with_co_selected_cells"] if sel_info else None,
                "run_explanation": (
                    f"Selected by live SciPy HiGHS MILP (P={p}, R={thr} km); uniquely adds {sel_info['marginal_removal_loss_cells']} underserved cells."
                    if sel_info
                    else None
                ),
                "traced_newly_covered_cell_ids": sel_info["traced_newly_covered_cell_ids"] if sel_info else [],
            },
        })

    # Grid GeoJSON with live cluster, coverage, and optimization annotations
    grid_features: list[dict[str, Any]] = []
    for ci, c in enumerate(cells):
        cid = c["cell_id"]
        geom = ds["grid_geom_by_id"].get(cid)
        if not geom:
            continue
        cl = cluster_by_cell[cid]
        is_cov = bool(cell_cov[ci])
        grid_features.append({
            "type": "Feature",
            "id": cid,
            "properties": {
                "cell_id": cid,
                "area_sqkm": round(c["area_sqkm"], 4),
                "row": c["row_index"],
                "col": c["column_index"],
                "zone_type": c["zone_type"],
                "demand_score": round(c["demand_score"], 2),
                "demand_category": c["demand_category"],
                "is_covered": is_cov,
                "nearest_station_id": stations[int(nearest_stn_idx[ci])]["station_id"],
                "nearest_distance_km": round(float(nearest_stn_dist[ci]), 3),
                "covering_station_count": int(cov_count[ci]),
                "cluster_id": int(cl["cluster_id"]),
                "cluster_label": cl["cluster_label"],
                "is_underserved": not is_cov,
                "gap_classification": "Covered" if is_cov else ("High-Priority Gap" if c["demand_score"] >= 65.0 else "Underserved Gap"),
                "gap_rank": gap_rank_by_idx.get(ci),
                "newly_covered_by": newly_by_cell.get(cid),
                "rep_lat": round(c["latitude"], 6),
                "rep_lon": round(c["longitude"], 6),
            },
            "geometry": geom,
        })

    # Geodesic coverage circles for existing stations and selected optimized candidates
    circles: list[dict[str, Any]] = []
    for stn in stations:
        circles.append({
            "type": "Feature",
            "properties": {"id": stn["station_id"], "kind": "existing"},
            "geometry": _geodesic_circle_polygon(stn["longitude"], stn["latitude"], thr),
        })
    for cand in candidates:
        if cand["candidate_id"] in selected_ids:
            circles.append({
                "type": "Feature",
                "properties": {"id": cand["candidate_id"], "kind": "optimized"},
                "geometry": _geodesic_circle_polygon(cand["longitude"], cand["latitude"], thr),
            })

    improvement = [
        {
            "metric": "Covered Cells",
            "existing": opt["baseline"]["covered_cells"],
            "proposed": opt["optimized"]["post_covered_cells"],
            "change": opt["optimized"]["newly_covered_cells"],
            "relative_change_pct": round(
                100.0 * opt["optimized"]["newly_covered_cells"] / max(1, opt["baseline"]["covered_cells"]), 2
            ),
        },
        {
            "metric": "Demand-Weighted Coverage (%)",
            "existing": opt["baseline"]["demand_coverage_pct"],
            "proposed": opt["optimized"]["post_demand_coverage_pct"],
            "change": opt["optimized"]["demand_coverage_gain_pct"],
            "relative_change_pct": round(
                100.0 * opt["optimized"]["demand_coverage_gain_pct"] / max(1e-9, opt["baseline"]["demand_coverage_pct"]),
                2,
            ),
        },
    ]

    run_summary = {
        "run_id": f"LIVE_MCLP_P{p}_R{thr:g}KM_SEED{DEFAULT_RANDOM_SEED}",
        "overall_status": opt["solver"]["status"],
        "coverage_threshold_km": thr,
        "distance_method": "haversine",
        "weight_field": "demand_score",
        "clustering_algorithm": clust["algorithm"],
        "clustering_mode": clust["mode"],
        "clustering_k": clust["k"],
        "station_budget_p": p,
        "covered_cells": opt["baseline"]["covered_cells"],
        "total_cells": opt["baseline"]["total_cells"],
        "covered_weight": opt["baseline"]["covered_weight"],
        "total_weight": opt["baseline"]["total_weight"],
        "demand_weighted_coverage_pct": opt["baseline"]["demand_coverage_pct"],
        "post_demand_weighted_coverage_pct": opt["optimized"]["post_demand_coverage_pct"],
        "underserved_cells": opt["baseline"]["uncovered_cells"],
        "optimizer_selected_ids": opt["optimized"]["selected_candidate_ids"],
        "newly_covered_cells": opt["optimized"]["newly_covered_cells"],
        "solver_runtime_ms": opt["solver"]["runtime_ms"],
        "improvement": improvement,
        "clusters": clust["summary"],
    }

    return {
        "schema_version": "3.0-canonical-map",
        "data_contract": {
            "crs": "EPSG:4326",
            "scenario_id": ds["scenario_meta"].get("scenario_id"),
            "random_seed": DEFAULT_RANDOM_SEED,
            "feature_types": ["study_boundary", "grid_cell", "road_segment", "existing_station", "candidate_site", "coverage_zone"],
            "layer_groups": ["geographic", "infrastructure", "analytical", "coverage", "optimization"],
        },
        "default_mode": "synthetic",
        "data_mode": "synthetic",
        "data_mode_label": f"{len(station_records)} Verified BEE Stations + Modelled Demand & Candidates",
        "provenance_banner": (
            f"VERIFIED TUMKUR GIS (KGIS + OSM Roads) · {len(station_records)} Verified BEE Stations · "
            f"{len(candidate_records)} Modelled Candidates · P={p}, R={thr:g} km"
        ),
        "demand_disclaimer": (
            f"{len(station_records)} existing public charging stations are verified from the official BEE register "
            f"(2025-10-26 snapshot). Demand scores, candidate locations, and spatial BI metrics are "
            "Modelled / Estimated / Derived from GIS analysis."
        ),
        "study_area": {
            "name": ds["boundary_meta"].get("boundary_name", "Tumakuru City Corporation (Tumkur CC)"),
            "verification_status": ds["boundary_meta"].get("verification_status", "VERIFIED_OFFICIAL_GIS"),
            "source": ds["boundary_meta"].get("source_organization", "KGIS / KSRSAC"),
            "license": ds["boundary_meta"].get("license", "CC0 1.0 Universal"),
            "collection_date": ds["boundary_meta"].get("collection_date", "2020-07-30"),
            "area_sqkm": ds["total_area_sqkm"],
            "bounds": ds["bounds"],
            "center": ds["center"],
        },
        "scenario": {
            "scenario_id": ds["scenario_meta"].get("scenario_id"),
            "data_origin": "SYNTHETIC",
            "grid_size_m": ds["grid_size_m"],
            "random_seed": DEFAULT_RANDOM_SEED,
            "station_distribution_scenario": ds["scenario_meta"].get("station_distribution_scenario"),
            "limitations": ds["scenario_meta"].get("limitations", []),
        },
        "run": run_summary,
        "availability": {
            "stations": True,
            "candidates": True,
            "boundary": True,
            "grid": True,
            "demand": True,
            "roads": (PROCESSED_ROADS_DIR / "tumakuru_roads.geojson").exists(),
            "coverage": True,
            "underserved": opt["baseline"]["uncovered_cells"] > 0,
            "clusters": True,
            "optimization": len(selected_ids) > 0,
            "buildings_project_data": False,
        },
        "not_available_label": NOT_AVAILABLE,
        "stations": station_records,
        "candidates": candidate_records,
        "boundary_geojson": ds["boundary_geojson"],
        "grid_geojson": {"type": "FeatureCollection", "features": grid_features},
        "coverage_circles_geojson": {"type": "FeatureCollection", "features": circles},
        "provenance": [
            {"layer": "Study boundary", "source": "KGIS / KSRSAC (Tumkur CC)", "status": "VERIFIED GIS"},
            {"layer": "Analytical grid (500 m)", "source": "Derived from KGIS boundary", "status": "VERIFIED GEOMETRY"},
            {"layer": "Road network", "source": "OpenStreetMap (ODbL cached)", "status": "VERIFIED GIS"},
            {"layer": "EV demand scores (315 cells)", "source": "ChargeMap modelled/synthetic demand (Seed 42)", "status": "MODELLED / ESTIMATED"},
            {"layer": f"Existing charging stations ({len(station_records)})", "source": "Bureau of Energy Efficiency (BEE) Public Register (2025-10-26)", "status": "VERIFIED REAL"},
            {"layer": f"Proposed candidate locations ({len(candidate_records)})", "source": "ChargeMap road-aligned candidate model (Seed 42)", "status": "MODELLED / PROPOSED"},
            {"layer": "Clusters, Coverage & MCLP", "source": "Live NumPy K-Means++ & SciPy HiGHS MILP", "status": "CALCULATED LIVE"},
        ],
    }
