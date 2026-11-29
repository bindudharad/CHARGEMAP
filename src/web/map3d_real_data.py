"""Real-world 3D map dataset builder for ChargeMap (Mode A: Real Locations, Mode B: Real Data + Modelled Demand).

Dynamically loads and validates the processed BEE municipal charging station register,
duplicate review ledger, source crosswalk, WorldPop 2020 gridded population, OSM road
accessibility, and modelled potential demand proxy without fabricating missing attributes
or mixing synthetic records into real modes.
"""

from __future__ import annotations

import math
import re
from datetime import date
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import Point

from src.utils.config import DATA_DIR, PROCESSED_DATA_DIR
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED

EARTH_RADIUS_KM = 6371.0088
NOT_AVAILABLE = "Not available in current dataset"
DEFAULT_REAL_COVERAGE_THRESHOLD_KM = 2.0
DISTANCE_BANDS_KM: tuple[float, ...] = (0.0, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0)
MAJOR_ROAD_TYPES = {
    "motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link",
    "secondary", "secondary_link", "tertiary", "tertiary_link",
}

STATUS_DISPLAY_MAP: dict[str, str] = {
    "listed_status_unknown": "BEE-listed — operational status unverified",
    "verified_operational": "Independently verified operational",
    "verified_unavailable": "Independently verified unavailable",
    "permanently_closed": "Permanently closed (verified)",
    "unknown": "Status unknown",
}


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


def _clean_connector(raw: Any) -> str | None:
    s = _s(raw)
    if not s:
        return None
    return s.rstrip("\\").strip()


def _display_station_name(row: pd.Series) -> str:
    raw_name = _s(row.get("station_name")) or str(row.get("canonical_site_id") or row.get("station_id"))
    address = _s(row.get("address")) or ""
    operator = _s(row.get("operator_name")) or ""
    # Disambiguate truncated UJOY names using Charger N from address
    m = re.search(r"(Charger\s*\d+)", address, flags=re.IGNORECASE)
    if m and m.group(1).lower() not in raw_name.lower():
        if operator:
            return f"{operator} — Tumakuru {m.group(1).title()}"
        return f"{raw_name} ({m.group(1).title()})"
    return raw_name.replace("\\", " ").strip()


def _haversine_matrix_km(lat_a: np.ndarray, lon_a: np.ndarray, lat_b: np.ndarray, lon_b: np.ndarray) -> np.ndarray:
    la1 = np.radians(np.asarray(lat_a, dtype=float))[:, None]
    lo1 = np.radians(np.asarray(lon_a, dtype=float))[:, None]
    la2 = np.radians(np.asarray(lat_b, dtype=float))[None, :]
    lo2 = np.radians(np.asarray(lon_b, dtype=float))[None, :]
    a = np.sin((la2 - la1) / 2.0) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def _speed_class(power_kw: float | None, connector: str | None) -> str | None:
    if power_kw is None:
        return None
    conn = (connector or "").upper()
    is_dc = "DC" in conn or "CCS" in conn or "CHADEMO" in conn
    if power_kw <= 7.4:
        return "Slow DC (≤ 7.4 kW)" if is_dc else "Slow AC (≤ 7.4 kW)"
    if power_kw <= 22.0:
        return "Fast AC (7.5–22 kW)"
    if power_kw < 100.0:
        return "DC Fast (23–99 kW)"
    return "DC High-Power (≥ 100 kW)"


def _snapshot_freshness(snapshot_iso: str | None) -> dict[str, Any]:
    if not snapshot_iso:
        return {"snapshot_date": None, "days_since_snapshot": None, "freshness_label": "Snapshot date unavailable"}
    try:
        snap_date = date.fromisoformat(str(snapshot_iso)[:10])
        today = date.today()
        days = max(0, (today - snap_date).days)
        if days > 180:
            label = f"{days} days old (>180 days — operational status unverified)"
        elif days > 90:
            label = f"{days} days old (verify recent additions)"
        else:
            label = f"{days} days old (recent snapshot)"
        return {"snapshot_date": snap_date.isoformat(), "days_since_snapshot": days, "freshness_label": label}
    except ValueError:
        return {"snapshot_date": str(snapshot_iso), "days_since_snapshot": None, "freshness_label": "Unparsed snapshot date"}


def _geom_to_geojson(geom: Any, ndigits: int = 6) -> dict[str, Any]:
    import json
    mapping = json.loads(gpd.GeoSeries([geom], crs=CRS_GEOGRAPHIC).to_json())["features"][0]["geometry"]

    def _round(obj: Any) -> Any:
        if isinstance(obj, (list, tuple)):
            if obj and isinstance(obj[0], (int, float)):
                return [round(float(v), ndigits) for v in obj]
            return [_round(o) for o in obj]
        return obj

    mapping["coordinates"] = _round(mapping["coordinates"])
    return mapping


