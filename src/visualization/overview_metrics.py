"""Dynamic data and metrics aggregator for the ChargeMap Cinematic Overview page."""

from __future__ import annotations

import json
import os
from typing import Any

import geopandas as gpd
import numpy as np

from src.analysis.distance_engine import haversine_distance
from src.analysis.similarity_engine import cosine_similarity
from src.demand.scenario_manager import load_saved_synthetic_scenario
from src.geospatial.spatial_helpers import ensure_crs, get_tumakuru_center
from src.ingestion.boundary_loader import load_default_tumakuru_boundary
from src.ingestion.road_loader import load_road_reference
from src.utils.config import PROCESSED_DATA_DIR
from src.utils.constants import (
    APP_NAME,
    APP_SUBTITLE,
    APP_TAGLINE,
    CRS_GEOGRAPHIC,
    DEFAULT_GRID_SIZE_M,
    PILOT_AREA_NAME,
)


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Delegate great-circle Haversine distance in km to src.analysis.distance_engine."""
    res = haversine_distance(lat1, lon1, lat2, lon2)
    return float(res.distance_km or 0.0)


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float | None:
    """Delegate cosine similarity to src.analysis.similarity_engine."""
    res = cosine_similarity(vec_a, vec_b)
    return res.score if res.valid else None


def _load_grid_for_overview(grid_size_m: int = DEFAULT_GRID_SIZE_M) -> gpd.GeoDataFrame | None:
    path = PROCESSED_DATA_DIR / f"grid_cells_{int(grid_size_m)}m.geojson"
    if not path.exists():
        path = PROCESSED_DATA_DIR / f"grid_cells_{DEFAULT_GRID_SIZE_M}m.geojson"
    if not path.exists():
        return None
    try:
        gdf = gpd.read_file(path)
        return ensure_crs(gdf, CRS_GEOGRAPHIC)
    except Exception:
        return None


def _simplify_geojson_for_preview(
    gdf: gpd.GeoDataFrame,
    cols: list[str],
    tolerance_deg: float = 0.0,
) -> dict[str, Any]:
    sub = gdf[cols].copy()
    if tolerance_deg > 0.0:
        sub["geometry"] = sub.geometry.simplify(tolerance_deg, preserve_topology=True)
    return json.loads(sub.to_json())


def collect_overview_payload(app_base_url: str | None = None) -> dict[str, Any]:
    """
    Gather verified Tumakuru GIS data, saved Milestone 3 synthetic datasets,
    and honest module availability status for the Overview page.
    """
    if app_base_url is None:
        app_base_url = os.environ.get("CHARGEMAP_APP_URL", "/workspace").rstrip("/")
    else:
        app_base_url = app_base_url.rstrip("/")
    center_info = get_tumakuru_center(allow_network=False)
    boundary = load_default_tumakuru_boundary(save_processed=False)
    syn_bundle = load_saved_synthetic_scenario()

    active_grid_m = (
        int(syn_bundle.metadata.get("grid_size_m", DEFAULT_GRID_SIZE_M))
        if syn_bundle is not None
        else DEFAULT_GRID_SIZE_M
    )
    grid_gdf = _load_grid_for_overview(active_grid_m)
    road_result = load_road_reference(allow_network=False)

    if boundary is not None:
        boundary_status = boundary.metadata.verification_status
        boundary_label = (
            "Verified (KGIS City Corporation)"
            if boundary_status == "VERIFIED_OFFICIAL_GIS"
            else "Provisional / Unverified"
        )
        boundary_name = boundary.metadata.boundary_name
        area_sqkm = round(float(boundary.area_sqkm), 2)
        center_lat = round(float(boundary.centroid_lat), 6)
        center_lon = round(float(boundary.centroid_lon), 6)
        boundary_geojson = _simplify_geojson_for_preview(
            boundary.gdf_wgs84,
            ["boundary_id", "name", "boundary_status", "geometry"],
        )
    else:
        boundary_status = "NOT_LOADED"
        boundary_label = "Not Loaded"
        boundary_name = PILOT_AREA_NAME
        area_sqkm = 0.0
        center_lat = float(center_info["lat"])
        center_lon = float(center_info["lon"])
        boundary_geojson = None

    demand_lookup: dict[str, dict[str, Any]] = {}
    if syn_bundle is not None:
        demand_df = syn_bundle.demand_df
        demand_records = int(len(demand_df))
        high_cells = int((demand_df["demand_category"] == "High").sum())
        medium_cells = int((demand_df["demand_category"] == "Medium").sum())
        low_cells = int((demand_df["demand_category"] == "Low").sum())
        mean_demand = round(float(demand_df["demand_score"].mean()), 2)
        station_count = int(len(syn_bundle.stations_df))
        candidate_count = int(len(syn_bundle.candidates_df))
        scenario_id = str(syn_bundle.metadata.get("scenario_id", "SYNTHETIC"))
        random_seed = int(syn_bundle.metadata.get("random_seed", 42))
        station_scenario = str(syn_bundle.metadata.get("station_distribution_scenario", "uneven_coverage"))
        zone_breakdown: list[dict[str, Any]] = []
        for ztype, grp in demand_df.groupby("zone_type"):
            zone_breakdown.append({
                "zone_type": str(ztype),
                "cell_count": int(len(grp)),
                "mean_score": round(float(grp["demand_score"].mean()), 2),
                "high_count": int((grp["demand_category"] == "High").sum()),
            })
        zone_breakdown.sort(key=lambda item: item["mean_score"], reverse=True)
        for _, r in demand_df.iterrows():
            demand_lookup[str(r["cell_id"])] = {
                "zone_type": str(r["zone_type"]),
                "demand_score": round(float(r["demand_score"]), 2),
                "demand_category": str(r["demand_category"]),
            }
        stations_geojson = json.loads(
            ensure_crs(syn_bundle.stations_gdf, CRS_GEOGRAPHIC)[
                [
                    "station_id",
                    "station_name",
                    "charger_type",
                    "power_kw",
                    "operator",
                    "associated_cell_id",
                    "data_origin",
                    "geometry",
                ]
            ].to_json()
        )
        candidates_geojson = json.loads(
            ensure_crs(syn_bundle.candidates_gdf, CRS_GEOGRAPHIC)[
                [
                    "candidate_id",
                    "site_type",
                    "nearby_demand_score",
                    "nearest_station_distance",
                    "land_feasibility",
                    "grid_feasibility",
                    "associated_cell_id",
                    "data_origin",
                    "geometry",
                ]
            ].to_json()
        )
    else:
        demand_df = None
        demand_records = 0
        high_cells = 0
        medium_cells = 0
        low_cells = 0
        mean_demand = 0.0
        station_count = 0
        candidate_count = 0
        scenario_id = "NOT_GENERATED"
        random_seed = 42
        station_scenario = "N/A"
        zone_breakdown = []
        stations_geojson = None
        candidates_geojson = None

    grid_cell_count = int(len(grid_gdf)) if grid_gdf is not None else 0
    grid_geojson = None
    if grid_gdf is not None:
        enriched = grid_gdf[
            ["cell_id", "area_sqkm", "centroid_latitude", "centroid_longitude", "geometry"]
        ].copy()
        if demand_lookup:
            enriched["demand_score"] = enriched["cell_id"].map(
                lambda cid: demand_lookup.get(str(cid), {}).get("demand_score")
            )
            enriched["demand_category"] = enriched["cell_id"].map(
                lambda cid: demand_lookup.get(str(cid), {}).get("demand_category", "N/A")
            )
            enriched["zone_type"] = enriched["cell_id"].map(
                lambda cid: demand_lookup.get(str(cid), {}).get("zone_type", "N/A")
            )
        grid_geojson = _simplify_geojson_for_preview(
            enriched,
            list(enriched.columns),
            tolerance_deg=0.00008,
        )

    roads_geojson = None
    road_count = int(road_result.road_count)
    if road_result.gdf is not None and len(road_result.gdf) > 0:
        major_types = {
            "motorway",
            "motorway_link",
            "trunk",
            "trunk_link",
            "primary",
            "primary_link",
            "secondary",
            "secondary_link",
            "tertiary",
        }
        major = road_result.gdf[road_result.gdf["highway_type"].isin(major_types)]
        if len(major) > 0:
            roads_geojson = _simplify_geojson_for_preview(
                major,
                ["road_id", "road_name", "highway_type", "geometry"],
                tolerance_deg=0.0001,
            )

    if demand_df is not None and len(demand_df) >= 2:
        sorted_d = demand_df.sort_values("demand_score", ascending=False).reset_index(drop=True)
        cell_a = sorted_d.iloc[0]
        dists = [
            _haversine_km(
                float(cell_a["latitude"]),
                float(cell_a["longitude"]),
                float(r["latitude"]),
                float(r["longitude"]),
            )
            for _, r in sorted_d.iterrows()
        ]
        far_idx = int(np.argmax(dists))
        cell_b = sorted_d.iloc[far_idx]

        feat_cols = [
            "ev_demand_proxy",
            "population_proxy",
            "commercial_activity",
            "employment_activity",
            "road_accessibility",
        ]
        vec_a = [float(cell_a[c]) for c in feat_cols]
        best_sim = -1.0
        sim_partner = cell_b
        for idx_r, r in sorted_d.iloc[1:].iterrows():
            if dists[idx_r] >= 2.0:
                sim = _cosine_similarity(vec_a, [float(r[c]) for c in feat_cols])
                if sim is not None and sim > best_sim:
                    best_sim = sim
                    sim_partner = r

        hav_km = _haversine_km(
            float(cell_a["latitude"]),
            float(cell_a["longitude"]),
            float(cell_b["latitude"]),
            float(cell_b["longitude"]),
        )
        distance_sample: dict[str, Any] = {
            "is_real_calculation": True,
            "origin_id": str(cell_a["cell_id"]),
            "dest_id": str(cell_b["cell_id"]),
            "haversine_km": round(hav_km, 2),
            "note": "Exact Haversine straight-line distance computed between two Tumakuru grid cells (Milestone 4 adds Manhattan, Euclidean & Road-Network routing).",
        }
        vec_p = [float(sim_partner[c]) for c in feat_cols]
        cos_val = _cosine_similarity(vec_a, vec_p)
        dist_p = _haversine_km(
            float(cell_a["latitude"]),
            float(cell_a["longitude"]),
            float(sim_partner["latitude"]),
            float(sim_partner["longitude"]),
        )
        similarity_sample: dict[str, Any] = {
            "is_real_calculation": True,
            "cell_a_id": str(cell_a["cell_id"]),
            "cell_b_id": str(sim_partner["cell_id"]),
            "cosine_similarity": round(cos_val, 4) if cos_val is not None else 0.0,
            "separation_km": round(dist_p, 2),
            "vec_a": [round(v, 1) for v in vec_a],
            "vec_b": [round(v, 1) for v in vec_p],
            "labels": ["EV Proxy", "Population", "Commercial", "Employment", "Road Access"],
            "note": "Exact Cosine Similarity computed on synthetic cell feature vectors (Milestone 5 adds pairwise matrix & BIA validation).",
        }
    else:
        distance_sample = {
            "is_real_calculation": False,
            "origin_id": "Cell A (Conceptual)",
            "dest_id": "Cell B (Conceptual)",
            "haversine_km": None,
            "note": "Generate the synthetic scenario in EV Demand Analysis to compute live Tumakuru cell distances.",
        }
        similarity_sample = {
            "is_real_calculation": False,
            "cell_a_id": "Zone A (Conceptual)",
            "cell_b_id": "Zone B (Conceptual)",
            "cosine_similarity": None,
            "separation_km": None,
            "vec_a": [85, 72, 90, 68, 80],
            "vec_b": [80, 68, 86, 65, 77],
            "labels": ["EV Proxy", "Population", "Commercial", "Employment", "Road Access"],
            "note": "Illustrative conceptual profile comparison (generate synthetic scenario for live Tumakuru values).",
        }

    # Dynamically read verified real-world summary counts if materialized on disk
    real_mun_sites: int | None = None
    real_dist_sites: int | None = None
    worldpop_total: int | None = None
    try:
        import pandas as _pd

        rw_mun_p = PROCESSED_DATA_DIR / "real_world" / "charging_stations" / "tumakuru_bee_sites_municipal.csv"
        rw_dist_p = PROCESSED_DATA_DIR / "real_world" / "charging_stations" / "tumakuru_bee_sites_district_all.csv"
        rw_pop_p = PROCESSED_DATA_DIR / "real_world" / "population" / "tumakuru_grid_population_worldpop2020.csv"
        if rw_mun_p.exists():
            real_mun_sites = int(len(_pd.read_csv(rw_mun_p)))
        if rw_dist_p.exists():
            real_dist_sites = int(len(_pd.read_csv(rw_dist_p)))
        if rw_pop_p.exists():
            worldpop_total = int(round(float(_pd.read_csv(rw_pop_p)["population_estimate"].sum())))
    except Exception:
        pass

    return {
        "brand": {
            "name": APP_NAME,
            "subtitle": APP_SUBTITLE,
            "tagline": APP_TAGLINE,
            "pilot_region": "TUMAKURU, KARNATAKA, INDIA",
        },
        "metrics": {
            "study_area_name": boundary_name,
            "boundary_status": boundary_status,
            "boundary_label": boundary_label,
            "area_sqkm": area_sqkm,
            "grid_size_m": active_grid_m,
            "grid_cells": grid_cell_count,
            "road_segments": road_count,
            "real_municipal_sites": real_mun_sites,
            "real_district_sites": real_dist_sites,
            "worldpop_2020_total": worldpop_total,
            "synthetic_generated": syn_bundle is not None,
            "demand_records": demand_records,
            "high_demand_cells": high_cells,
            "medium_demand_cells": medium_cells,
            "low_demand_cells": low_cells,
            "mean_demand_score": mean_demand,
            "synthetic_stations": station_count,
            "candidate_sites": candidate_count,
            "scenario_id": scenario_id,
            "random_seed": random_seed,
            "station_scenario": station_scenario,
            "underserved_cells": None,
            "demand_weighted_coverage_pct": None,
        },
        "module_availability": {
            "infrastructure_map": True,
            "ev_demand": True,
            "distance_analysis": True,
            "similarity_analysis": True,
            "hotspot_detection": True,
            "coverage_gap": True,
            "location_optimization": True,
            "scenario_comparison": True,
            "reports": True,
        },
        "routes": {
            "overview": "/",
            "app_home": f"{app_base_url}/" if app_base_url else "/",
            "infrastructure_map": f"{app_base_url}/Infrastructure_Map" if app_base_url else "/Infrastructure_Map",
            "ev_demand": f"{app_base_url}/EV_Demand_Analysis" if app_base_url else "/EV_Demand_Analysis",
            "distance_similarity": (
                f"{app_base_url}/Distance_Similarity_Analysis"
                if app_base_url
                else "/Distance_Similarity_Analysis"
            ),
            "spatial_clustering": (
                f"{app_base_url}/Spatial_Clustering"
                if app_base_url
                else "/Spatial_Clustering"
            ),
            "charging_coverage": (
                f"{app_base_url}/Charging_Coverage_Analysis"
                if app_base_url
                else "/Charging_Coverage_Analysis"
            ),
            "optimal_location": (
                f"{app_base_url}/Optimal_Charging_Location"
                if app_base_url
                else "/Optimal_Charging_Location"
            ),
            "integrated_analysis": (
                f"{app_base_url}/Integrated_Analysis"
                if app_base_url
                else "/Integrated_Analysis"
            ),
            "data_quality": (
                f"{app_base_url}/Data_Quality_And_Sources"
                if app_base_url
                else "/Data_Quality_And_Sources"
            ),
        },
        "zone_breakdown": zone_breakdown,
        "map_data": {
            "center_lat": center_lat,
            "center_lon": center_lon,
            "boundary_geojson": boundary_geojson,
            "grid_geojson": grid_geojson,
            "roads_geojson": roads_geojson,
            "stations_geojson": stations_geojson,
            "candidates_geojson": candidates_geojson,
        },
        "distance_sample": distance_sample,
        "similarity_sample": similarity_sample,
    }
