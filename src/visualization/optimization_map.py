"""Interactive dark-cyan Tumakuru GIS Folium maps for Optimal Charging Location Studio."""

from __future__ import annotations

from typing import Sequence

import folium
import geopandas as gpd
import pandas as pd

from src.geospatial.spatial_helpers import ensure_crs
from src.optimization.optimization_data import OptimizationWorkspace
from src.optimization.solution_validator import OptimizationRunBundle
from src.utils.constants import CRS_GEOGRAPHIC
from src.visualization.coverage_map import (
    COVERED_BORDER,
    EXISTING_STN_COLOR,
    NEWLY_COVERED_COLOR,
    SELECTED_CAND_COLOR,
    UNCOVERED_BORDER,
    UNCOVERED_COLOR,
    _add_legend_box,
    _resolve_map_center,
)
from src.visualization.distance_similarity_map import _add_dark_osm_basemap


def build_candidate_evaluation_map(
    opt_ws: OptimizationWorkspace,
    candidate_assessment_df: pd.DataFrame,
    selected_ids: Sequence[str] = (),
    baseline_covered_ids: Sequence[str] = (),
    threshold_km: float = 2.0,
    show_roads: bool = False,
    show_catchment_circles: bool = False,
    zoom_start: int = 12,
) -> folium.Map:
    """
    Display Tumakuru study boundary, baseline demand status, existing synthetic stations,
    and all candidate locations sized/colored by independent newly coverable demand weight.
    """
    center_lat, center_lon = _resolve_map_center(opt_ws.boundary_gdf, opt_ws.demand_gdf)
    m = folium.Map(location=[center_lat, center_lon], zoom_start=zoom_start, tiles=None, control_scale=True)
    _add_dark_osm_basemap(m)

    if opt_ws.boundary_gdf is not None and len(opt_ws.boundary_gdf) > 0:
        b_wgs = ensure_crs(opt_ws.boundary_gdf, CRS_GEOGRAPHIC)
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

    if show_roads and opt_ws.roads_gdf is not None and len(opt_ws.roads_gdf) > 0:
        r_wgs = ensure_crs(opt_ws.roads_gdf[["geometry"]].copy(), CRS_GEOGRAPHIC)
        r_wgs["geometry"] = r_wgs.geometry.simplify(0.00015, preserve_topology=True)
        folium.GeoJson(
            r_wgs.to_json(),
            name="OSM Road Network",
            style_function=lambda _: {"color": "#38bdf8", "weight": 1.0, "opacity": 0.35},
            show=True,
        ).add_to(m)

    base_cov_set = {str(x) for x in baseline_covered_ids}
    grid_wgs = ensure_crs(opt_ws.demand_gdf.copy(), CRS_GEOGRAPHIC)
    grid_wgs["baseline_status"] = grid_wgs["cell_id"].astype(str).apply(
        lambda cid: "Baseline Covered" if cid in base_cov_set else "Baseline Uncovered"
    )
    fg_cells = folium.FeatureGroup(name="Demand Grid (Baseline Status)", show=True)
    folium.GeoJson(
        grid_wgs[["cell_id", "zone_type", "demand_score", "baseline_status", "geometry"]].to_json(),
        style_function=lambda feat: {
            "color": COVERED_BORDER if feat["properties"]["baseline_status"] == "Baseline Covered" else UNCOVERED_BORDER,
            "weight": 0.7,
            "fillColor": "#0284c7" if feat["properties"]["baseline_status"] == "Baseline Covered" else UNCOVERED_COLOR,
            "fillOpacity": 0.20 if feat["properties"]["baseline_status"] == "Baseline Covered" else 0.36,
        },
        tooltip=folium.GeoJsonTooltip(
            fields=["cell_id", "baseline_status", "zone_type", "demand_score"],
            aliases=["Cell ID:", "Baseline:", "Zone (SYNTHETIC):", "Demand Score:"],
        ),
    ).add_to(fg_cells)
    fg_cells.add_to(m)

    # Existing stations
    fg_stn = folium.FeatureGroup(name="Existing Stations (SYNTHETIC)", show=True)
    for _, s in opt_ws.stations_gdf.iterrows():
        folium.CircleMarker(
            location=[float(s["latitude"]), float(s["longitude"])],
            radius=6.5,
            color="#ffffff",
            weight=1.6,
            fill=True,
            fill_color=EXISTING_STN_COLOR,
            fill_opacity=0.95,
            tooltip=f"Existing {s['station_id']} (SYNTHETIC · {s.get('station_name', '')})",
        ).add_to(fg_stn)
    fg_stn.add_to(m)

    # All candidates colored by newly coverable demand or selected state
    sel_set = {str(c) for c in selected_ids}
    max_new_w = max(float(candidate_assessment_df["newly_coverable_weight"].max()), 1.0)
    fg_cand = folium.FeatureGroup(name="Candidate Sites (SYNTHETIC)", show=True)

    for _, row in candidate_assessment_df.iterrows():
        cid = str(row["candidate_id"])
        lat, lon = float(row["latitude"]), float(row["longitude"])
        is_sel = cid in sel_set
        is_elig = bool(row["is_eligible"])
        new_w = float(row["newly_coverable_weight"])
        ratio = new_w / max_new_w

        if is_sel:
            fill_col, border_col, rad = SELECTED_CAND_COLOR, "#0f172a", 8.5
        elif not is_elig:
            fill_col, border_col, rad = "#64748b", "#ef4444", 5.0
        elif ratio >= 0.65:
            fill_col, border_col, rad = "#00e5ff", "#0f172a", 7.0
        else:
            fill_col, border_col, rad = "#f59e0b", "#0f172a", 5.5

        tip = (
            f"Candidate {cid} ({row['eligibility_status']}) | "
            f"New cells: {row['newly_coverable_cells']} | "
            f"New weight: {new_w:,.1f} | "
            f"Nearest station: {row.get('nearest_existing_station_m', 'N/A')} m"
        )
        if show_catchment_circles and (is_sel or ratio >= 0.65):
            folium.Circle(
                location=[lat, lon],
                radius=float(threshold_km) * 1000.0,
                color=fill_col,
                weight=1.2,
                dash_array="4 4",
                fill=False,
            ).add_to(fg_cand)

        folium.CircleMarker(
            location=[lat, lon],
            radius=rad,
            color=border_col,
            weight=1.8 if is_sel else 1.2,
            fill=True,
            fill_color=fill_col,
            fill_opacity=0.95 if is_elig else 0.6,
            tooltip=tip,
        ).add_to(fg_cand)
    fg_cand.add_to(m)

    folium.LayerControl(collapsed=True).add_to(m)
    _add_legend_box(
        m,
        "Candidate Evaluation (SYNTHETIC)",
        [
            f"<span style='color:{EXISTING_STN_COLOR};'>●</span> Existing Stations (SYNTHETIC)<br/>",
            "<span style='color:#00e5ff;'>●</span> High-Impact Candidate<br/>",
            "<span style='color:#f59e0b;'>●</span> Other Eligible Candidate<br/>",
            f"<span style='color:{UNCOVERED_COLOR};'>■</span> Baseline Uncovered Cell<br/>",
            "<span style='color:#0284c7;'>■</span> Baseline Covered Cell",
        ],
    )
    return m