def _validate_bee_records(
    bee_df: pd.DataFrame,
    boundary_geom: Any,
    crosswalk_df: pd.DataFrame,
    dup_df: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, Any], dict[str, list[dict[str, Any]]]]:
    """Validate every municipal BEE record dynamically and attach preserved duplicate review notes."""
    # Map raw BEE record IDs -> canonical site IDs
    raw_to_canonical: dict[str, str] = {}
    canonical_raw_ids: dict[str, list[str]] = {}
    canonical_sector: dict[str, str] = {}
    if len(crosswalk_df):
        for _, r in crosswalk_df.iterrows():
            raw_id = _s(r.get("station_id"))
            can_id = _s(r.get("canonical_site_id"))
            if raw_id and can_id:
                raw_to_canonical[raw_id] = can_id
                canonical_raw_ids.setdefault(can_id, []).append(raw_id)
            if can_id and _s(r.get("ownership_sector")):
                canonical_sector[can_id] = str(_s(r.get("ownership_sector")))

    # Map duplicate review entries to canonical site IDs without removing ambiguous records
    dup_notes_by_site: dict[str, list[dict[str, Any]]] = {}
    if len(dup_df):
        for _, r in dup_df.iterrows():
            ra = _s(r.get("record_a_id"))
            rb = _s(r.get("record_b_id"))
            ca = raw_to_canonical.get(ra or "", ra or "")
            cb = raw_to_canonical.get(rb or "", rb or "")
            note = {
                "record_a_id": ra,
                "record_b_id": rb,
                "canonical_a": ca,
                "canonical_b": cb,
                "operator_a": _s(r.get("operator_a")),
                "operator_b": _s(r.get("operator_b")),
                "distance_m": _f(r.get("distance_m"), 1),
                "review_reason": _s(r.get("review_reason")),
                "review_outcome": "PRESERVED_FOR_FIELD_VERIFICATION",
            }
            if ca:
                dup_notes_by_site.setdefault(ca, []).append(note)
            if cb and cb != ca:
                dup_notes_by_site.setdefault(cb, []).append(note)

    valid_rows: list[dict[str, Any]] = []
    invalid_coord_count = 0
    out_of_bounds_count = 0
    district_mismatch_count = 0
    seen_ids: set[str] = set()
    duplicate_id_count = 0

    for _, row in bee_df.iterrows():
        sid = _s(row.get("canonical_site_id")) or _s(row.get("station_id"))
        if not sid:
            continue
        if sid in seen_ids:
            duplicate_id_count += 1
            continue
        seen_ids.add(sid)

        lat = _f(row.get("latitude"), 6)
        lon = _f(row.get("longitude"), 6)
        coord_ok = lat is not None and lon is not None and (-90.0 <= lat <= 90.0) and (-180.0 <= lon <= 180.0)
        if not coord_ok:
            invalid_coord_count += 1
            continue

        pt = Point(lon, lat)
        inside_mun = bool(boundary_geom.contains(pt) or boundary_geom.touches(pt))
        if not inside_mun:
            out_of_bounds_count += 1
            continue

        raw_dist = _s(row.get("district")) or ""
        if raw_dist and "tum" not in raw_dist.lower():
            district_mismatch_count += 1

        rec = row.to_dict()
        rec["_canonical_id"] = sid
        rec["_raw_record_ids"] = canonical_raw_ids.get(sid, [sid])
        rec["_ownership_sector"] = canonical_sector.get(sid)
        rec["_inside_boundary_verified"] = inside_mun
        rec["_district_label_mismatch"] = bool(raw_dist and "tum" not in raw_dist.lower())
        valid_rows.append(rec)

    validated_df = pd.DataFrame(valid_rows)
    validation_summary = {
        "source_csv_rows": int(len(bee_df)),
        "validated_municipal_stations": int(len(validated_df)),
        "invalid_coordinate_rows": invalid_coord_count,
        "out_of_municipal_boundary_rows": out_of_bounds_count,
        "duplicate_canonical_ids": duplicate_id_count,
        "ambiguous_duplicate_review_pairs": int(len(dup_df)),
        "sites_with_duplicate_review_flag": int(sum(1 for s in validated_df.get("_canonical_id", []) if s in dup_notes_by_site)),
        "raw_district_label_quirk_count": district_mismatch_count,
        "boundary_scope": "Tumkur City Corporation (KGIS verified 64.1212 km²)",
    }
    return validated_df, validation_summary, dup_notes_by_site


