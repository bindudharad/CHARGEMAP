"""Normalization helpers separating verified observations from transparent modelled demand proxies."""

from __future__ import annotations

from typing import Any, Mapping

import geopandas as gpd
import numpy as np
import pandas as pd

from src.data_quality.provenance_validation import (
    MODE_REAL_PLUS_PROXIES,
    validate_mode_purity,
)
from src.data_quality.schema_validation import validate_no_pii
from src.geospatial.spatial_helpers import ensure_crs
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


def _minmax_scale(series: pd.Series) -> pd.Series:
    s = pd.to_numeric(series, errors="coerce").fillna(0.0).astype(float)
    lo, hi = float(s.min()), float(s.max())
    if hi <= lo:
        return pd.Series(np.zeros(len(s), dtype=float), index=s.index)
    return (s - lo) / (hi - lo)


def _zscore_minmax_scale(series: pd.Series) -> pd.Series:
    s = pd.to_numeric(series, errors="coerce").fillna(0.0).astype(float)
    std = float(s.std(ddof=0))
    if std <= 1e-12:
        return pd.Series(np.zeros(len(s), dtype=float), index=s.index)
    z = (s - float(s.mean())) / std
    return _minmax_scale(z)


def compute_station_cell_summary(
    grid_gdf: gpd.GeoDataFrame,
    municipal_sites_df: pd.DataFrame,
    projected_crs: str = CRS_PROJECTED,
) -> pd.DataFrame:
    """
    Join canonical physical real charging sites onto grid cells in EPSG:32643
    and compute true Euclidean distance from each cell's centroid to the nearest verified station.
    """
    grid_utm = ensure_crs(grid_gdf[["cell_id", "geometry"]].copy(), projected_crs)
    rows: list[dict[str, Any]] = []

    if municipal_sites_df is None or len(municipal_sites_df) == 0:
        for cid in grid_utm["cell_id"].astype(str):
            rows.append(
                {
                    "cell_id": cid,
                    "verified_station_count": 0,
                    "verified_connector_count": 0,
                    "nearest_verified_station_id": None,
                    "nearest_verified_station_m": None,
                }
            )
        return pd.DataFrame(rows)

    sites_gdf = gpd.GeoDataFrame(
        municipal_sites_df.copy(),
        geometry=gpd.points_from_xy(
            pd.to_numeric(municipal_sites_df["longitude"]),
            pd.to_numeric(municipal_sites_df["latitude"]),
        ),
        crs=CRS_GEOGRAPHIC,
    ).to_crs(projected_crs)

    joined = gpd.sjoin(
        sites_gdf[["canonical_site_id", "charging_point_count", "geometry"]],
        grid_utm[["cell_id", "geometry"]],
        how="left",
        predicate="within",
    )
    site_cnt_map = joined.groupby("cell_id")["canonical_site_id"].nunique().to_dict()
    conn_cnt_map = joined.groupby("cell_id")["charging_point_count"].sum().to_dict()

    site_coords = np.column_stack([sites_gdf.geometry.x.to_numpy(), sites_gdf.geometry.y.to_numpy()])
    site_ids = sites_gdf["canonical_site_id"].astype(str).tolist()

    for _, g in grid_utm.iterrows():
        cid = str(g["cell_id"])
        c = g.geometry.centroid
        dists = np.hypot(site_coords[:, 0] - c.x, site_coords[:, 1] - c.y)
        idx = int(np.argmin(dists))
        rows.append(
            {
                "cell_id": cid,
                "verified_station_count": int(site_cnt_map.get(cid, 0)),
                "verified_connector_count": int(conn_cnt_map.get(cid, 0)),
                "nearest_verified_station_id": site_ids[idx],
                "nearest_verified_station_m": round(float(dists[idx]), 1),
            }
        )
    return pd.DataFrame(rows)