def build_optimized_infrastructure_map(
    opt_ws: OptimizationWorkspace,
    bundle: OptimizationRunBundle,
    show_unselected_candidates: bool = True,
    show_roads: bool = False,
    show_selected_radii: bool = True,
    zoom_start: int = 12,
) -> folium.Map:
    """
    Display existing stations vs MCLP selected candidates (distinct markers), newly covered
    cells, already covered baseline cells, and remaining uncovered demand cells.
    """
    center_lat, center_lon = _resolve_map_center(opt_ws.boundary_gdf, opt_ws.demand_gdf)
    m = folium.Map(location=[center_lat, center_lon], zoom_start=zoom_start, tiles=None, control_scale=True)
    _add_dark_osm_basemap(m)

    if opt_ws.boundary_gdf is not None and len(opt_ws.boundary_gdf) > 0:
        b_wgs = ensure_crs(opt_ws.boundary_gdf, CRS_GEOGRAPHIC)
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

    if show_roads and opt_ws.roads_gdf is not None and len(opt_ws.roads_gdf) > 0:
        r_wgs = ensure_crs(opt_ws.roads_gdf[["geometry"]].copy(), CRS_GEOGRAPHIC)
        r_wgs["geometry"] = r_wgs.geometry.simplify(0.00015, preserve_topology=True)
        folium.GeoJson(
            r_wgs.to_json(),
            name="OSM Road Network",
            style_function=lambda _: {"color": "#38bdf8", "weight": 1.0, "opacity": 0.35},
        ).add_to(m)

    # Merge coverage transition directly onto geometry
    grid_wgs = ensure_crs(opt_ws.demand_gdf[["cell_id", "zone_type", "geometry"]].copy(), CRS_GEOGRAPHIC)
    merged = grid_wgs.merge(
        bundle.demand_assignments_df[
            ["cell_id", "demand_weight_used", "coverage_transition", "covering_selected_candidates"]
        ],
        on="cell_id",
        how="inner",
    )

    color_map = {
        "Already Covered (Baseline)": ("#0284c7", "#38bdf8", 0.25),
        "Newly Covered (Optimized)": (NEWLY_COVERED_COLOR, "#059669", 0.62),
        "Still Uncovered": (UNCOVERED_COLOR, UNCOVERED_BORDER, 0.45),
    }

    fg_cells = folium.FeatureGroup(name="Coverage Transition Cells", show=True)
    folium.GeoJson(
        merged.to_json(),
        style_function=lambda feat: {
            "fillColor": color_map.get(feat["properties"]["coverage_transition"], ("#64748b", "#94a3b8", 0.3))[0],
            "color": color_map.get(feat["properties"]["coverage_transition"], ("#64748b", "#94a3b8", 0.3))[1],
            "weight": 1.1 if feat["properties"]["coverage_transition"] == "Newly Covered (Optimized)" else 0.7,
            "fillOpacity": color_map.get(feat["properties"]["coverage_transition"], ("#64748b", "#94a3b8", 0.3))[2],
        },
        tooltip=folium.GeoJsonTooltip(
            fields=["cell_id", "coverage_transition", "zone_type", "demand_weight_used", "covering_selected_candidates"],
            aliases=["Cell ID:", "Status:", "Zone (SYNTHETIC):", "Demand Weight:", "Covering Selected Site(s):"],
        ),
    ).add_to(fg_cells)
    fg_cells.add_to(m)

    # Optional coverage threshold rings around selected new stations
    sel_set = set(bundle.model_result.selected_candidate_ids)
    r_m = float(bundle.metadata["threshold_km"]) * 1000.0

    # Unselected candidates (muted slate/amber)
    if show_unselected_candidates:
        fg_unsel = folium.FeatureGroup(name="Unselected Candidates (SYNTHETIC)", show=True)
        for _, row in bundle.candidate_assessment_df.iterrows():
            cid = str(row["candidate_id"])
            if cid in sel_set:
                continue
            folium.CircleMarker(
                location=[float(row["latitude"]), float(row["longitude"])],
                radius=4.0,
                color="#94a3b8",
                weight=1.0,
                fill=True,
                fill_color="#475569",
                fill_opacity=0.65,
                tooltip=f"Unselected {cid} ({row['eligibility_status']})",
            ).add_to(fg_unsel)
        fg_unsel.add_to(m)

    # Existing stations (green circles)
    fg_ex = folium.FeatureGroup(name="Existing Stations (SYNTHETIC)", show=True)
    for _, s in opt_ws.stations_gdf.iterrows():
        folium.CircleMarker(
            location=[float(s["latitude"]), float(s["longitude"])],
            radius=6.5,
            color="#ffffff",
            weight=1.6,
            fill=True,
            fill_color=EXISTING_STN_COLOR,
            fill_opacity=0.95,
            tooltip=f"Existing {s['station_id']} (SYNTHETIC · {s.get('station_name', '')})",
        ).add_to(fg_ex)
    fg_ex.add_to(m)

    # Selected candidates (bright gold diamond RegularPolygonMarker for crisp contrast)
    fg_sel = folium.FeatureGroup(name="MCLP Selected Candidates (SYNTHETIC)", show=True)
    if len(bundle.selected_candidates_df) > 0:
        for _, srow in bundle.selected_candidates_df.iterrows():
            cid = str(srow["candidate_id"])
            lat, lon = float(srow["latitude"]), float(srow["longitude"])
            if show_selected_radii and bundle.metadata["distance_method"] in ("haversine", "euclidean"):
                folium.Circle(
                    location=[lat, lon],
                    radius=r_m,
                    color=SELECTED_CAND_COLOR,
                    weight=1.5,
                    dash_array="5 5",
                    fill=False,
                ).add_to(fg_sel)
            folium.RegularPolygonMarker(
                location=[lat, lon],
                number_of_sides=4,
                rotation=45,
                radius=10,
                color="#0f172a",
                weight=2.0,
                fill=True,
                fill_color=SELECTED_CAND_COLOR,
                fill_opacity=0.98,
                tooltip=(
                    f"SELECTED {cid} (SYNTHETIC) | "
                    f"Marginal Loss: {srow['marginal_removal_loss_weight']:,.1f} "
                    f"({srow['marginal_removal_loss_cells']} cells)"
                ),
            ).add_to(fg_sel)
    fg_sel.add_to(m)

    folium.LayerControl(collapsed=True).add_to(m)
    _add_legend_box(
        m,
        "MCLP Optimized Map (SYNTHETIC)",
        [
            f"<span style='color:{SELECTED_CAND_COLOR};'>◆</span> Selected New Candidates ({len(sel_set)})<br/>",
            f"<span style='color:{EXISTING_STN_COLOR};'>●</span> Existing Stations ({len(opt_ws.stations_gdf)})<br/>",
            "<span style='color:#475569;'>●</span> Unselected Candidates<br/>",
            f"<span style='color:{NEWLY_COVERED_COLOR};'>■</span> Newly Covered Cells<br/>",
            "<span style='color:#0284c7;'>■</span> Baseline Covered Cells<br/>",
            f"<span style='color:{UNCOVERED_COLOR};'>■</span> Still Uncovered Cells",
        ],
    )
    return m