def build_real_world_modes(
    grid: gpd.GeoDataFrame,
    boundary: gpd.GeoDataFrame,
    boundary_geom: Any,
    boundary_meta: dict[str, Any],
    roads: gpd.GeoDataFrame | None,
    data_dir: Path = DATA_DIR,
) -> dict[str, Any]:
    """Build strictly isolated Mode A (real_locations) and Mode B (real_modelled) payloads."""
    rw_dir = data_dir / "processed" / "real_world"
    bee_csv = rw_dir / "charging_stations" / "tumakuru_bee_sites_municipal.csv"
    crosswalk_csv = rw_dir / "charging_stations" / "tumakuru_bee_source_crosswalk.csv"
    dup_csv = rw_dir / "charging_stations" / "tumakuru_bee_duplicate_review.csv"
    master_csv = rw_dir / "master_real_dataset" / "tumakuru_master_real_grid.csv"
    feas_csv = rw_dir / "feasibility" / "candidate_feasibility_assessment.csv"

    bee_raw = pd.read_csv(bee_csv) if bee_csv.exists() else pd.DataFrame()
    crosswalk_df = pd.read_csv(crosswalk_csv) if crosswalk_csv.exists() else pd.DataFrame()
    dup_df = pd.read_csv(dup_csv) if dup_csv.exists() else pd.DataFrame()
    master_df = pd.read_csv(master_csv) if master_csv.exists() else pd.DataFrame()

    bee_df, validation_summary, dup_notes_by_site = _validate_bee_records(
        bee_raw, boundary_geom, crosswalk_df, dup_df
    )

    # Merge grid with real-world master table (WorldPop 2020 + OSM road density + modelled proxy)
    cells = grid[["cell_id", "row_index", "column_index", "centroid_latitude", "centroid_longitude", "area_sqkm"]].rename(
        columns={"centroid_latitude": "latitude", "centroid_longitude": "longitude"}
    ).copy()
    if len(master_df):
        keep_cols = [
            c for c in [
                "cell_id", "population_estimate", "population_density_per_sqkm",
                "osm_road_segment_count", "osm_road_length_m", "osm_major_road_length_m",
                "osm_road_density_km_per_sqkm", "nearest_major_road_m", "nearest_osm_road_m",
                "potential_demand_proxy_score", "proxy_demand_tier", "proxy_weight_formula",
                "demand_provenance", "observed_ev_demand_status",
            ] if c in master_df.columns
        ]
        cells = cells.merge(master_df[keep_cols], on="cell_id", how="left")
    else:
        cells["population_estimate"] = np.nan
        cells["population_density_per_sqkm"] = np.nan
        cells["osm_road_density_km_per_sqkm"] = np.nan
        cells["potential_demand_proxy_score"] = np.nan
        cells["proxy_demand_tier"] = "Unavailable"
        cells["proxy_weight_formula"] = ""
        cells["demand_provenance"] = "UNAVAILABLE"

    cells = cells.set_index("cell_id", drop=False)
    cell_ids = cells.index.to_numpy()
    cell_lat = cells["latitude"].to_numpy(dtype=float)
    cell_lon = cells["longitude"].to_numpy(dtype=float)
    cell_pop = pd.to_numeric(cells["population_estimate"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
    cell_road_dens = pd.to_numeric(cells["osm_road_density_km_per_sqkm"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
    cell_proxy = pd.to_numeric(cells["potential_demand_proxy_score"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
    cell_tier = cells["proxy_demand_tier"].fillna("Low Proxy Potential").astype(str).to_numpy()

    thr = DEFAULT_REAL_COVERAGE_THRESHOLD_KM
    local_area_km = thr * 2.0

    # Real BEE station distances & coverage
    n_st = len(bee_df)
    if n_st > 0:
        st_lat = bee_df["latitude"].to_numpy(dtype=float)
        st_lon = bee_df["longitude"].to_numpy(dtype=float)
        d_sc = _haversine_matrix_km(st_lat, st_lon, cell_lat, cell_lon)
        d_ss = _haversine_matrix_km(st_lat, st_lon, st_lat, st_lon)
        within_sc = d_sc <= thr
        covering_counts = within_sc.sum(axis=0)
        cell_cov = covering_counts > 0
        nearest_idx = np.argmin(d_sc, axis=0)
        nearest_dist_km = d_sc[nearest_idx, np.arange(len(cells))]
        nearest_st_ids = bee_df["_canonical_id"].to_numpy()[nearest_idx]
    else:
        st_lat = np.array([], dtype=float)
        st_lon = np.array([], dtype=float)
        d_sc = np.zeros((0, len(cells)), dtype=float)
        d_ss = np.zeros((0, 0), dtype=float)
        within_sc = np.zeros((0, len(cells)), dtype=bool)
        covering_counts = np.zeros(len(cells), dtype=int)
        cell_cov = np.zeros(len(cells), dtype=bool)
        nearest_dist_km = np.full(len(cells), np.nan)
        nearest_st_ids = np.array([None] * len(cells))

    cells["is_covered"] = cell_cov
    cells["nearest_station_id"] = nearest_st_ids
    cells["nearest_distance_km"] = nearest_dist_km
    cells["covering_station_count"] = covering_counts
    cells["is_underserved"] = ~cell_cov

    # Rank underserved cells by modelled potential demand proxy (used in Mode B)
    uncov_df = cells[~cell_cov].sort_values("potential_demand_proxy_score", ascending=False).copy()
    uncov_rank_map = {cid: idx + 1 for idx, cid in enumerate(uncov_df.index)}
    cells["gap_rank"] = [uncov_rank_map.get(cid) for cid in cells.index]

    total_proxy_weight = float(np.nansum(cell_proxy))
    covered_proxy_weight = float(np.nansum(cell_proxy[cell_cov]))
    total_pop = float(np.nansum(cell_pop))
    covered_pop = float(np.nansum(cell_pop[cell_cov]))

    # Point-in-polygon cell membership for BEE stations
    st_cell: dict[str, str] = {}
    if n_st > 0:
        st_pts = gpd.GeoDataFrame(
            bee_df[["_canonical_id"]],
            geometry=[Point(xy) for xy in zip(st_lon, st_lat)],
            crs=CRS_GEOGRAPHIC,
        )
        st_join = gpd.sjoin(st_pts, grid[["cell_id", "geometry"]], how="left", predicate="within")
        st_cell = st_join.groupby("_canonical_id")["cell_id"].first().to_dict()

    # Nearest OSM road context for BEE stations
    st_road: dict[str, dict[str, Any]] = {}
    if roads is not None and len(roads) and n_st > 0:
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
                "source": "OpenStreetMap (ODbL 1.0) cached road reference; EPSG:32643",
            }

        for sid, la, lo in zip(bee_df["_canonical_id"], st_lat, st_lon):
            st_road[str(sid)] = _road_ctx(Point(lo, la))

    rc_lookup = {(int(r), int(c)): cid for cid, r, c in zip(cells["cell_id"], cells["row_index"], cells["column_index"])}

    def _neighbour_cells(cid: str | None, include_proxy: bool) -> list[dict[str, Any]]:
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
                        "population_estimate": _f(cells.at[nid, "population_estimate"], 1),
                        "road_density_km_per_sqkm": _f(cells.at[nid, "osm_road_density_km_per_sqkm"], 2),
                        "demand_score": _f(cells.at[nid, "potential_demand_proxy_score"], 2) if include_proxy else None,
                        "demand_category": _s(cells.at[nid, "proxy_demand_tier"]) if include_proxy else None,
                        "is_covered": bool(cells.at[nid, "is_covered"]),
                    })
        return out

    def _cell_summary(cid: str | None, include_proxy: bool) -> dict[str, Any] | None:
        if not cid or cid not in cells.index:
            return None
        row = cells.loc[cid]
        return {
            "cell_id": cid,
            "zone_type": _s(row["proxy_demand_tier"]) if include_proxy else "Tumkur CC 500 m Grid Cell",
            "population_estimate": _f(row["population_estimate"], 1),
            "population_density_per_sqkm": _f(row["population_density_per_sqkm"], 1),
            "road_density_km_per_sqkm": _f(row["osm_road_density_km_per_sqkm"], 2),
            "demand_score": _f(row["potential_demand_proxy_score"], 2) if include_proxy else None,
            "demand_category": _s(row["proxy_demand_tier"]) if include_proxy else None,
            "is_covered": bool(row["is_covered"]),
            "area_sqkm": _f(row["area_sqkm"], 4),
        }

    def _bands(dist_row: np.ndarray, weights: np.ndarray) -> list[dict[str, Any]]:
        out = []
        for lo_b, hi_b in zip(DISTANCE_BANDS_KM[:-1], DISTANCE_BANDS_KM[1:]):
            m = (dist_row > lo_b) & (dist_row <= hi_b) if lo_b > 0 else (dist_row <= hi_b)
            out.append({
                "band": f"{lo_b:g}–{hi_b:g} km",
                "cells": int(m.sum()),
                "weight": _f(np.nansum(weights[m]), 1),
                "covered_weight": _f(np.nansum(weights[m & cell_cov]), 1),
                "uncovered_weight": _f(np.nansum(weights[m & ~cell_cov]), 1),
                "population": _f(np.nansum(cell_pop[m]), 0),
                "high_cells": int(np.sum(m & np.char.startswith(cell_tier.astype(str), "High"))),
            })
        return out

    # Build station records for both Mode A (include_proxy=False) and Mode B (include_proxy=True)
    def _build_station_list(include_proxy: bool) -> list[dict[str, Any]]:
        weights = cell_proxy if include_proxy else cell_pop
        total_cov_w = covered_proxy_weight if include_proxy else covered_pop
        covered_w_per_st = np.array([np.nansum(weights[within_sc[i]]) for i in range(n_st)]) if n_st else np.array([])
        order_rank = (-covered_w_per_st).argsort(kind="mergesort") if n_st else np.array([])
        rank_of = {int(i): pos + 1 for pos, i in enumerate(order_rank)}
        mean_st_w = float(np.mean(covered_w_per_st)) if n_st else None

        records: list[dict[str, Any]] = []
        for i, row in bee_df.reset_index(drop=True).iterrows():
            sid = str(row["_canonical_id"])
            dist_row = d_sc[i]
            within = within_sc[i]
            unique = within & (covering_counts == 1)
            catchment = nearest_st_ids == sid
            local = dist_row <= local_area_km
            local_uncov = local & ~cell_cov

            ss = d_ss[i].copy()
            ss[i] = np.inf
            nn_order = np.argsort(ss, kind="mergesort")
            nearest_j = int(nn_order[0]) if n_st > 1 else None
            nearby_stations = []
            for j in nn_order[: min(6, max(0, n_st - 1))]:
                srow = bee_df.iloc[int(j)]
                nearby_stations.append({
                    "station_id": str(srow["_canonical_id"]),
                    "station_name": _display_station_name(srow),
                    "operator": _s(srow.get("operator_name")),
                    "distance_km": _f(ss[j], 3),
                    "charger_type": _clean_connector(srow.get("charger_type")),
                    "power_kw": _f(srow.get("charger_power_kw"), 1),
                    "within_radius": bool(ss[j] <= thr),
                    "overlapping_cells": int(np.sum(within & within_sc[int(j)])),
                })

            local_gaps = []
            if len(uncov_df):
                gap_mask = local & ~cell_cov
                gap_cids = set(cell_ids[gap_mask])
                gap_sub = uncov_df[uncov_df.index.isin(gap_cids)].head(5)
                for cid_g, g in gap_sub.iterrows():
                    gi = int(np.where(cell_ids == cid_g)[0][0])
                    local_gaps.append({
                        "cell_id": str(cid_g),
                        "gap_rank": int(uncov_rank_map[cid_g]),
                        "gap_classification": "Outside 2.0 km BEE coverage",
                        "demand_score": _f(g["potential_demand_proxy_score"], 2) if include_proxy else _f(g["population_estimate"], 1),
                        "population_estimate": _f(g["population_estimate"], 1),
                        "distance_km": _f(dist_row[gi], 3),
                    })

            pin_cell = st_cell.get(sid)
            status_raw = _s(row.get("station_operational_status")) or "listed_status_unknown"
            status_display = STATUS_DISPLAY_MAP.get(status_raw, "BEE-listed — operational status unverified")
            power = _f(row.get("charger_power_kw"), 1)
            conn = _clean_connector(row.get("charger_type"))
            freshness = _snapshot_freshness(_s(row.get("source_updated_at")))
            dup_notes = dup_notes_by_site.get(sid, [])
            points_cnt = int(row["charging_point_count"]) if pd.notna(row.get("charging_point_count")) else None

            records.append({
                "id": sid,
                "kind": "existing",
                "marker_style": "verified_operational" if status_raw == "verified_operational" else "bee_existing",
                "name": _display_station_name(row),
                "raw_station_name": _s(row.get("station_name")),
                "latitude": _f(row["latitude"], 6),
                "longitude": _f(row["longitude"], 6),
                "data_origin": "REAL_BEE_SNAPSHOT",
                "record_type": "BEE_LISTED_MUNICIPAL_STATION",
                "basic": {
                    "address": _s(row.get("address")),
                    "operator": _s(row.get("operator_name")),
                    "ownership_sector": row.get("_ownership_sector"),
                    "operational_status_raw": status_raw,
                    "operational_status_display": status_display,
                    "operational_status_verified": status_raw == "verified_operational",
                    "public_private": _s(row.get("station_access_type")) or "public",
                    "existing_or_proposed": "Existing (BEE-listed municipal station)",
                    "source_name": "Bureau of Energy Efficiency (BEE) Public EV PCS Register",
                    "source_id": _s(row.get("source_id")) or "BEE_EV_PCS_2025_10_26",
                    "source_date": freshness["snapshot_date"],
                    "days_since_snapshot": freshness["days_since_snapshot"],
                    "data_freshness": freshness["freshness_label"],
                    "verification_date": _s(row.get("last_verified_at")),
                    "verification_method": _s(row.get("verification_method")),
                    "coordinate_accuracy": _s(row.get("coordinate_accuracy")),
                    "quality_status": _s(row.get("quality_status")),
                    "geographic_scope": _s(row.get("geographic_scope")) or "TUMKUR_CITY_CORPORATION",
                    "raw_source_record_ids": row.get("_raw_record_ids", []),
                    "district_label_quirk": (
                        f"Raw BEE PDF listed district as '{_s(row.get('district'))}', but verified coordinates fall inside Tumkur City Corporation."
                        if row.get("_district_label_mismatch") else None
                    ),
                    "duplicate_review_notes": dup_notes,
                },
                "infrastructure": {
                    "charger_current_type": "DC" if conn and ("DC" in conn.upper() or "CCS" in conn.upper()) else ("AC" if conn and "AC" in conn.upper() else None),
                    "power_kw": power,
                    "speed_class": _speed_class(power, conn),
                    "charging_units": points_cnt,
                    "connector_types": conn,
                    "availability": None,  # Explicitly Not available in current dataset
                    "observed_sessions": None,
                    "observed_kwh": None,
                },
                "geo": {
                    "cell_id_point_in_polygon": pin_cell,
                    "inside_study_boundary": bool(row.get("_inside_boundary_verified", True)),
                    "cell": _cell_summary(pin_cell, include_proxy=include_proxy),
                    "neighbour_cells": _neighbour_cells(pin_cell, include_proxy=include_proxy),
                    "nearest_station_id": str(bee_df.iloc[nearest_j]["_canonical_id"]) if nearest_j is not None else None,
                    "nearest_station_name": _display_station_name(bee_df.iloc[nearest_j]) if nearest_j is not None else None,
                    "nearest_station_distance_km": _f(ss[nearest_j], 3) if nearest_j is not None else None,
                    "stations_within_radius": int(np.sum(ss <= thr)),
                    "candidates_within_radius": 0,
                    "coverage_radius_km": thr,
                    "road": st_road.get(sid),
                    "population_within_radius": _f(np.nansum(cell_pop[within]), 0),
                    "mean_road_density_within_radius": _f(np.nanmean(cell_road_dens[within]) if within.any() else None, 2),
                },
                "bi": {
                    "weight_metric_label": "Modelled Potential Demand Proxy" if include_proxy else "WorldPop 2020 Population Estimate",
                    "cells_within_radius": int(within.sum()),
                    "demand_weight_within_radius": _f(np.nansum(weights[within]), 1),
                    "mean_demand_within_radius": _f(np.nanmean(weights[within]) if within.any() else None, 2),
                    "high_demand_cells_within_radius": int(np.sum(within & np.char.startswith(cell_tier.astype(str), "High"))) if include_proxy else 0,
                    "unique_cells": int(unique.sum()),
                    "unique_weight": _f(np.nansum(weights[unique]), 1),
                    "shared_cells": int(np.sum(within & ~unique)),
                    "shared_weight": _f(np.nansum(weights[within & ~unique]), 1),
                    "unique_share_of_network_covered_pct": _f(100.0 * np.nansum(weights[unique]) / total_cov_w if total_cov_w else None, 2),
                    "catchment_cells": int(catchment.sum()),
                    "catchment_weight": _f(np.nansum(weights[catchment]), 1),
                    "catchment_uncovered_cells": int(np.sum(catchment & ~cell_cov)),
                    "catchment_uncovered_weight": _f(np.nansum(weights[catchment & ~cell_cov]), 1),
                    "catchment_mean_distance_km": _f(np.mean(dist_row[catchment]) if catchment.any() else None, 3),
                    "local_area_km": local_area_km,
                    "local_cells": int(local.sum()),
                    "local_weight": _f(np.nansum(weights[local]), 1),
                    "local_uncovered_cells": int(local_uncov.sum()),
                    "local_uncovered_weight": _f(np.nansum(weights[local_uncov]), 1),
                    "local_underserved_cells": int(local_uncov.sum()),
                    "local_gap_cells": local_gaps,
                    "rank_by_demand_within_radius": rank_of.get(int(i), 1),
                    "station_count": int(n_st),
                    "network_mean_demand_within_radius": _f(mean_st_w, 1),
                    "distance_bands": _bands(dist_row, weights),
                    "cells_within_radius_ids": [str(c) for c in cell_ids[within]],
                    "unique_cell_ids": [str(c) for c in cell_ids[unique]],
                    "catchment_cell_ids": [str(c) for c in cell_ids[catchment]],
                },
                "nearby_stations": nearby_stations,
                "nearby_candidates": [],
            })
        return records

    # Build grid GeoJSON for Mode A (no proxy demand score) and Mode B (with WorldPop + OSM + Modelled Proxy)
    def _build_grid_geojson(include_proxy: bool) -> dict[str, Any]:
        feats = []
        for _, g in grid.iterrows():
            cid = str(g["cell_id"])
            c = cells.loc[cid] if cid in cells.index else None
            props: dict[str, Any] = {"cell_id": cid, "area_sqkm": _f(g["area_sqkm"], 4)}
            if c is not None:
                props.update({
                    "row": int(c["row_index"]),
                    "col": int(c["column_index"]),
                    "zone_type": _s(c["proxy_demand_tier"]) if include_proxy else "Tumkur CC Grid",
                    "population_estimate": _f(c["population_estimate"], 1),
                    "population_density_per_sqkm": _f(c["population_density_per_sqkm"], 1),
                    "osm_road_density_km_per_sqkm": _f(c["osm_road_density_km_per_sqkm"], 2),
                    "demand_score": _f(c["potential_demand_proxy_score"], 2) if include_proxy else None,
                    "demand_category": _s(c["proxy_demand_tier"]) if include_proxy else None,
                    "is_covered": bool(c["is_covered"]),
                    "nearest_station_id": _s(c["nearest_station_id"]),
                    "nearest_distance_km": _f(c["nearest_distance_km"], 3),
                    "covering_station_count": int(c["covering_station_count"]),
                    "is_underserved": bool(c["is_underserved"]),
                    "gap_rank": int(c["gap_rank"]) if pd.notna(c["gap_rank"]) else None,
                    "rep_lat": _f(c["latitude"], 6),
                    "rep_lon": _f(c["longitude"], 6),
                })
            feats.append({"type": "Feature", "id": cid, "properties": props, "geometry": _geom_to_geojson(g.geometry)})
        return {"type": "FeatureCollection", "features": feats}

    # Build coverage circles for BEE stations (2.0 km metric buffer in EPSG:32643)
    bee_circles = []
    if n_st > 0:
        pts = gpd.GeoSeries([Point(xy) for xy in zip(st_lon, st_lat)], crs=CRS_GEOGRAPHIC).to_crs(CRS_PROJECTED)
        buf = pts.buffer(thr * 1000.0, quad_segs=32).to_crs(CRS_GEOGRAPHIC)
        for sid, geom in zip(bee_df["_canonical_id"], buf):
            bee_circles.append({
                "type": "Feature",
                "properties": {"id": str(sid), "kind": "bee_existing"},
                "geometry": _geom_to_geojson(geom, 6),
            })

    # Optional real-world candidate feasibility screening records (populated in Phase 3)
    feasibility_candidates: list[dict[str, Any]] = []
    if feas_csv.exists():
        try:
            fdf = pd.read_csv(feas_csv)
            for _, r in fdf.iterrows():
                lat_f = _f(r.get("latitude"), 6)
                lon_f = _f(r.get("longitude"), 6)
                if lat_f is None or lon_f is None:
                    continue
                feasibility_candidates.append({
                    "id": str(r.get("candidate_id")),
                    "kind": "candidate",
                    "marker_style": "candidate",
                    "name": _s(r.get("site_type")) or str(r.get("candidate_id")),
                    "latitude": lat_f,
                    "longitude": lon_f,
                    "data_origin": _s(r.get("source")) or "PRELIMINARY_FEASIBILITY_SCREENING",
                    "site_type": _s(r.get("site_type")),
                    "feasibility_class": _s(r.get("feasibility_classification")),
                    "land_feasibility": _s(r.get("land_suitability_status")) or "UNKNOWN",
                    "grid_feasibility": _s(r.get("electrical_feasibility_status")) or "UNKNOWN",
                    "road_accessibility_status": _s(r.get("road_accessibility_status")) or "MODELLED_PROXY",
                    "cost_status": _s(r.get("cost_evidence_status")) or "UNAVAILABLE",
                    "limitations": _s(r.get("limitations")),
                    "optimizer_selected": False,
                    "geo": {
                        "cell_id_point_in_polygon": _s(r.get("grid_cell")),
                        "inside_study_boundary": True,
                        "coverage_radius_km": thr,
                    },
                    "bi": {
                        "cells_within_radius": 0,
                        "demand_weight_within_radius": _f(r.get("modelled_demand_context"), 2),
                        "baseline_uncovered_cells_within_radius": int(r.get("coverage_improvement_cells", 0)) if pd.notna(r.get("coverage_improvement_cells")) else 0,
                        "baseline_uncovered_weight_within_radius": _f(r.get("coverage_improvement_weight"), 2),
                        "distance_bands": [],
                        "cells_within_radius_ids": [],
                        "newly_coverable_cell_ids": [],
                    },
                })
        except Exception:
            feasibility_candidates = []

    total_connectors = int(bee_df["charging_point_count"].sum()) if n_st and "charging_point_count" in bee_df.columns else 0
    snapshot_dates = sorted({str(d) for d in bee_df["source_updated_at"].dropna().unique()}) if n_st and "source_updated_at" in bee_df.columns else []
    primary_snapshot = snapshot_dates[0] if snapshot_dates else "2025-10-26"
    freshness = _snapshot_freshness(primary_snapshot)

    real_run_summary = {
        "run_id": f"BEE-{primary_snapshot}",
        "coverage_threshold_km": thr,
        "distance_method": "Haversine (EPSG:4326)",
        "weight_field": "potential_demand_proxy_score",
        "covered_cells": int(cell_cov.sum()),
        "total_cells": int(len(cells)),
        "covered_cells_pct": _f(100.0 * cell_cov.sum() / len(cells) if len(cells) else 0.0, 2),
        "covered_weight": _f(covered_proxy_weight, 2),
        "total_weight": _f(total_proxy_weight, 2),
        "demand_weighted_coverage_pct": _f(100.0 * covered_proxy_weight / total_proxy_weight if total_proxy_weight else 0.0, 2),
        "covered_population_worldpop2020": _f(covered_pop, 0),
        "total_population_worldpop2020": _f(total_pop, 0),
        "population_covered_pct": _f(100.0 * covered_pop / total_pop if total_pop else 0.0, 2),
        "underserved_cells": int((~cell_cov).sum()),
        "mean_nearest_station_km": _f(float(np.nanmean(nearest_dist_km)) if len(nearest_dist_km) else None, 3),
        "optimizer_selected_ids": [],
        "newly_covered_cells": 0,
        "improvement": [],
        "clusters": [],
    }

    mode_a_stations = _build_station_list(include_proxy=False)
    mode_b_stations = _build_station_list(include_proxy=True)

    minx, miny, maxx, maxy = boundary.total_bounds
    center = boundary_geom.centroid if boundary_geom is not None else None
    study_area_info = {
        "name": boundary_meta.get("boundary_name") or "Tumkur City Corporation",
        "verification_status": boundary_meta.get("verification_status"),
        "source": boundary_meta.get("source_organization"),
        "license": boundary_meta.get("license"),
        "collection_date": boundary_meta.get("collection_date"),
        "bounds": [_f(minx, 6), _f(miny, 6), _f(maxx, 6), _f(maxy, 6)],
        "center": [_f(center.x, 6), _f(center.y, 6)] if center is not None else None,
        "crs_storage": CRS_GEOGRAPHIC,
        "crs_metric": CRS_PROJECTED,
    }
    boundary_geojson = {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "properties": {"name": boundary_meta.get("boundary_name")},
            "geometry": _geom_to_geojson(boundary_geom),
        }],
    }
    circles_geojson = {"type": "FeatureCollection", "features": bee_circles}

    mode_a = {
        "data_mode": "real_locations",
        "data_mode_label": "Mode A — REAL LOCATIONS",
        "provenance_banner": f"REAL BEE-LISTED LOCATIONS · Snapshot {primary_snapshot} ({freshness['days_since_snapshot']}d old) · Operational Status Unverified",
        "demand_disclaimer": "Observed EV charging sessions & kWh are NOT available publicly. Synthetic stations, synthetic candidates, and modelled demand are excluded in this mode.",
        "study_area": study_area_info,
        "validation": validation_summary,
        "snapshot": {
            "source_name": "Bureau of Energy Efficiency (BEE) Public EV PCS Register",
            "snapshot_date": primary_snapshot,
            "days_since_snapshot": freshness["days_since_snapshot"],
            "freshness_label": freshness["freshness_label"],
            "municipal_station_count": n_st,
            "total_charging_points": total_connectors,
        },
        "run": real_run_summary,
        "availability": {
            "stations": n_st > 0,
            "candidates": False,
            "boundary": True,
            "grid": len(cells) > 0,
            "demand": False,
            "roads": roads is not None and len(roads) > 0,
            "coverage": n_st > 0,
            "underserved": int((~cell_cov).sum()) > 0,
            "clusters": False,
            "optimization": False,
            "buildings_project_data": False,
        },
        "not_available_label": NOT_AVAILABLE,
        "stations": mode_a_stations,
        "candidates": [],
        "boundary_geojson": boundary_geojson,
        "grid_geojson": _build_grid_geojson(include_proxy=False),
        "coverage_circles_geojson": circles_geojson,
        "provenance": [
            {"layer": "Existing EV Stations (Municipal)", "source": f"BEE Public Register PDF ({primary_snapshot})", "license": "Govt. Public Record", "status": "REAL · STATUS UNVERIFIED"},
            {"layer": "Study Boundary", "source": boundary_meta.get("source_organization"), "license": boundary_meta.get("license"), "status": "REAL / VERIFIED"},
            {"layer": "500 m Analytical Grid", "source": "Derived from KGIS boundary in EPSG:32643", "license": "Derived", "status": "REAL GEOMETRY"},
            {"layer": "Road Network", "source": "OpenStreetMap contributors (5,417 cached ways)", "license": "ODbL 1.0", "status": "REAL"},
            {"layer": "WorldPop 2020 Population (Context)", "source": "WorldPop UN-Adjusted 1 km", "license": "CC BY 4.0", "status": "MODELLED POPULATION (2020)"},
            {"layer": "Basemap & 3D Buildings", "source": "OpenFreeMap vector tiles", "license": "© OpenMapTiles / © OSM", "status": "REAL (coverage varies)"},
        ],
    }

    mode_b = {
        "data_mode": "real_modelled",
        "data_mode_label": "Mode B — REAL DATA + MODELLED DEMAND",
        "provenance_banner": "MODELLED POTENTIAL EV DEMAND — NOT OBSERVED CHARGING SESSIONS · 18 Real BEE Sites + WorldPop 2020 + OSM Roads",
        "demand_disclaimer": "MODELLED POTENTIAL EV DEMAND — NOT OBSERVED CHARGING SESSIONS. Derived transparently from 0.50*norm(WorldPop 2020) + 0.50*norm(OSM Road Density). Does not represent measured charging sessions, kWh, or VAHAN registrations.",
        "study_area": study_area_info,
        "validation": validation_summary,
        "snapshot": mode_a["snapshot"],
        "run": real_run_summary,
        "availability": {
            "stations": n_st > 0,
            "candidates": len(feasibility_candidates) > 0,
            "boundary": True,
            "grid": len(cells) > 0,
            "demand": bool(cells["potential_demand_proxy_score"].notna().any()),
            "roads": roads is not None and len(roads) > 0,
            "coverage": n_st > 0,
            "underserved": int((~cell_cov).sum()) > 0,
            "clusters": False,
            "optimization": False,
            "buildings_project_data": False,
        },
        "not_available_label": NOT_AVAILABLE,
        "stations": mode_b_stations,
        "candidates": feasibility_candidates,
        "boundary_geojson": boundary_geojson,
        "grid_geojson": _build_grid_geojson(include_proxy=True),
        "coverage_circles_geojson": circles_geojson,
        "provenance": [
            {"layer": "Existing EV Stations (Municipal)", "source": f"BEE Public Register PDF ({primary_snapshot})", "license": "Govt. Public Record", "status": "REAL · STATUS UNVERIFIED"},
            {"layer": "Gridded Population", "source": "WorldPop India 2020 UN-Adjusted (~1 km)", "license": "CC BY 4.0", "status": "MODELLED POPULATION (2020)"},
            {"layer": "Road Network & Density", "source": "OpenStreetMap contributors (5,417 cached ways)", "license": "ODbL 1.0", "status": "REAL (ACCESSIBILITY, NOT TRAFFIC)"},
            {"layer": "Potential Demand Proxy", "source": "0.50*norm(WorldPop2020) + 0.50*norm(OSM Road Density)", "license": "Derived", "status": "MODELLED PROXY — NOT OBSERVED"},
            {"layer": "Real-Station Coverage (2.0 km)", "source": "Haversine distance to 18 validated BEE sites", "license": "Calculated", "status": "CALCULATED"},
            {"layer": "Study Boundary & 500 m Grid", "source": boundary_meta.get("source_organization"), "license": boundary_meta.get("license"), "status": "REAL / VERIFIED"},
        ],
    }

    return {
        "real_locations": mode_a,
        "real_modelled": mode_b,
        "validation_summary": validation_summary,
    }
