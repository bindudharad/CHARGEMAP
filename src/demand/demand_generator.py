"""Spatially coherent synthetic EV demand generator with reproducible hotspot anchors."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely import STRtree
from shapely.geometry import Point

from src.demand.demand_scoring import DemandScoringSummary, compute_demand_scores
from src.geospatial.spatial_helpers import ensure_crs
from src.utils.constants import (
    CRS_GEOGRAPHIC,
    CRS_PROJECTED,
    DEFAULT_DEMAND_THRESHOLDS,
    DEFAULT_DEMAND_WEIGHTS,
    DEFAULT_RANDOM_SEED,
    SYNTHETIC_DATA_ORIGIN,
)

FEATURE_COLUMNS = (
    "ev_demand_proxy",
    "population_proxy",
    "commercial_activity",
    "employment_activity",
    "institutional_activity",
    "transport_activity",
    "road_accessibility",
)


@dataclass
class SyntheticDemandResult:
    """Output bundle from synthetic EV demand generation."""

    demand_df: pd.DataFrame
    anchors: list[dict[str, Any]]
    scoring_summary: DemandScoringSummary
    used_road_network: bool


def _generate_synthetic_anchors(
    grid_proj: gpd.GeoDataFrame,
    grid_wgs: gpd.GeoDataFrame,
    rng: np.random.Generator,
) -> list[dict[str, Any]]:
    """Place 5 explicitly labelled SYNTHETIC HOTSPOT ANCHORS inside valid grid cells."""
    minx, miny, maxx, maxy = grid_proj.total_bounds
    cx = 0.5 * (minx + maxx)
    cy = 0.5 * (miny + maxy)
    dx = max(maxx - minx, 250.0)
    dy = max(maxy - miny, 250.0)

    # Target relative offsets (kept inside core study extent) with small seeded jitter
    anchor_specs = [
        ("SYN_ANCHOR_1", "Primary Synthetic Commercial & EV Hub", 0.0, 0.0, "Commercial"),
        ("SYN_ANCHOR_2", "Secondary Synthetic Growth & Transit Hub", 0.24, 0.20, "Transport corridor"),
        ("SYN_ANCHOR_3", "Synthetic Institutional & Campus Hub", -0.22, 0.20, "Institutional"),
        ("SYN_ANCHOR_4", "Synthetic Industrial & Logistics Hub", 0.24, -0.24, "Industrial"),
        ("SYN_ANCHOR_5", "Synthetic High-Density Residential Hub", -0.24, -0.18, "Residential"),
    ]

    rep_points_proj = grid_proj.geometry.representative_point()
    rep_points_wgs = gpd.GeoSeries(rep_points_proj, crs=CRS_PROJECTED).to_crs(CRS_GEOGRAPHIC)

    used_indices: set[int] = set()
    anchors: list[dict[str, Any]] = []

    for anchor_id, role, rx, ry, dominant_zone in anchor_specs:
        jitter_x = float(rng.uniform(-0.04, 0.04)) * dx
        jitter_y = float(rng.uniform(-0.04, 0.04)) * dy
        target = Point(cx + rx * dx + jitter_x, cy + ry * dy + jitter_y)

        dists = np.array([pt.distance(target) for pt in rep_points_proj])
        order = np.argsort(dists)
        chosen_idx = int(order[0])
        for candidate_idx in order:
            idx_int = int(candidate_idx)
            if idx_int not in used_indices or len(used_indices) >= len(grid_proj):
                chosen_idx = idx_int
                break
        used_indices.add(chosen_idx)

        pt_proj = rep_points_proj.iloc[chosen_idx]
        pt_wgs = rep_points_wgs.iloc[chosen_idx]
        anchors.append(
            {
                "anchor_id": anchor_id,
                "anchor_role": role,
                "dominant_zone": dominant_zone,
                "cell_id": str(grid_proj.iloc[chosen_idx]["cell_id"]),
                "x_utm": float(pt_proj.x),
                "y_utm": float(pt_proj.y),
                "latitude": round(float(pt_wgs.y), 6),
                "longitude": round(float(pt_wgs.x), 6),
                "data_origin": "SYNTHETIC_HOTSPOT_ANCHOR",
            }
        )
    return anchors


def _compute_road_accessibility_scores(
    cell_points_proj: list[Point],
    roads_gdf: gpd.GeoDataFrame | None,
    anchor_decay_max: np.ndarray,
    rng: np.random.Generator,
) -> tuple[np.ndarray, bool]:
    """Compute 0-100 road accessibility from projected OSM road proximity or spatial proxy."""
    if roads_gdf is not None and len(roads_gdf) > 0:
        roads_proj = ensure_crs(roads_gdf, CRS_PROJECTED)
        geoms = [g for g in roads_proj.geometry if g is not None and not g.is_empty]
        if geoms:
            tree = STRtree(geoms)
            nearest_idxs = tree.nearest(cell_points_proj)
            road_dists = np.array(
                [pt.distance(geoms[int(idx)]) for pt, idx in zip(cell_points_proj, nearest_idxs)],
                dtype=float,
            )
            base = 92.0 * np.exp(-road_dists / 320.0) + 6.0
            noise = rng.normal(0.0, 3.0, size=len(cell_points_proj))
            return np.clip(np.round(base + noise, 2), 0.0, 100.0), True

    # Fallback when road data is unavailable: smooth spatial centrality + noise
    base = 28.0 + 58.0 * anchor_decay_max
    noise = rng.normal(0.0, 4.5, size=len(cell_points_proj))
    return np.clip(np.round(base + noise, 2), 0.0, 100.0), False


def generate_synthetic_demand(
    grid_gdf: gpd.GeoDataFrame,
    roads_gdf: gpd.GeoDataFrame | None = None,
    seed: int = DEFAULT_RANDOM_SEED,
    scenario_id: str = "TUMAKURU_SYN_BASE",
    weights: dict[str, float] | None = None,
    low_max: float = DEFAULT_DEMAND_THRESHOLDS["low_max"],
    medium_max: float = DEFAULT_DEMAND_THRESHOLDS["medium_max"],
) -> SyntheticDemandResult:
    """
    Generate spatially coherent SYNTHETIC EV demand records for every grid cell.

    Produces one record per grid cell using projected EPSG:32643 distance-decay from
    SYNTHETIC HOTSPOT ANCHORS, zone-type profiles, and configurable weighted scoring.
    """
    if grid_gdf is None or len(grid_gdf) == 0:
        raise ValueError("Cannot generate synthetic demand: grid_gdf is empty.")

    rng = np.random.default_rng(int(seed))
    grid_wgs = ensure_crs(grid_gdf, CRS_GEOGRAPHIC).reset_index(drop=True)
    grid_proj = ensure_crs(grid_wgs, CRS_PROJECTED).reset_index(drop=True)

    anchors = _generate_synthetic_anchors(grid_proj, grid_wgs, rng)

    minx, miny, maxx, maxy = grid_proj.total_bounds
    study_diag = math.hypot(max(maxx - minx, 250.0), max(maxy - miny, 250.0))
    decay_scale_m = max(420.0, 0.21 * study_diag)

    cell_points_proj = [
        geom.centroid if geom.covers(geom.centroid) else geom.representative_point()
        for geom in grid_proj.geometry
    ]
    cell_points_wgs = gpd.GeoSeries(cell_points_proj, crs=CRS_PROJECTED).to_crs(CRS_GEOGRAPHIC)
    n_cells = len(cell_points_proj)

    # Distance-decay matrix: shape (n_cells, 5)
    decay_matrix = np.zeros((n_cells, len(anchors)), dtype=float)
    for j, anchor in enumerate(anchors):
        ax, ay = anchor["x_utm"], anchor["y_utm"]
        dists = np.array(
            [math.hypot(pt.x - ax, pt.y - ay) for pt in cell_points_proj],
            dtype=float,
        )
        decay_matrix[:, j] = np.exp(-((dists / decay_scale_m) ** 2))

    # Anchor influence weights
    d_comm_primary = decay_matrix[:, 0]
    d_transit_sec = decay_matrix[:, 1]
    d_inst = decay_matrix[:, 2]
    d_ind = decay_matrix[:, 3]
    d_res = decay_matrix[:, 4]
    d_max = np.max(decay_matrix, axis=1)

    road_acc, used_roads = _compute_road_accessibility_scores(
        cell_points_proj=cell_points_proj,
        roads_gdf=roads_gdf,
        anchor_decay_max=d_max,
        rng=rng,
    )

    # Spatially coherent zone_type assignment
    zone_types: list[str] = []
    for i in range(n_cells):
        scores_by_zone = {
            "Commercial": 1.15 * d_comm_primary[i] + 0.35 * d_transit_sec[i],
            "Transport corridor": 1.05 * d_transit_sec[i] + 0.004 * road_acc[i],
            "Institutional": 1.10 * d_inst[i],
            "Industrial": 1.10 * d_ind[i],
            "Residential": 1.05 * d_res[i] + 0.25,
        }
        sorted_zones = sorted(scores_by_zone.items(), key=lambda kv: kv[1], reverse=True)
        top_zone, top_val = sorted_zones[0]
        second_val = sorted_zones[1][1]
        # Mixed use emerges organically where multiple activity gradients overlap strongly
        if top_val > 0.45 and (top_val - second_val) < 0.14:
            zone_types.append("Mixed use")
        else:
            zone_types.append(top_zone)

    # Base spatially smooth features (0-100)
    ev_base = 12.0 + 52.0 * d_comm_primary + 44.0 * d_transit_sec + 20.0 * d_res + 0.18 * road_acc
    pop_base = 15.0 + 56.0 * d_res + 38.0 * d_comm_primary + 22.0 * d_inst
    comm_base = 8.0 + 68.0 * d_comm_primary + 42.0 * d_transit_sec + 12.0 * d_res
    emp_base = 12.0 + 46.0 * d_comm_primary + 48.0 * d_ind + 32.0 * d_inst
    inst_base = 8.0 + 68.0 * d_inst + 18.0 * d_comm_primary
    trans_base = 10.0 + 62.0 * d_transit_sec + 26.0 * d_ind + 0.25 * road_acc

    zone_offsets = {
        "Commercial": (10.0, 2.0, 14.0, 8.0, -2.0, 6.0),
        "Transport corridor": (11.0, 0.0, 6.0, 2.0, -4.0, 16.0),
        "Institutional": (4.0, 4.0, -2.0, 8.0, 16.0, 2.0),
        "Industrial": (2.0, -6.0, -4.0, 14.0, -6.0, 10.0),
        "Residential": (3.0, 14.0, -4.0, -2.0, 2.0, -2.0),
        "Mixed use": (9.0, 9.0, 9.0, 7.0, 5.0, 6.0),
    }

    for idx, ztype in enumerate(zone_types):
        o_ev, o_pop, o_comm, o_emp, o_inst, o_trans = zone_offsets[ztype]
        ev_base[idx] += o_ev
        pop_base[idx] += o_pop
        comm_base[idx] += o_comm
        emp_base[idx] += o_emp
        inst_base[idx] += o_inst
        trans_base[idx] += o_trans

    def _finalize(arr: np.ndarray, sigma: float = 4.0) -> np.ndarray:
        noisy = arr + rng.normal(0.0, sigma, size=n_cells)
        return np.clip(np.round(noisy, 2), 0.0, 100.0)

    df = pd.DataFrame(
        {
            "cell_id": grid_wgs["cell_id"].astype(str).tolist(),
            "latitude": [round(float(pt.y), 6) for pt in cell_points_wgs],
            "longitude": [round(float(pt.x), 6) for pt in cell_points_wgs],
            "zone_type": zone_types,
            "ev_demand_proxy": _finalize(ev_base, 3.8),
            "population_proxy": _finalize(pop_base, 4.2),
            "commercial_activity": _finalize(comm_base, 4.0),
            "employment_activity": _finalize(emp_base, 4.0),
            "institutional_activity": _finalize(inst_base, 4.0),
            "transport_activity": _finalize(trans_base, 4.0),
            "road_accessibility": road_acc,
        }
    )

    scored_df, summary = compute_demand_scores(
        df,
        weights=weights or DEFAULT_DEMAND_WEIGHTS,
        normalize_weights=True,
        low_max=low_max,
        medium_max=medium_max,
    )

    scored_df["data_origin"] = SYNTHETIC_DATA_ORIGIN
    scored_df["scenario_id"] = str(scenario_id)
    scored_df["random_seed"] = int(seed)

    ordered_cols = [
        "cell_id",
        "latitude",
        "longitude",
        "zone_type",
        "ev_demand_proxy",
        "population_proxy",
        "commercial_activity",
        "employment_activity",
        "institutional_activity",
        "transport_activity",
        "road_accessibility",
        "demand_score",
        "demand_category",
        "data_origin",
        "scenario_id",
        "random_seed",
    ]
    return SyntheticDemandResult(
        demand_df=scored_df[ordered_cols],
        anchors=anchors,
        scoring_summary=summary,
        used_road_network=used_roads,
    )
