"""Synthetic candidate EV charging location generator inside the study boundary."""

from __future__ import annotations

from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely import STRtree
from shapely.geometry import Point
from shapely.ops import nearest_points

from src.geospatial.spatial_helpers import ensure_crs
from src.utils.constants import (
    CRS_GEOGRAPHIC,
    CRS_PROJECTED,
    DEFAULT_CANDIDATE_COUNT,
    DEFAULT_RANDOM_SEED,
    SYNTHETIC_DATA_ORIGIN,
)

SITE_TYPE_BY_ZONE = {
    "Commercial": "SYNTHETIC Commercial Parking Lot",
    "Transport corridor": "SYNTHETIC Transport Corridor Hub",
    "Institutional": "SYNTHETIC Institutional Campus Bay",
    "Industrial": "SYNTHETIC Industrial Fleet Depot",
    "Residential": "SYNTHETIC Neighbourhood Curbside",
    "Mixed use": "SYNTHETIC Mixed-Use Public Hub",
}


def generate_synthetic_candidates(
    grid_gdf: gpd.GeoDataFrame,
    demand_df: pd.DataFrame,
    stations_gdf: gpd.GeoDataFrame,
    boundary_gdf: gpd.GeoDataFrame,
    roads_gdf: gpd.GeoDataFrame | None = None,
    count: int = DEFAULT_CANDIDATE_COUNT,
    seed: int = DEFAULT_RANDOM_SEED,
    scenario_id: str = "TUMAKURU_SYN_BASE",
) -> tuple[pd.DataFrame, gpd.GeoDataFrame]:
    """
    Generate SYNTHETIC candidate charging sites using grid cells and optional OSM road alignment.

    Adapts target count to available grid cells if count > len(grid_gdf).
    Sets land_feasibility='UNKNOWN' and grid_feasibility='UNKNOWN' unless verified data exists.
    """
    if count < 1:
        raise ValueError(f"Candidate count must be >= 1, got {count}.")
    if grid_gdf is None or len(grid_gdf) == 0 or demand_df is None or len(demand_df) == 0:
        raise ValueError("Grid and demand data are required to generate candidate sites.")

    rng = np.random.default_rng(int(seed) + 2029)
    grid_proj = ensure_crs(grid_gdf, CRS_PROJECTED).reset_index(drop=True)
    boundary_proj = ensure_crs(boundary_gdf, CRS_PROJECTED)
    study_geom_proj = boundary_proj.geometry.union_all()

    merged = grid_proj.merge(
        demand_df[["cell_id", "zone_type", "demand_score", "road_accessibility"]],
        on="cell_id",
        how="inner",
    )
    n_cells = len(merged)
    if n_cells == 0:
        raise ValueError("No matching cells found between grid_gdf and demand_df.")

    target_count = min(int(count), n_cells)

    # Prepare stations tree for nearest existing station distance (in EPSG:32643 metres)
    station_pts_proj: list[Point] = []
    if stations_gdf is not None and len(stations_gdf) > 0:
        st_proj = ensure_crs(stations_gdf, CRS_PROJECTED)
        station_pts_proj = [Point(g.x, g.y) for g in st_proj.geometry if g is not None and not g.is_empty]

    # Prepare roads STRtree if available
    road_geoms_proj: list[Any] = []
    road_tree: STRtree | None = None
    if roads_gdf is not None and len(roads_gdf) > 0:
        roads_proj = ensure_crs(roads_gdf, CRS_PROJECTED)
        road_geoms_proj = [g for g in roads_proj.geometry if g is not None and not g.is_empty]
        if road_geoms_proj:
            road_tree = STRtree(road_geoms_proj)

    cell_rep_pts = [geom.intersection(study_geom_proj).representative_point() for geom in merged.geometry]
    scores = merged["demand_score"].to_numpy(dtype=float)

    if station_pts_proj:
        nearest_stn_d = np.array(
            [min(pt.distance(sp) for sp in station_pts_proj) for pt in cell_rep_pts],
            dtype=float,
        )
    else:
        nearest_stn_d = np.zeros(n_cells, dtype=float)

    max_stn_d = max(float(np.max(nearest_stn_d)), 1.0)
    base_desirability = (
        0.55 * (scores / 100.0)
        + 0.35 * (nearest_stn_d / max_stn_d)
        + 0.10 * (merged["road_accessibility"].to_numpy(dtype=float) / 100.0)
        + rng.uniform(0.0, 0.05, size=n_cells)
    )

    # Greedy spatially diverse selection across cells
    chosen_indices: list[int] = [int(np.argmax(base_desirability))]
    while len(chosen_indices) < target_count:
        min_cand_d = np.array(
            [min(cell_rep_pts[i].distance(cell_rep_pts[j]) for j in chosen_indices) for i in range(n_cells)],
            dtype=float,
        )
        max_cd = max(float(np.max(min_cand_d)), 1.0)
        combined = 0.65 * base_desirability + 0.35 * (min_cand_d / max_cd)
        combined[chosen_indices] = -1e9
        chosen_indices.append(int(np.argmax(combined)))

    placed_pts_proj: list[Point] = []
    gen_methods: list[str] = []
    road_dists_m: list[float | None] = []
    stn_dists_m: list[float] = []

    for idx in chosen_indices:
        cell_poly = merged.geometry.iloc[idx].intersection(study_geom_proj)
        rep_pt = cell_rep_pts[idx]
        chosen_pt = rep_pt
        method = "GRID_CELL_REPRESENTATIVE_SYNTHETIC"
        road_d: float | None = None

        if road_tree is not None:
            nearest_road_idx = int(road_tree.nearest(rep_pt))
            nearest_road_geom = road_geoms_proj[nearest_road_idx]
            _, snapped = nearest_points(rep_pt, nearest_road_geom)
            if cell_poly.covers(snapped) and study_geom_proj.covers(snapped):
                chosen_pt = Point(snapped.x, snapped.y)
                method = "OSM_ROAD_ALIGNED_SYNTHETIC"
                road_d = 0.0
            else:
                road_d = float(chosen_pt.distance(nearest_road_geom))

        stn_d = (
            min(float(chosen_pt.distance(sp)) for sp in station_pts_proj)
            if station_pts_proj
            else 0.0
        )

        placed_pts_proj.append(chosen_pt)
        gen_methods.append(method)
        road_dists_m.append(round(road_d, 2) if road_d is not None else None)
        stn_dists_m.append(round(stn_d, 2))

    pts_wgs = gpd.GeoSeries(placed_pts_proj, crs=CRS_PROJECTED).to_crs(CRS_GEOGRAPHIC)

    records: list[dict[str, Any]] = []
    for k, (cell_idx, pt_wgs, method, rd, sd) in enumerate(
        zip(chosen_indices, pts_wgs, gen_methods, road_dists_m, stn_dists_m),
        start=1,
    ):
        row = merged.iloc[cell_idx]
        ztype = str(row["zone_type"])
        records.append(
            {
                "candidate_id": f"SYN_CAND_{k:03d}",
                "latitude": round(float(pt_wgs.y), 6),
                "longitude": round(float(pt_wgs.x), 6),
                "associated_cell_id": str(row["cell_id"]),
                "site_type": SITE_TYPE_BY_ZONE.get(ztype, "SYNTHETIC Mixed-Use Public Hub"),
                "nearby_demand_score": round(float(row["demand_score"]), 2),
                "nearest_station_distance": sd,
                "nearest_road_distance_m": rd,
                "land_feasibility": "UNKNOWN",
                "grid_feasibility": "UNKNOWN",
                "candidate_generation_method": method,
                "data_origin": SYNTHETIC_DATA_ORIGIN,
                "scenario_id": str(scenario_id),
                "random_seed": int(seed),
            }
        )

    df = pd.DataFrame(records)
    gdf = gpd.GeoDataFrame(
        df.copy(),
        geometry=[Point(lon, lat) for lon, lat in zip(df["longitude"], df["latitude"])],
        crs=CRS_GEOGRAPHIC,
    )
    return df, gdf
