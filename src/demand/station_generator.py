"""Synthetic existing EV charging station generator for demonstration scenarios."""

from __future__ import annotations

import math
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import Point

from src.geospatial.spatial_helpers import ensure_crs
from src.utils.constants import (
    CRS_GEOGRAPHIC,
    CRS_PROJECTED,
    DEFAULT_RANDOM_SEED,
    DEFAULT_SYNTHETIC_STATION_COUNT,
    STATION_SCENARIOS,
    SYNTHETIC_DATA_ORIGIN,
)

DEMO_OPERATORS = (
    "SYNTHETIC Demo Operator A",
    "SYNTHETIC Demo Operator B",
    "SYNTHETIC Civic Charging Demo",
)


def _sample_point_in_cell(
    cell_geom_proj,
    boundary_geom_proj,
    existing_pts_proj: list[Point],
    rng: np.random.Generator,
    min_sep_m: float = 120.0,
) -> Point:
    """Pick a deterministic point strictly inside cell_geom_proj & boundary_geom_proj."""
    intersection = cell_geom_proj.intersection(boundary_geom_proj)
    minx, miny, maxx, maxy = intersection.bounds
    for _ in range(18):
        px = float(rng.uniform(minx, maxx))
        py = float(rng.uniform(miny, maxy))
        pt = Point(px, py)
        if intersection.covers(pt):
            if all(pt.distance(ep) >= min_sep_m for ep in existing_pts_proj):
                return pt
    rep = intersection.representative_point()
    if all(rep.distance(ep) > 1.0 for ep in existing_pts_proj):
        return rep
    # Tiny deterministic nudge inside bounds if cell is reused
    for angle in (0.0, 1.57, 3.14, 4.71):
        cand = Point(rep.x + 15.0 * math.cos(angle), rep.y + 15.0 * math.sin(angle))
        if intersection.covers(cand) and all(cand.distance(ep) > 1.0 for ep in existing_pts_proj):
            return cand
    return rep


