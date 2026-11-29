"""Real-world candidate-location feasibility assessment framework for ChargeMap.

Strictly separates mathematical coverage optimality (MCLP) from real-world deployment
feasibility. Never converts Unknown/Unavailable criteria into positive scores, never
fabricates land ownership, BESCOM electrical headroom, or construction costs, and never
labels a candidate construction-ready without verified land, utility, and permitting evidence.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import Point

from src.utils.config import DATA_DIR, PROCESSED_DATA_DIR, PROCESSED_ROADS_DIR, SYNTHETIC_DATA_DIR
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED

EVIDENCE_STATUSES: tuple[str, ...] = (
    "Verified",
    "Modelled proxy",
    "Unknown",
    "Unavailable",
    "Not applicable",
)

FEASIBILITY_CLASSES: tuple[str, ...] = (
    "Preliminary geographical screening",
    "Additional information required",
    "Potentially suitable based on available evidence",
    "Constraint identified",
    "Not assessed",
)

MAJOR_ROAD_TYPES = {
    "motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link",
    "secondary", "secondary_link", "tertiary", "tertiary_link",
}
EARTH_RADIUS_KM = 6371.0088


def _haversine_km(lat_a: np.ndarray, lon_a: np.ndarray, lat_b: np.ndarray, lon_b: np.ndarray) -> np.ndarray:
    la1 = np.radians(np.asarray(lat_a, dtype=float))[:, None]
    lo1 = np.radians(np.asarray(lon_a, dtype=float))[:, None]
    la2 = np.radians(np.asarray(lat_b, dtype=float))[None, :]
    lo2 = np.radians(np.asarray(lon_b, dtype=float))[None, :]
    a = np.sin((la2 - la1) / 2.0) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def classify_candidate_feasibility(
    land_status: str,
    electrical_status: str,
    road_status: str,
    land_verified_constraint: bool = False,
    electrical_verified_constraint: bool = False,
    nearest_road_m: float | None = None,
) -> str:
    """
    Assign an honest evidence-based feasibility class.

    Rules:
    - Any verified land or electrical constraint -> 'Constraint identified'.
    - 'Potentially suitable based on available evidence' requires BOTH land AND electrical
      feasibility to be 'Verified' (without constraints) and road access evaluated.
    - Never converts Unknown/Unavailable into a positive suitability class.
    - Never forces a numeric suitability score when key evidence is missing.
    """
    if land_verified_constraint or electrical_verified_constraint:
        return "Constraint identified"
    if land_status == "Verified" and electrical_status == "Verified" and road_status in {"Verified", "Modelled proxy"}:
        return "Potentially suitable based on available evidence"
    if road_status in {"Verified", "Modelled proxy"}:
        if nearest_road_m is not None and nearest_road_m <= 150.0:
            return "Preliminary geographical screening"
        return "Additional information required"
    return "Not assessed"


def build_candidate_feasibility_table(
    candidates_df: pd.DataFrame | None = None,
    data_dir: Path = DATA_DIR,
    coverage_threshold_km: float = 2.0,
    save_output: bool = True,
) -> pd.DataFrame:
    """
    Build an evidence-backed candidate feasibility assessment table joining candidate points
    with real Tumkur CC KGIS grid, WorldPop 2020, OSM roads, and 18-station BEE coverage gaps.
    """
    if candidates_df is None:
        cand_path = SYNTHETIC_DATA_DIR / "candidate_sites.csv"
        candidates_df = pd.read_csv(cand_path)

    rw_dir = data_dir / "processed" / "real_world"
    bee_csv = rw_dir / "charging_stations" / "tumakuru_bee_sites_municipal.csv"
    master_csv = rw_dir / "master_real_dataset" / "tumakuru_master_real_grid.csv"
    grid_path = PROCESSED_DATA_DIR / "grid_cells_500m.geojson"
    roads_path = PROCESSED_ROADS_DIR / "tumakuru_roads.geojson"

    grid_gdf = gpd.read_file(grid_path)
    if grid_gdf.crs is None or grid_gdf.crs.to_string() != CRS_GEOGRAPHIC:
        grid_gdf = grid_gdf.to_crs(CRS_GEOGRAPHIC)
    master_df = pd.read_csv(master_csv) if master_csv.exists() else pd.DataFrame()
    bee_df = pd.read_csv(bee_csv) if bee_csv.exists() else pd.DataFrame()
    roads_gdf = gpd.read_file(roads_path) if roads_path.exists() else None
    if roads_gdf is not None and (roads_gdf.crs is None or roads_gdf.crs.to_string() != CRS_GEOGRAPHIC):
        roads_gdf = roads_gdf.to_crs(CRS_GEOGRAPHIC)

    # Merge grid with real-world master attributes
    cells = grid_gdf[["cell_id", "centroid_latitude", "centroid_longitude", "geometry"]].copy()
    if len(master_df):
        keep = [
            c for c in ["cell_id", "population_estimate", "osm_road_density_km_per_sqkm", "potential_demand_proxy_score", "proxy_demand_tier"]
            if c in master_df.columns
        ]
        cells = cells.merge(master_df[keep], on="cell_id", how="left")
    else:
        cells["population_estimate"] = np.nan
        cells["osm_road_density_km_per_sqkm"] = np.nan
        cells["potential_demand_proxy_score"] = np.nan
        cells["proxy_demand_tier"] = "Unavailable"
    cells_idx = cells.set_index("cell_id", drop=False)

    # Compute baseline coverage from real BEE municipal stations (2.0 km)
    c_lat = cells["centroid_latitude"].to_numpy(dtype=float)
    c_lon = cells["centroid_longitude"].to_numpy(dtype=float)
    c_proxy = pd.to_numeric(cells["potential_demand_proxy_score"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
    c_pop = pd.to_numeric(cells["population_estimate"], errors="coerce").fillna(0.0).to_numpy(dtype=float)

    if len(bee_df):
        d_sc = _haversine_km(bee_df["latitude"].to_numpy(dtype=float), bee_df["longitude"].to_numpy(dtype=float), c_lat, c_lon)
        baseline_cov = (d_sc <= coverage_threshold_km).any(axis=0)
    else:
        baseline_cov = np.zeros(len(cells), dtype=bool)

    ca_lat = candidates_df["latitude"].to_numpy(dtype=float)
    ca_lon = candidates_df["longitude"].to_numpy(dtype=float)
    d_kc = _haversine_km(ca_lat, ca_lon, c_lat, c_lon)

    # Point-in-polygon cell membership
    ca_pts = gpd.GeoDataFrame(
        candidates_df[["candidate_id"]],
        geometry=[Point(xy) for xy in zip(ca_lon, ca_lat)],
        crs=CRS_GEOGRAPHIC,
    )
    ca_join = gpd.sjoin(ca_pts, grid_gdf[["cell_id", "geometry"]], how="left", predicate="within")
    ca_cell_map = ca_join.groupby("candidate_id")["cell_id"].first().to_dict()

    # Metric OSM road accessibility (EPSG:32643)
    roads_p = roads_gdf.to_crs(CRS_PROJECTED) if roads_gdf is not None and len(roads_gdf) else None
    roads_sindex = roads_p.sindex if roads_p is not None else None
    major_roads_p = roads_p[roads_p["highway_type"].isin(MAJOR_ROAD_TYPES)] if roads_p is not None else None
    major_sindex = major_roads_p.sindex if major_roads_p is not None and len(major_roads_p) else None

    today_iso = date.today().isoformat()
    rows: list[dict[str, Any]] = []
    for k, row in candidates_df.reset_index(drop=True).iterrows():
        cid = str(row["candidate_id"])
        lat = float(row["latitude"])
        lon = float(row["longitude"])
        cell_id = ca_cell_map.get(cid) or str(row.get("associated_cell_id", ""))
        cell_row = cells_idx.loc[cell_id] if cell_id in cells_idx.index else None

        within = d_kc[k] <= coverage_threshold_km
        newly = within & ~baseline_cov
        newly_cells = int(newly.sum())
        newly_weight = round(float(np.nansum(c_proxy[newly])), 2)
        pop_2km = round(float(np.nansum(c_pop[within])), 0)

        # OSM road accessibility assessment (explicitly a geographical proxy, NOT traffic volume)
        nearest_road_m = None
        nearest_road_class = None
        nearest_major_m = None
        road_status = "Unavailable"
        road_evidence = "OSM road layer unavailable."
        if roads_p is not None and roads_sindex is not None:
            pt_p = gpd.GeoSeries([Point(lon, lat)], crs=CRS_GEOGRAPHIC).to_crs(CRS_PROJECTED).iloc[0]
            ridx = int(roads_sindex.nearest(pt_p, return_all=False)[1][0])
            nearest_r = roads_p.iloc[ridx]
            nearest_road_m = round(float(nearest_r.geometry.distance(pt_p)), 1)
            nearest_road_class = str(nearest_r.get("highway_type") or "unclassified")
            if major_roads_p is not None and major_sindex is not None:
                midx = int(major_sindex.nearest(pt_p, return_all=False)[1][0])
                nearest_major_m = round(float(major_roads_p.iloc[midx].geometry.distance(pt_p)), 1)
            road_status = "Modelled proxy"
            road_evidence = (
                f"OSM nearest road: {nearest_road_class} ({nearest_road_m} m); "
                f"nearest major arterial: {nearest_major_m} m. "
                "OSM road geometry is an accessibility proxy, NOT observed traffic volume."
            )

        # Respect any verified override columns if provided in future real parcel/utility datasets
        land_status = str(row.get("land_suitability_status") or "Unknown")
        if land_status not in EVIDENCE_STATUSES:
            land_status = "Unknown"
        land_constraint = bool(row.get("land_verified_constraint", False))
        land_evidence = str(
            row.get("land_suitability_evidence")
            or "No verified municipal parcel boundary, ownership, or land-use clearance loaded. Awaiting Tumkur City Corp / KGIS parcel data."
        )

        elec_status = str(row.get("electrical_feasibility_status") or "Unknown")
        if elec_status not in EVIDENCE_STATUSES:
            elec_status = "Unknown"
        elec_constraint = bool(row.get("electrical_verified_constraint", False))
        elec_evidence = str(
            row.get("electrical_feasibility_evidence")
            or "Utility jurisdiction: BESCOM (verified Karnataka EVCI SNA). 11 kV/33 kV feeder & transformer headroom UNKNOWN until BESCOM confirmation."
        )

        cost_status = str(row.get("cost_evidence_status") or "Unavailable")
        if cost_status not in EVIDENCE_STATUSES:
            cost_status = "Unavailable"
        cost_info = str(
            row.get("cost_information")
            or "No official land, civil, equipment, or BESCOM connection quotation available (never invented)."
        )

        fclass = classify_candidate_feasibility(
            land_status=land_status,
            electrical_status=elec_status,
            road_status=road_status,
            land_verified_constraint=land_constraint,
            electrical_verified_constraint=elec_constraint,
            nearest_road_m=nearest_road_m,
        )

        rows.append({
            "candidate_id": cid,
            "site_type": str(row.get("site_type") or "Preliminary Candidate"),
            "latitude": round(lat, 6),
            "longitude": round(lon, 6),
            "grid_cell": cell_id,
            "source": str(row.get("data_origin") or "SYNTHETIC_CANDIDATE_SCREENED_WITH_REAL_GIS"),
            "source_date": today_iso,
            "land_suitability_status": land_status,
            "land_suitability_evidence": land_evidence,
            "land_verified_constraint": land_constraint,
            "electrical_feasibility_status": elec_status,
            "electrical_feasibility_evidence": elec_evidence,
            "electrical_verified_constraint": elec_constraint,
            "road_accessibility_status": road_status,
            "road_accessibility_evidence": road_evidence,
            "nearest_osm_road_m": nearest_road_m,
            "nearest_osm_road_class": nearest_road_class,
            "nearest_major_road_m": nearest_major_m,
            "population_context_cell": round(float(cell_row["population_estimate"]), 1) if cell_row is not None and pd.notna(cell_row["population_estimate"]) else None,
            "population_context_2km": pop_2km,
            "modelled_demand_context": round(float(cell_row["potential_demand_proxy_score"]), 2) if cell_row is not None and pd.notna(cell_row["potential_demand_proxy_score"]) else None,
            "coverage_improvement_cells": newly_cells,
            "coverage_improvement_weight": newly_weight,
            "cost_evidence_status": cost_status,
            "cost_information": cost_info,
            "feasibility_classification": fclass,
            "construction_ready": False,
            "evidence_status": "Partial (Geographical proxies only; land, BESCOM grid & cost missing)",
            "limitations": (
                "NOT construction-ready. Mathematical coverage potential is preliminary; "
                "requires municipal land parcel clearance, BESCOM transformer/feeder study, "
                "observed traffic audit, and official cost quotation."
            ),
        })

    out_df = pd.DataFrame(rows)
    if save_output:
        out_dir = rw_dir / "feasibility"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_df.to_csv(out_dir / "candidate_feasibility_assessment.csv", index=False, encoding="utf-8")
    return out_df


def apply_verified_feasibility_constraints(
    candidates_df: pd.DataFrame,
    feasibility_df: pd.DataFrame,
) -> tuple[pd.DataFrame, list[str]]:
    """
    Filter out ONLY candidates with a VERIFIED constraint (e.g., confirmed unavailable parcel
    or verified BESCOM electrical conflict). Candidates with Unknown/Preliminary evidence are
    preserved for mathematical optimization and flagged as preliminary.
    """
    if feasibility_df is None or len(feasibility_df) == 0:
        return candidates_df.copy(), []
    constrained_ids = set(
        feasibility_df.loc[
            feasibility_df["feasibility_classification"] == "Constraint identified",
            "candidate_id",
        ].astype(str)
    )
    if not constrained_ids:
        return candidates_df.copy(), []
    filtered = candidates_df[~candidates_df["candidate_id"].astype(str).isin(constrained_ids)].copy()
    return filtered, sorted(constrained_ids)


def partition_optimization_results_by_feasibility(
    selected_candidate_ids: list[str],
    feasibility_df: pd.DataFrame,
) -> dict[str, Any]:
    """
    Report separately:
    - Mathematical coverage-optimal candidates (with preliminary disclosure)
    - Candidates passing available preliminary geographical screening
    - Candidates requiring further investigation
    - Candidates with documented constraints
    """
    sel_set = {str(x) for x in selected_candidate_ids}
    f = feasibility_df.copy()
    f["candidate_id"] = f["candidate_id"].astype(str)
    sel_df = f[f["candidate_id"].isin(sel_set)]

    prelim_pass = f[f["feasibility_classification"].isin(["Preliminary geographical screening", "Potentially suitable based on available evidence"])]
    further_inv = f[f["feasibility_classification"].isin(["Preliminary geographical screening", "Additional information required", "Not assessed"])]
    constrained = f[f["feasibility_classification"] == "Constraint identified"]
    construction_ready = f[f["construction_ready"] == True]  # noqa: E712

    return {
        "mathematical_optimal_ids": sorted(sel_set),
        "mathematical_optimal_preliminary_warning": (
            "PRELIMINARY MATHEMATICAL OPTIMUM — NOT A FINAL DEPLOYMENT RECOMMENDATION. "
            "Land parcel availability, BESCOM electrical headroom, and official costs remain unverified."
            if len(sel_df) == 0 or not bool(sel_df["construction_ready"].all())
            else "All selected candidates have verified feasibility evidence."
        ),
        "preliminary_screening_passed_count": int(len(prelim_pass)),
        "further_investigation_required_count": int(len(further_inv)),
        "documented_constraints_count": int(len(constrained)),
        "construction_ready_count": int(len(construction_ready)),
        "selected_breakdown": sel_df[
            [
                "candidate_id",
                "feasibility_classification",
                "land_suitability_status",
                "electrical_feasibility_status",
                "road_accessibility_status",
                "cost_evidence_status",
                "coverage_improvement_cells",
            ]
        ].to_dict(orient="records"),
    }