def build_modelled_potential_demand_proxy(
    population_df: pd.DataFrame,
    road_df: pd.DataFrame,
    poi_df: pd.DataFrame | None = None,
    weights: Mapping[str, float] | None = None,
    scaling_method: str = "minmax",
) -> pd.DataFrame:
    """
    Construct a transparent, configurable Potential Demand Proxy from REAL verifiable layers ONLY:
      1) WorldPop 2020 gridded population (EPSG:32643 area-weighted)
      2) Cached OpenStreetMap road density (km/km^2, EPSG:32643)
      3) Optional cached OSM activity POIs (only if genuinely available; never fabricated)

    Explicitly labeled MODELLED_POTENTIAL_DEMAND_PROXY — never OBSERVED_CHARGING_DEMAND.
    """
    merged = population_df[["cell_id", "population_estimate", "population_density_per_sqkm"]].merge(
        road_df[["cell_id", "osm_road_density_km_per_sqkm", "osm_major_road_length_m", "nearest_major_road_m"]],
        on="cell_id",
        how="inner",
    )
    has_poi = poi_df is not None and len(poi_df) > 0 and "osm_poi_count" in poi_df.columns
    if has_poi:
        merged = merged.merge(poi_df[["cell_id", "osm_poi_count"]], on="cell_id", how="left")
        merged["osm_poi_count"] = merged["osm_poi_count"].fillna(0.0)
    else:
        merged["osm_poi_count"] = 0.0

    scaler = _minmax_scale if scaling_method.lower() == "minmax" else _zscore_minmax_scale
    merged["population_component_norm"] = scaler(merged["population_estimate"]).round(6)
    merged["road_density_component_norm"] = scaler(merged["osm_road_density_km_per_sqkm"]).round(6)
    merged["poi_component_norm"] = scaler(merged["osm_poi_count"]).round(6) if has_poi else 0.0

    if weights is not None:
        w_pop = float(weights.get("population", 0.5))
        w_road = float(weights.get("road_density", 0.5))
        w_poi = float(weights.get("poi", 0.0)) if has_poi else 0.0
    elif has_poi:
        w_pop, w_road, w_poi = 0.45, 0.35, 0.20
    else:
        w_pop, w_road, w_poi = 0.50, 0.50, 0.00

    total_w = w_pop + w_road + w_poi
    if total_w <= 0:
        raise ValueError("Modelled proxy weights must sum to a positive value.")
    w_pop, w_road, w_poi = w_pop / total_w, w_road / total_w, w_poi / total_w

    raw_score = (
        w_pop * merged["population_component_norm"]
        + w_road * merged["road_density_component_norm"]
        + w_poi * merged["poi_component_norm"]
    )
    merged["potential_demand_proxy_score"] = (raw_score * 100.0).round(2)

    q_high = float(merged["potential_demand_proxy_score"].quantile(0.75))
    q_med = float(merged["potential_demand_proxy_score"].quantile(0.40))
    merged["proxy_demand_tier"] = np.where(
        merged["potential_demand_proxy_score"] >= q_high,
        "High Proxy Potential",
        np.where(merged["potential_demand_proxy_score"] >= q_med, "Moderate Proxy Potential", "Low Proxy Potential"),
    )
    merged["proxy_weight_formula"] = (
        f"{w_pop:.2f}*norm(WorldPop2020) + {w_road:.2f}*norm(OSM_RoadDensity)"
        + (f" + {w_poi:.2f}*norm(OSM_POIs)" if has_poi else " (OSM live POIs unavailable -> weight 0.00)")
    )
    merged["proxy_scaling_method"] = scaling_method.lower()
    merged["demand_provenance"] = "MODELLED_POTENTIAL_DEMAND_PROXY"
    merged["observed_ev_demand_status"] = "NOT_AVAILABLE_PUBLICLY"

    validate_mode_purity(
        MODE_REAL_PLUS_PROXIES,
        merged["demand_provenance"].unique().tolist(),
        context="modelled_potential_demand_proxy",
    )
    return merged


def assemble_master_cell_table(
    grid_gdf: gpd.GeoDataFrame,
    population_df: pd.DataFrame,
    road_df: pd.DataFrame,
    proxy_df: pd.DataFrame,
    station_cell_df: pd.DataFrame,
) -> gpd.GeoDataFrame:
    """
    Assemble the clean, provenance-tagged master real-world spatial dataset aligned to Tumakuru grid cells.
    Includes verified real layers, transparent proxy indices, and explicit UNAVAILABLE markers.
    """
    base_cols = [c for c in ("cell_id", "row_index", "col_index", "centroid_lon", "centroid_lat", "cell_area_km2", "geometry") if c in grid_gdf.columns]
    master = ensure_crs(grid_gdf[base_cols].copy(), CRS_GEOGRAPHIC)

    master = master.merge(population_df, on="cell_id", how="left")
    master = master.merge(road_df, on="cell_id", how="left")
    master = master.merge(
        proxy_df[
            [
                "cell_id",
                "population_component_norm",
                "road_density_component_norm",
                "potential_demand_proxy_score",
                "proxy_demand_tier",
                "proxy_weight_formula",
                "demand_provenance",
                "observed_ev_demand_status",
            ]
        ],
        on="cell_id",
        how="left",
    )
    master = master.merge(station_cell_df, on="cell_id", how="left")

    # Explicit unavailability & provenance metadata columns (never fake 0s for missing telemetry)
    master["observed_energy_kwh"] = np.nan
    master["observed_session_count"] = np.nan
    master["observed_utilization_status"] = "NOT_AVAILABLE_PUBLICLY"
    master["ev_registrations_rto_status"] = "AWAITING_MANUAL_EXPORT"
    master["traffic_volume_status"] = "NOT_AVAILABLE_PUBLICLY"
    master["electricity_grid_feasibility_status"] = "UNKNOWN"
    master["osm_live_poi_status"] = "UNAVAILABLE_OVERPASS_TIMEOUT"
    master["master_dataset_version"] = "real_world_v1.0.0"

    validate_no_pii(pd.DataFrame(master.drop(columns=["geometry"])), dataset_name="master_real_dataset")
    validate_mode_purity(
        MODE_REAL_PLUS_PROXIES,
        master["demand_provenance"].dropna().unique().tolist(),
        context="master_real_dataset",
    )
    return master
