"""Integrated multi-stage Tumakuru GIS Folium map builder for ChargeMap."""

from __future__ import annotations

from typing import Any

import folium
import geopandas as gpd
import pandas as pd

from src.geospatial.spatial_helpers import ensure_crs
from src.utils.constants import CRS_GEOGRAPHIC
from src.visualization.clustering_map import get_cluster_color
from src.visualization.coverage_map import (
    COVERED_BORDER,
    COVERED_COLOR,
    EXISTING_STN_COLOR,
    NEWLY_COVERED_COLOR,
    SELECTED_CAND_COLOR,
    UNCOVERED_BORDER,
    UNCOVERED_COLOR,
    _add_legend_box,
    _resolve_map_center,
)
from src.visualization.distance_similarity_map import _add_dark_osm_basemap
from src.workflow.workflow_models import (
    STATUS_COMPLETED,
    STATUS_COMPLETED_WITH_WARNINGS,
    IntegratedWorkflowRun,
)


def _stage_valid(run: IntegratedWorkflowRun, stage_name: str) -> bool:
    meta = run.stage_meta.get(stage_name)
    return meta is not None and meta.status in (STATUS_COMPLETED, STATUS_COMPLETED_WITH_WARNINGS)


def build_integrated_workflow_map(
    run: IntegratedWorkflowRun,
    show_boundary: bool = True,
    show_demand: bool = False,
    show_clusters: bool = False,
    show_underserved: bool = True,
    show_opt_transitions: bool = True,
    show_stations: bool = True,
    show_candidates: bool = True,
    show_selected_candidates: bool = True,
    show_roads: bool = False,
    focus_cell_id: str | None = None,
    focus_candidate_id: str | None = None,
    zoom_start: int = 12,
) -> folium.Map:
    """
    Build the unified Tumakuru GIS integrated map combining only validated, non-stale
    outputs from Master Data, Clustering, Coverage, and MCLP Optimization.
    """
    master = run.master_data
    if master is None:
        m = folium.Map(location=[13.3401, 77.1006], zoom_start=zoom_start, tiles=None)
        _add_dark_osm_basemap(m)
        return m

    gdf_wgs = ensure_crs(master.grid_demand_gdf.copy(), CRS_GEOGRAPHIC)
    focus_lat: float | None = None
    focus_lon: float | None = None
    if focus_cell_id:
        hit = gdf_wgs[gdf_wgs["cell_id"].astype(str) == str(focus_cell_id)]
        if len(hit) > 0:
            focus_lat = float(hit.iloc[0]["latitude"])
            focus_lon = float(hit.iloc[0]["longitude"])
            zoom_start = max(zoom_start, 13)
    elif focus_candidate_id:
        c_hit = master.candidates_gdf[master.candidates_gdf["candidate_id"].astype(str) == str(focus_candidate_id)]
        if len(c_hit) > 0:
            focus_lat = float(c_hit.iloc[0]["latitude"])
            focus_lon = float(c_hit.iloc[0]["longitude"])
            zoom_start = max(zoom_start, 13)

    clat, clon = _resolve_map_center(master.boundary_gdf, gdf_wgs, focus_lat, focus_lon)
    m = folium.Map(location=[clat, clon], zoom_start=zoom_start, tiles=None, control_scale=True)
    _add_dark_osm_basemap(m)
    legend_items: list[str] = []

    if show_roads and master.roads_gdf is not None and len(master.roads_gdf) > 0:
        r_wgs = ensure_crs(master.roads_gdf, CRS_GEOGRAPHIC)
        major = r_wgs[r_wgs["highway_type"].isin({"motorway", "trunk", "primary", "secondary", "tertiary"})]
        if len(major) > 0:
            folium.GeoJson(
                major[["road_id", "road_name", "highway_type", "geometry"]].to_json(),
                name="OSM Arterial Roads",
                style_function=lambda _: {"color": "#334155", "weight": 1.2, "opacity": 0.6},
            ).add_to(m)

    if show_boundary and master.boundary_gdf is not None and len(master.boundary_gdf) > 0:
        b_wgs = ensure_crs(master.boundary_gdf, CRS_GEOGRAPHIC)
        folium.GeoJson(
            b_wgs[["boundary_id", "name", "geometry"]].to_json(),
            name="Verified Study Boundary",
            style_function=lambda _: {
                "color": "#00e5ff",
                "weight": 2.0,
                "dashArray": "6 4",
                "fillColor": "#00e5ff",
                "fillOpacity": 0.02,
            },
        ).add_to(m)
        legend_items.append(
            '<div><span style="display:inline-block;width:12px;height:2px;background:#00e5ff;margin-right:6px;"></span>Study Boundary</div>'
        )

    # Enrich cell GeoDataFrame with validated downstream fields only
    clu_valid = run.clustering_result is not None and _stage_valid(run, "clustering")
    cov_valid = run.coverage_result is not None and _stage_valid(run, "coverage")
    opt_valid = run.optimization_result is not None and _stage_valid(run, "optimization")

    if clu_valid and run.clustering_result is not None:
        gdf_wgs = gdf_wgs.merge(
            run.clustering_result.assignments_df[["cell_id", "cluster_id", "cluster_label"]],
            on="cell_id",
            how="left",
        )
    if cov_valid and run.coverage_result is not None:
        gdf_wgs = gdf_wgs.merge(
            run.coverage_result.evaluation.cell_results_df[
                ["cell_id", "nearest_station_id", "nearest_distance_km", "coverage_status"]
            ],
            on="cell_id",
            how="left",
        )
    if opt_valid and run.optimization_result is not None:
        gdf_wgs = gdf_wgs.merge(
            run.optimization_result.run_bundle.demand_assignments_df[
                ["cell_id", "coverage_transition", "covering_selected_candidates"]
            ],
            on="cell_id",
            how="left",
        )

    # Demand choropleth layer (if toggled and clusters/transitions disabled or layered)
    if show_demand and "demand_weight" in gdf_wgs.columns:
        max_w = max(float(gdf_wgs["demand_weight"].max()), 1.0)
        folium.GeoJson(
            gdf_wgs[["cell_id", "zone_type", "demand_weight", "geometry"]].to_json(),
            name="EV Demand Weight (SYNTHETIC)",
            style_function=lambda feat, mw=max_w: {
                "color": "#38bdf8",
                "weight": 0.6,
                "fillColor": "#0ea5e9",
                "fillOpacity": 0.15 + 0.50 * min(1.0, float(feat["properties"].get("demand_weight") or 0.0) / mw),
            },
            tooltip=folium.GeoJsonTooltip(fields=["cell_id", "zone_type", "demand_weight"], aliases=["Cell:", "Zone:", "Weight:"]),
        ).add_to(m)

    # Clusters layer (strictly gated by valid non-stale clustering result)
    if show_clusters and clu_valid and "cluster_id" in gdf_wgs.columns:
        folium.GeoJson(
            gdf_wgs[["cell_id", "cluster_id", "cluster_label", "demand_weight", "geometry"]].to_json(),
            name=f"Clusters ({run.clustering_result.algorithm})",
            style_function=lambda feat: {
                "color": get_cluster_color(int(feat["properties"].get("cluster_id", -1))),
                "weight": 0.9,
                "fillColor": get_cluster_color(int(feat["properties"].get("cluster_id", -1))),
                "fillOpacity": 0.34,
            },
            tooltip=folium.GeoJsonTooltip(fields=["cell_id", "cluster_label", "demand_weight"], aliases=["Cell:", "Cluster:", "Weight:"]),
        ).add_to(m)
        legend_items.append(
            f'<div><span style="display:inline-block;width:11px;height:11px;border:1px solid #00e5ff;margin-right:6px;"></span>Clusters ({run.clustering_result.n_clusters})</div>'
        )

    # Optimization transitions or baseline coverage layer
    if show_opt_transitions and opt_valid and "coverage_transition" in gdf_wgs.columns:
        trans_colors = {
            "Newly Covered (Optimized)": (NEWLY_COVERED_COLOR, "#059669", 0.58),
            "Already Covered (Baseline)": (COVERED_COLOR, COVERED_BORDER, 0.22),
            "Still Uncovered": (UNCOVERED_COLOR, UNCOVERED_BORDER, 0.44),
        }
        tt_cols = [c for c in ("cell_id", "coverage_transition", "demand_weight", "covering_selected_candidates") if c in gdf_wgs.columns]
        folium.GeoJson(
            gdf_wgs[tt_cols + ["geometry"]].to_json(),
            name="MCLP Coverage Transitions",
            style_function=lambda feat: {
                "fillColor": trans_colors.get(feat["properties"].get("coverage_transition", ""), ("#64748b", "#94a3b8", 0.25))[0],
                "color": trans_colors.get(feat["properties"].get("coverage_transition", ""), ("#64748b", "#94a3b8", 0.25))[1],
                "weight": 1.0,
                "fillOpacity": trans_colors.get(feat["properties"].get("coverage_transition", ""), ("#64748b", "#94a3b8", 0.25))[2],
            },
            tooltip=folium.GeoJsonTooltip(fields=tt_cols, aliases=[f"{c}:" for c in tt_cols]),
        ).add_to(m)
        legend_items.extend(
            [
                f'<div><span style="display:inline-block;width:11px;height:11px;background:{NEWLY_COVERED_COLOR};margin-right:6px;"></span>Newly Covered (MCLP)</div>',
                f'<div><span style="display:inline-block;width:11px;height:11px;background:{COVERED_COLOR};margin-right:6px;"></span>Baseline Covered</div>',
                f'<div><span style="display:inline-block;width:11px;height:11px;background:{UNCOVERED_COLOR};margin-right:6px;"></span>Still Uncovered</div>',
            ]
        )
    elif show_underserved and cov_valid and "coverage_status" in gdf_wgs.columns:
        tt_cols = [c for c in ("cell_id", "coverage_status", "nearest_station_id", "nearest_distance_km", "demand_weight") if c in gdf_wgs.columns]
        folium.GeoJson(
            gdf_wgs[tt_cols + ["geometry"]].to_json(),
            name="Baseline Coverage Status",
            style_function=lambda feat: {
                "fillColor": COVERED_COLOR if feat["properties"].get("coverage_status") == "COVERED" else UNCOVERED_COLOR,
                "color": COVERED_BORDER if feat["properties"].get("coverage_status") == "COVERED" else UNCOVERED_BORDER,
                "weight": 0.9,
                "fillOpacity": 0.34 if feat["properties"].get("coverage_status") == "COVERED" else 0.44,
            },
            tooltip=folium.GeoJsonTooltip(fields=tt_cols, aliases=[f"{c}:" for c in tt_cols]),
        ).add_to(m)
        legend_items.extend(
            [
                f'<div><span style="display:inline-block;width:11px;height:11px;background:{COVERED_COLOR};margin-right:6px;"></span>Baseline Covered</div>',
                f'<div><span style="display:inline-block;width:11px;height:11px;background:{UNCOVERED_COLOR};margin-right:6px;"></span>Underserved Cells</div>',
            ]
        )

    if focus_cell_id:
        sel_c = gdf_wgs[gdf_wgs["cell_id"].astype(str) == str(focus_cell_id)]
        if len(sel_c) > 0:
            folium.GeoJson(
                sel_c[["cell_id", "geometry"]].to_json(),
                name=f"Focused Cell ({focus_cell_id})",
                style_function=lambda _: {"color": "#ffffff", "weight": 3.0, "fillColor": "#fde047", "fillOpacity": 0.45},
            ).add_to(m)

    # Stations
    if show_stations and len(master.stations_gdf) > 0:
        st_wgs = ensure_crs(master.stations_gdf, CRS_GEOGRAPHIC)
        fg_st = folium.FeatureGroup(name="Existing Stations (SYNTHETIC)", show=True)
        for _, r in st_wgs.iterrows():
            folium.CircleMarker(
                location=[float(r["latitude"]), float(r["longitude"])],
                radius=6.5,
                color="#ffffff",
                weight=2,
                fill=True,
                fill_color=EXISTING_STN_COLOR,
                fill_opacity=0.95,
                tooltip=f"[EXISTING SYNTHETIC] {r['station_id']}",
            ).add_to(fg_st)
        fg_st.add_to(m)
        legend_items.append(
            f'<div><span style="display:inline-block;width:10px;height:10px;background:{EXISTING_STN_COLOR};border:1.5px solid #fff;border-radius:50%;margin-right:6px;"></span>Existing Stations</div>'
        )

    # Candidates & Selected MCLP Candidates
    sel_cand_set = set(run.optimization_result.selected_candidate_ids) if (opt_valid and run.optimization_result) else set()
    if (show_candidates or (show_selected_candidates and sel_cand_set)) and len(master.candidates_gdf) > 0:
        c_wgs = ensure_crs(master.candidates_gdf, CRS_GEOGRAPHIC)
        fg_cand = folium.FeatureGroup(name="Candidate Sites (SYNTHETIC)", show=True)
        for _, r in c_wgs.iterrows():
            cid = str(r["candidate_id"])
            is_sel = cid in sel_cand_set
            is_foc = focus_candidate_id is not None and cid == str(focus_candidate_id)
            if is_sel and not show_selected_candidates:
                continue
            if not is_sel and not show_candidates:
                continue
            folium.CircleMarker(
                location=[float(r["latitude"]), float(r["longitude"])],
                radius=9.5 if is_foc else (8.0 if is_sel else 4.2),
                color="#00e5ff" if is_foc else ("#ffffff" if is_sel else "#f59e0b"),
                weight=2.8 if is_foc else (2.0 if is_sel else 1.2),
                fill=True,
                fill_color=SELECTED_CAND_COLOR if is_sel else "#0b131d",
                fill_opacity=0.96 if is_sel else 0.72,
                tooltip=f"[{'MCLP SELECTED ' if is_sel else ''}SYNTHETIC CANDIDATE] {cid}",
            ).add_to(fg_cand)
        fg_cand.add_to(m)
        if sel_cand_set and show_selected_candidates:
            legend_items.append(
                f'<div><span style="display:inline-block;width:10px;height:10px;background:{SELECTED_CAND_COLOR};border:1.5px solid #fff;border-radius:50%;margin-right:6px;"></span>Selected MCLP ({len(sel_cand_set)})</div>'
            )
        if show_candidates:
            legend_items.append(
                '<div><span style="display:inline-block;width:9px;height:9px;border:1.5px solid #f59e0b;border-radius:50%;margin-right:6px;"></span>Other Candidates</div>'
            )

    folium.LayerControl(collapsed=True).add_to(m)
    _add_legend_box(m, "Integrated GIS (SYNTHETIC EV)", legend_items)
    return m