def generate_synthetic_stations(
    grid_gdf: gpd.GeoDataFrame,
    demand_df: pd.DataFrame,
    boundary_gdf: gpd.GeoDataFrame,
    anchors: list[dict[str, Any]] | None = None,
    count: int = DEFAULT_SYNTHETIC_STATION_COUNT,
    scenario: str = "uneven_coverage",
    seed: int = DEFAULT_RANDOM_SEED,
    scenario_id: str = "TUMAKURU_SYN_BASE",
) -> tuple[pd.DataFrame, gpd.GeoDataFrame]:
    """
    Generate explicitly labelled SYNTHETIC existing charging stations inside the study area.

    Supports 'uneven_coverage' (clusters stations near Primary Anchor & some low-demand areas
    while leaving Secondary Anchor underserved) and 'balanced_coverage'.
    """
    if count < 1:
        raise ValueError(f"Station count must be >= 1, got {count}.")
    if scenario not in STATION_SCENARIOS:
        raise ValueError(f"Unsupported station scenario '{scenario}'. Choose from {STATION_SCENARIOS}.")
    if grid_gdf is None or len(grid_gdf) == 0 or demand_df is None or len(demand_df) == 0:
        raise ValueError("Grid and demand data are required to generate synthetic stations.")

    rng = np.random.default_rng(int(seed) + 1007)
    grid_proj = ensure_crs(grid_gdf, CRS_PROJECTED).reset_index(drop=True)
    boundary_proj = ensure_crs(boundary_gdf, CRS_PROJECTED)
    study_geom_proj = boundary_proj.geometry.union_all()

    merged = grid_proj.merge(
        demand_df[["cell_id", "zone_type", "demand_score", "demand_category"]],
        on="cell_id",
        how="inner",
    )
    if len(merged) == 0:
        raise ValueError("No matching cell_id rows between grid_gdf and demand_df.")

    centroids = [geom.centroid for geom in merged.geometry]
    n_cells = len(merged)

    # Determine anchor coordinates in projected metres
    if anchors and len(anchors) >= 2:
        a1 = Point(anchors[0]["x_utm"], anchors[0]["y_utm"])
        a2 = Point(anchors[1]["x_utm"], anchors[1]["y_utm"])
    else:
        top_idx = int(np.argmax(merged["demand_score"].to_numpy()))
        a1 = centroids[top_idx]
        a2 = centroids[(top_idx + n_cells // 2) % n_cells]

    d_to_a1 = np.array([c.distance(a1) for c in centroids], dtype=float)
    d_to_a2 = np.array([c.distance(a2) for c in centroids], dtype=float)
    scale = max(float(np.max(d_to_a1)), 500.0)

    scores = merged["demand_score"].to_numpy(dtype=float)

    if scenario == "uneven_coverage":
        # Cluster ~70% around Primary Anchor (a1), ~30% in low-demand periphery, avoid a2
        n_clustered = max(1, int(round(0.70 * count)))
        n_periphery = count - n_clustered

        cluster_weight = np.exp(-((d_to_a1 / (0.28 * scale)) ** 2)) * (d_to_a2 > 0.25 * scale)
        if np.sum(cluster_weight) <= 0:
            cluster_weight = np.exp(-((d_to_a1 / (0.35 * scale)) ** 2))
        cluster_probs = cluster_weight / np.sum(cluster_weight)

        periphery_weight = np.where(scores < 45.0, 1.0, 0.08) * (d_to_a2 > 0.28 * scale)
        if np.sum(periphery_weight) <= 0:
            periphery_weight = np.ones(n_cells, dtype=float)
        periphery_probs = periphery_weight / np.sum(periphery_weight)

        replace_c = n_clustered > np.count_nonzero(cluster_probs > 0)
        idx_c = rng.choice(n_cells, size=n_clustered, replace=replace_c, p=cluster_probs)
        chosen_indices = list(map(int, idx_c))

        if n_periphery > 0:
            avail_mask = np.ones(n_cells, dtype=bool)
            if n_cells - len(set(chosen_indices)) >= n_periphery:
                avail_mask[chosen_indices] = False
            p_adj = np.where(avail_mask, periphery_probs, 0.0)
            if np.sum(p_adj) <= 0:
                p_adj = periphery_probs
            p_adj = p_adj / np.sum(p_adj)
            replace_p = n_periphery > np.count_nonzero(p_adj > 0)
            idx_p = rng.choice(n_cells, size=n_periphery, replace=replace_p, p=p_adj)
            chosen_indices.extend(map(int, idx_p))
    else:
        # balanced_coverage: greedy demand-weighted farthest-first selection
        chosen_indices = [int(np.argmax(scores))]
        while len(chosen_indices) < count:
            min_dists = np.array(
                [min(centroids[i].distance(centroids[j]) for j in chosen_indices) for i in range(n_cells)],
                dtype=float,
            )
            # Combine spatial spread and demand priority; allow repeat only if count > n_cells
            if len(set(chosen_indices)) >= n_cells:
                next_idx = int(rng.integers(0, n_cells))
            else:
                min_dists[chosen_indices] = -1.0
                composite = (min_dists / max(float(np.max(min_dists)), 1.0)) * 0.65 + (scores / 100.0) * 0.35
                composite[chosen_indices] = -1.0
                next_idx = int(np.argmax(composite))
            chosen_indices.append(next_idx)

    placed_pts_proj: list[Point] = []
    for idx in chosen_indices:
        pt = _sample_point_in_cell(
            merged.geometry.iloc[idx],
            study_geom_proj,
            placed_pts_proj,
            rng=rng,
        )
        placed_pts_proj.append(pt)

    pts_wgs = gpd.GeoSeries(placed_pts_proj, crs=CRS_PROJECTED).to_crs(CRS_GEOGRAPHIC)

    records: list[dict[str, Any]] = []
    for i, (cell_idx, pt_wgs) in enumerate(zip(chosen_indices, pts_wgs), start=1):
        row = merged.iloc[cell_idx]
        is_dc = bool(rng.random() < 0.45)
        charger_type = "DC" if is_dc else "AC"
        power_kw = float(rng.choice([50.0, 60.0, 120.0]) if is_dc else rng.choice([7.4, 22.0]))
        operator = str(DEMO_OPERATORS[(i - 1) % len(DEMO_OPERATORS)])

        records.append(
            {
                "station_id": f"SYN_STN_{i:03d}",
                "station_name": f"SYNTHETIC Charger {i:02d} ({row['zone_type']})",
                "latitude": round(float(pt_wgs.y), 6),
                "longitude": round(float(pt_wgs.x), 6),
                "charger_type": charger_type,
                "power_kw": power_kw,
                "operator": operator,
                "operational_status": "SIMULATED_OPERATIONAL",
                "associated_cell_id": str(row["cell_id"]),
                "record_type": "SYNTHETIC_DEMO_STATION",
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
