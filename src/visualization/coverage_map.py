"""Interactive dark-cyan Tumakuru GIS Folium maps for Charging Coverage Analysis."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import folium
import geopandas as gpd
import pandas as pd

from src.analysis.coverage.area_coverage_service import AreaCoverageResult
from src.analysis.coverage.coverage_distance_service import RoadRouteGeometryResult
from src.analysis.coverage.coverage_engine import (
    STATUS_COVERED,
    STATUS_UNAVAILABLE,
    STATUS_UNCOVERED,
    STATUS_UNREACHABLE,
)
from src.geospatial.spatial_helpers import ensure_crs
from src.utils.constants import CRS_GEOGRAPHIC, PILOT_CENTER_LAT, PILOT_CENTER_LON
from src.visualization.distance_similarity_map import _add_dark_osm_basemap

COVERED_COLOR = "#14b8a6"
COVERED_BORDER = "#00e5ff"
UNCOVERED_COLOR = "#f97316"
UNCOVERED_BORDER = "#ff6b6b"
UNAVAILABLE_COLOR = "#64748b"
EXISTING_STN_COLOR = "#22c55e"
CANDIDATE_COLOR = "#f59e0b"
SELECTED_CAND_COLOR = "#fde047"
NEWLY_COVERED_COLOR = "#34d399"


def _resolve_map_center(
    boundary_gdf: gpd.GeoDataFrame | None,
    grid_gdf: gpd.GeoDataFrame | None,
    focus_lat: float | None = None,
    focus_lon: float | None = None,
) -> tuple[float, float]:
    if focus_lat is not None and focus_lon is not None:
        return float(focus_lat), float(focus_lon)
    for src in (boundary_gdf, grid_gdf):
        if src is not None and len(src) > 0:
            wgs = ensure_crs(src, CRS_GEOGRAPHIC)
            minx, miny, maxx, maxy = wgs.total_bounds
            return 0.5 * (miny + maxy), 0.5 * (minx + maxx)
    return PILOT_CENTER_LAT, PILOT_CENTER_LON


def _add_legend_box(m: folium.Map, title: str, items_html: list[str]) -> None:
    if not items_html:
        return
    tooltip_css = (
        "<style>"
        ".leaflet-tooltip {"
        "  background: rgba(6, 11, 17, 0.94) !important;"
        "  color: #f1f6fa !important;"
        "  border: 1px solid rgba(0, 229, 255, 0.55) !important;"
        "  border-radius: 6px !important;"
        "  font-family: ui-monospace, SFMono-Regular, Menlo, monospace !important;"
        "  font-size: 10.5px !important;"
        "  padding: 5px 8px !important;"
        "  max-width: 220px !important;"
        "  white-space: normal !important;"
        "  box-shadow: 0 4px 12px rgba(0,0,0,0.45) !important;"
        "}"
        "</style>"
    )
    m.get_root().header.add_child(folium.Element(tooltip_css))
    html_box = (
        '<div style="position:fixed;bottom:38px;right:8px;z-index:9999;'
        'background:rgba(5,10,16,0.90);border:1px solid rgba(0,229,255,0.35);'
        'border-radius:8px;padding:6px 9px;font-size:10px;color:#e2edf5;'
        'max-width:185px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;line-height:1.4;'
        'box-shadow:0 8px 20px rgba(0,0,0,0.45);">'
        f'<div style="font-weight:700;color:#00e5ff;margin-bottom:3px;font-size:10px;">{title}</div>'
        + "".join(items_html)
        + "</div>"
    )
    m.get_root().html.add_child(folium.Element(html_box))


def build_coverage_map(
    cell_results_gdf: gpd.GeoDataFrame,
    stations_gdf: gpd.GeoDataFrame | None = None,
    boundary_gdf: gpd.GeoDataFrame | None = None,
    roads_gdf: gpd.GeoDataFrame | None = None,
    candidates_gdf: gpd.GeoDataFrame | None = None,
    selected_candidate_ids: Sequence[str] = (),
    area_coverage: AreaCoverageResult | None = None,
    station_assignments_df: pd.DataFrame | None = None,
    show_boundary: bool = True,
    show_covered: bool = True,
    show_uncovered: bool = True,
    show_stations: bool = True,
    show_candidates: bool = False,
    show_buffers: bool = False,
    show_roads: bool = False,
    selected_cell_id: str | None = None,
    selected_station_id: str | None = None,
    route_geometry: RoadRouteGeometryResult | None = None,
    focus_lat: float | None = None,
    focus_lon: float | None = None,
    zoom_start: int = 12,
) -> folium.Map:
    """
    Build the interactive Tumakuru Charging Coverage GIS Folium map.

    Visually separates COVERED (cyan/teal), UNCOVERED/UNREACHABLE (orange/red), and
    UNAVAILABLE (muted slate), labels all synthetic datasets explicitly, and displays
    illustrative straight-line buffers only when computed in projected EPSG:32643.
    """
    gdf_wgs = ensure_crs(cell_results_gdf.copy(), CRS_GEOGRAPHIC)
    clat, clon = _resolve_map_center(boundary_gdf, gdf_wgs, focus_lat, focus_lon)

    m = folium.Map(location=[clat, clon], zoom_start=zoom_start, tiles=None, control_scale=True)
    _add_dark_osm_basemap(m)
    legend_items: list[str] = []

    if show_roads and roads_gdf is not None and len(roads_gdf) > 0:
        r_wgs = ensure_crs(roads_gdf, CRS_GEOGRAPHIC)
        major_types = {"motorway", "trunk", "primary", "secondary", "tertiary"}
        major = r_wgs[r_wgs["highway_type"].isin(major_types)]
        if len(major) > 0:
            folium.GeoJson(
                major[["road_id", "road_name", "highway_type", "geometry"]].to_json(),
                name="OSM Arterial Roads",
                style_function=lambda _: {"color": "#334155", "weight": 1.3, "opacity": 0.65},
                show=True,
            ).add_to(m)

    if show_boundary and boundary_gdf is not None and len(boundary_gdf) > 0:
        b_wgs = ensure_crs(boundary_gdf, CRS_GEOGRAPHIC)
        folium.GeoJson(
            b_wgs[["boundary_id", "name", "geometry"]].to_json(),
            name="Tumakuru Study Boundary",
            style_function=lambda _: {
                "color": "#00e5ff",
                "weight": 2.0,
                "dashArray": "6 4",
                "fillColor": "#00e5ff",
                "fillOpacity": 0.02,
            },
            show=True,
        ).add_to(m)
        legend_items.append(
            '<div><span style="display:inline-block;width:12px;height:2px;background:#00e5ff;margin-right:6px;vertical-align:middle;"></span>Study Boundary</div>'
        )

    # Illustrative straight-line buffers (EPSG:32643 union)
    if show_buffers and area_coverage is not None and area_coverage.available:
        if area_coverage.covered_union_wgs84 is not None and len(area_coverage.covered_union_wgs84) > 0:
            folium.GeoJson(
                area_coverage.covered_union_wgs84.to_json(),
                name=f"Illustrative Straight-Line Buffer Union ({area_coverage.radius_km:g} km)",
                style_function=lambda _: {
                    "color": "#38bdf8",
                    "weight": 2.0,
                    "dashArray": "5 4",
                    "fillColor": "#38bdf8",
                    "fillOpacity": 0.10,
                },
                show=True,
            ).add_to(m)
            legend_items.append(
                f'<div><span style="display:inline-block;width:11px;height:11px;border:1.5px dashed #38bdf8;margin-right:6px;vertical-align:middle;"></span>Illustrative Buffer ({area_coverage.radius_km:g} km)</div>'
            )

    # Coverage cells split by toggle (concise tooltip fields so popups never clip)
    keep_cols = [
        c
        for c in (
            "cell_id",
            "coverage_status",
            "nearest_station_id",
            "nearest_distance_km",
            "demand_weight",
            "geometry",
        )
        if c in gdf_wgs.columns
    ]
    tt_aliases_map = {
        "cell_id": "Cell:",
        "coverage_status": "Status:",
        "nearest_station_id": "Nearest:",
        "nearest_distance_km": "Dist (km):",
        "demand_weight": "Weight:",
    }
    tt_fields = [c for c in keep_cols if c != "geometry"]

    def _render_cell_subset(sub_gdf: gpd.GeoDataFrame, layer_name: str, fill_c: str, border_c: str, opacity: float) -> None:
        if len(sub_gdf) == 0:
            return
        folium.GeoJson(
            sub_gdf[keep_cols].to_json(),
            name=layer_name,
            style_function=lambda _, fc=fill_c, bc=border_c, op=opacity: {
                "color": bc,
                "weight": 0.9,
                "fillColor": fc,
                "fillOpacity": op,
            },
            tooltip=folium.GeoJsonTooltip(
                fields=tt_fields,
                aliases=[tt_aliases_map.get(f, f"{f}:") for f in tt_fields],
            ),
            show=True,
        ).add_to(m)

    if show_covered:
        cov_sub = gdf_wgs[gdf_wgs["coverage_status"] == STATUS_COVERED]
        _render_cell_subset(cov_sub, "Covered Demand Cells", COVERED_COLOR, COVERED_BORDER, 0.36)
        legend_items.append(
            f'<div><span style="display:inline-block;width:11px;height:11px;background:{COVERED_COLOR};border:1px solid {COVERED_BORDER};margin-right:6px;vertical-align:middle;"></span>Covered Cells</div>'
        )

    if show_uncovered:
        unc_sub = gdf_wgs[gdf_wgs["coverage_status"].isin([STATUS_UNCOVERED, STATUS_UNREACHABLE])]
        _render_cell_subset(unc_sub, "Uncovered / Underserved Cells", UNCOVERED_COLOR, UNCOVERED_BORDER, 0.44)
        legend_items.append(
            f'<div><span style="display:inline-block;width:11px;height:11px;background:{UNCOVERED_COLOR};border:1px solid {UNCOVERED_BORDER};margin-right:6px;vertical-align:middle;"></span>Uncovered Cells</div>'
        )
        unav_sub = gdf_wgs[gdf_wgs["coverage_status"] == STATUS_UNAVAILABLE]
        if len(unav_sub) > 0:
            _render_cell_subset(unav_sub, "Routing Unavailable Cells", UNAVAILABLE_COLOR, "#cbd5e1", 0.30)
            legend_items.append(
                f'<div><span style="display:inline-block;width:11px;height:11px;background:{UNAVAILABLE_COLOR};border:1px dashed #cbd5e1;margin-right:6px;vertical-align:middle;"></span>Routing Unavailable</div>'
            )

    if selected_cell_id:
        sel = gdf_wgs[gdf_wgs["cell_id"].astype(str) == str(selected_cell_id)]
        if len(sel) > 0:
            folium.GeoJson(
                sel[keep_cols].to_json(),
                name=f"Selected Cell ({selected_cell_id})",
                style_function=lambda _: {
                    "color": "#ffffff",
                    "weight": 3.0,
                    "fillColor": "#fde047",
                    "fillOpacity": 0.48,
                },
                show=True,
            ).add_to(m)

    # Actual road-network route polyline if provided
    if route_geometry is not None and route_geometry.available and len(route_geometry.route_coords_latlon) >= 2:
        folium.PolyLine(
            locations=route_geometry.route_coords_latlon,
            color="#38bdf8",
            weight=4.5,
            opacity=0.92,
            tooltip=f"Road Route ({route_geometry.method}): {route_geometry.distance_km:.3f} km",
        ).add_to(m)
        legend_items.append(
            '<div><span style="display:inline-block;width:12px;height:3px;background:#38bdf8;margin-right:6px;vertical-align:middle;"></span>Road Route</div>'
        )

    # Candidate markers
    sel_cand_set = {str(c) for c in selected_candidate_ids}
    if (show_candidates or sel_cand_set) and candidates_gdf is not None and len(candidates_gdf) > 0:
        cand_wgs = ensure_crs(candidates_gdf, CRS_GEOGRAPHIC)
        cand_group = folium.FeatureGroup(name="Candidate Sites (SYNTHETIC)", show=True)
        for _, row in cand_wgs.iterrows():
            cid = str(row["candidate_id"])
            is_sel = cid in sel_cand_set
            if not show_candidates and not is_sel:
                continue
            folium.CircleMarker(
                location=[float(row["latitude"]), float(row["longitude"])],
                radius=7.5 if is_sel else 4.5,
                color="#ffffff" if is_sel else CANDIDATE_COLOR,
                weight=2.2 if is_sel else 1.5,
                fill=True,
                fill_color=SELECTED_CAND_COLOR if is_sel else "#0b131d",
                fill_opacity=0.95 if is_sel else 0.75,
                tooltip=f"[{'SELECTED ' if is_sel else ''}SYNTHETIC CANDIDATE] {cid} ({row.get('site_type', '')})",
            ).add_to(cand_group)
        cand_group.add_to(m)
        if show_candidates:
            legend_items.append(
                f'<div><span style="display:inline-block;width:9px;height:9px;border:1.5px solid {CANDIDATE_COLOR};border-radius:50%;margin-right:6px;vertical-align:middle;"></span>Candidates (SYNTHETIC)</div>'
            )
        if sel_cand_set:
            legend_items.append(
                f'<div><span style="display:inline-block;width:10px;height:10px;background:{SELECTED_CAND_COLOR};border:1.5px solid #fff;border-radius:50%;margin-right:6px;vertical-align:middle;"></span>Proposed Candidates</div>'
            )

    # Station markers with nearest-station spatial association popup
    stn_stats_map: dict[str, dict[str, Any]] = {}
    if station_assignments_df is not None and len(station_assignments_df) > 0:
        for _, r in station_assignments_df.iterrows():
            stn_stats_map[str(r["station_id"])] = r.to_dict()

    if show_stations and stations_gdf is not None and len(stations_gdf) > 0:
        stn_wgs = ensure_crs(stations_gdf, CRS_GEOGRAPHIC)
        stn_group = folium.FeatureGroup(name="Existing Stations (SYNTHETIC)", show=True)
        for _, row in stn_wgs.iterrows():
            sid = str(row["station_id"])
            is_hl = selected_station_id is not None and sid == str(selected_station_id)
            st_info = stn_stats_map.get(sid, {})
            popup_html = (
                f"<b>[SYNTHETIC STATION] {sid}</b><br>"
                f"{row.get('station_name', '')}<br>"
                f"Type: {row.get('charger_type', 'N/A')} ({row.get('power_kw', 'N/A')} kW)<br>"
                f"Assigned Cells (nearest): {st_info.get('assigned_cells', 'N/A')}<br>"
                f"Assigned Demand Weight: {st_info.get('assigned_demand_weight', 'N/A')}<br>"
                f"Mean Distance: {st_info.get('mean_assigned_distance_km', 'N/A')} km<br>"
                f"<i>Origin: {row.get('data_origin', 'SYNTHETIC')} (Not actual capacity/usage)</i>"
            )
            folium.CircleMarker(
                location=[float(row["latitude"]), float(row["longitude"])],
                radius=9.5 if is_hl else 7.0,
                color="#fde047" if is_hl else "#ffffff",
                weight=2.8 if is_hl else 2.0,
                fill=True,
                fill_color=EXISTING_STN_COLOR,
                fill_opacity=0.96,
                tooltip=f"[SYNTHETIC STATION] {sid} ({row.get('charger_type', '')})",
                popup=folium.Popup(popup_html, max_width=290),
            ).add_to(stn_group)
        stn_group.add_to(m)
        legend_items.append(
            f'<div><span style="display:inline-block;width:10px;height:10px;background:{EXISTING_STN_COLOR};border:2px solid #fff;border-radius:50%;margin-right:6px;vertical-align:middle;"></span>Stations (SYNTHETIC)</div>'
        )

    folium.LayerControl(collapsed=True).add_to(m)
    _add_legend_box(m, "Coverage Map (SYNTHETIC EV)", legend_items)
    return m


def build_scenario_transition_map(
    transition_gdf: gpd.GeoDataFrame,
    existing_stations_gdf: gpd.GeoDataFrame,
    candidates_gdf: gpd.GeoDataFrame | None,
    selected_candidate_ids: Sequence[str],
    boundary_gdf: gpd.GeoDataFrame | None = None,
    zoom_start: int = 12,
) -> folium.Map:
    """Map highlighting Newly Covered, Already Covered, and Still Uncovered cells."""
    gdf_wgs = ensure_crs(transition_gdf.copy(), CRS_GEOGRAPHIC)
    clat, clon = _resolve_map_center(boundary_gdf, gdf_wgs)
    m = folium.Map(location=[clat, clon], zoom_start=zoom_start, tiles=None, control_scale=True)
    _add_dark_osm_basemap(m)

    if boundary_gdf is not None and len(boundary_gdf) > 0:
        b_wgs = ensure_crs(boundary_gdf, CRS_GEOGRAPHIC)
        folium.GeoJson(
            b_wgs[["boundary_id", "name", "geometry"]].to_json(),
            name="Study Boundary",
            style_function=lambda _: {"color": "#00e5ff", "weight": 2.0, "dashArray": "6 4", "fillOpacity": 0.02},
        ).add_to(m)

    color_map = {
        "Newly Covered": (NEWLY_COVERED_COLOR, 0.58),
        "Already Covered": (COVERED_COLOR, 0.24),
        "Remains Uncovered": (UNCOVERED_COLOR, 0.44),
        "Remains Unreachable": ("#ef4444", 0.48),
        "Routing Unavailable": (UNAVAILABLE_COLOR, 0.30),
    }

    keep_cols = [
        c
        for c in (
            "cell_id",
            "scenario_transition",
            "existing_distance_km",
            "proposed_distance_km",
            "distance_reduction_km",
            "demand_weight",
            "geometry",
        )
        if c in gdf_wgs.columns
    ]
    tt_cols = [c for c in keep_cols if c != "geometry"]

    folium.GeoJson(
        gdf_wgs[keep_cols].to_json(),
        name="Scenario Transitions",
        style_function=lambda feat: {
            "color": color_map.get(feat["properties"].get("scenario_transition", ""), "#64748b")[0],
            "weight": 1.0,
            "fillColor": color_map.get(feat["properties"].get("scenario_transition", ""), "#64748b")[0],
            "fillOpacity": color_map.get(feat["properties"].get("scenario_transition", ""), ("", 0.2))[1],
        },
        tooltip=folium.GeoJsonTooltip(fields=tt_cols, aliases=[f"{c}:" for c in tt_cols]),
    ).add_to(m)

    if existing_stations_gdf is not None and len(existing_stations_gdf) > 0:
        st_wgs = ensure_crs(existing_stations_gdf, CRS_GEOGRAPHIC)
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
            ).add_to(m)

    sel_set = {str(c) for c in selected_candidate_ids}
    if sel_set and candidates_gdf is not None and len(candidates_gdf) > 0:
        c_wgs = ensure_crs(candidates_gdf, CRS_GEOGRAPHIC)
        for _, r in c_wgs[c_wgs["candidate_id"].astype(str).isin(sel_set)].iterrows():
            folium.CircleMarker(
                location=[float(r["latitude"]), float(r["longitude"])],
                radius=8.0,
                color="#ffffff",
                weight=2.2,
                fill=True,
                fill_color=SELECTED_CAND_COLOR,
                fill_opacity=0.98,
                tooltip=f"[PROPOSED CANDIDATE] {r['candidate_id']}",
            ).add_to(m)

    _add_legend_box(
        m,
        "Scenario Transition",
        [
            f'<div><span style="display:inline-block;width:11px;height:11px;background:{NEWLY_COVERED_COLOR};margin-right:6px;"></span>Newly Covered</div>',
            f'<div><span style="display:inline-block;width:11px;height:11px;background:{COVERED_COLOR};margin-right:6px;"></span>Already Covered</div>',
            f'<div><span style="display:inline-block;width:11px;height:11px;background:{UNCOVERED_COLOR};margin-right:6px;"></span>Remains Uncovered</div>',
            f'<div><span style="display:inline-block;width:10px;height:10px;background:{EXISTING_STN_COLOR};border:1.5px solid #fff;border-radius:50%;margin-right:6px;"></span>Existing (SYNTHETIC)</div>',
            f'<div><span style="display:inline-block;width:10px;height:10px;background:{SELECTED_CAND_COLOR};border:1.5px solid #fff;border-radius:50%;margin-right:6px;"></span>Selected Candidate</div>',
        ],
    )
    return m


def build_area_coverage_map(
    area_result: AreaCoverageResult,
    boundary_gdf: gpd.GeoDataFrame | None,
    stations_gdf: gpd.GeoDataFrame | None,
    zoom_start: int = 12,
) -> folium.Map:
    """Display study boundary, individual station buffers, unioned coverage, and uncovered land."""
    clat, clon = _resolve_map_center(boundary_gdf, area_result.covered_union_wgs84)
    m = folium.Map(location=[clat, clon], zoom_start=zoom_start, tiles=None, control_scale=True)
    _add_dark_osm_basemap(m)

    if area_result.uncovered_area_wgs84 is not None and len(area_result.uncovered_area_wgs84) > 0:
        folium.GeoJson(
            area_result.uncovered_area_wgs84.to_json(),
            name="Uncovered Study Land",
            style_function=lambda _: {"color": UNCOVERED_BORDER, "weight": 1.2, "fillColor": UNCOVERED_COLOR, "fillOpacity": 0.25},
        ).add_to(m)

    if area_result.covered_union_wgs84 is not None and len(area_result.covered_union_wgs84) > 0:
        folium.GeoJson(
            area_result.covered_union_wgs84.to_json(),
            name="Unioned Buffer Coverage",
            style_function=lambda _: {"color": "#00e5ff", "weight": 2.0, "fillColor": "#00e5ff", "fillOpacity": 0.30},
        ).add_to(m)

    if area_result.individual_buffers_wgs84 is not None and len(area_result.individual_buffers_wgs84) > 0:
        folium.GeoJson(
            area_result.individual_buffers_wgs84.to_json(),
            name="Individual Straight-Line Buffers",
            style_function=lambda _: {"color": "#7dd3fc", "weight": 1.0, "dashArray": "4 4", "fillOpacity": 0.0},
        ).add_to(m)

    if boundary_gdf is not None and len(boundary_gdf) > 0:
        b_wgs = ensure_crs(boundary_gdf, CRS_GEOGRAPHIC)
        folium.GeoJson(
            b_wgs[["boundary_id", "name", "geometry"]].to_json(),
            name="Tumakuru Study Boundary",
            style_function=lambda _: {"color": "#ffffff", "weight": 2.2, "dashArray": "6 4", "fillOpacity": 0.0},
        ).add_to(m)

    if stations_gdf is not None and len(stations_gdf) > 0:
        st_wgs = ensure_crs(stations_gdf, CRS_GEOGRAPHIC)
        for _, r in st_wgs.iterrows():
            folium.CircleMarker(
                location=[float(r["latitude"]), float(r["longitude"])],
                radius=6.5,
                color="#ffffff",
                weight=2,
                fill=True,
                fill_color=EXISTING_STN_COLOR,
                fill_opacity=0.95,
                tooltip=f"[SYNTHETIC STATION] {r['station_id']}",
            ).add_to(m)

    folium.LayerControl(collapsed=True).add_to(m)
    _add_legend_box(
        m,
        f"Area Coverage ({area_result.radius_km:g} km · {area_result.projected_crs})",
        [
            '<div><span style="display:inline-block;width:11px;height:11px;background:#00e5ff;opacity:0.65;margin-right:6px;"></span>Buffer Union (Covered Land)</div>',
            f'<div><span style="display:inline-block;width:11px;height:11px;background:{UNCOVERED_COLOR};opacity:0.65;margin-right:6px;"></span>Uncovered Study Land</div>',
            f'<div><span style="display:inline-block;width:10px;height:10px;background:{EXISTING_STN_COLOR};border:1.5px solid #fff;border-radius:50%;margin-right:6px;"></span>Stations (SYNTHETIC)</div>',
        ],
    )
    return m


def build_candidate_impact_map(
    cell_results_gdf: gpd.GeoDataFrame,
    stations_gdf: gpd.GeoDataFrame,
    impact_df: pd.DataFrame,
    boundary_gdf: gpd.GeoDataFrame | None = None,
    top_highlight_n: int = 5,
    zoom_start: int = 12,
) -> folium.Map:
    """Map displaying uncovered baseline cells alongside candidates scaled by marginal impact."""
    gdf_wgs = ensure_crs(cell_results_gdf.copy(), CRS_GEOGRAPHIC)
    clat, clon = _resolve_map_center(boundary_gdf, gdf_wgs)
    m = folium.Map(location=[clat, clon], zoom_start=zoom_start, tiles=None, control_scale=True)
    _add_dark_osm_basemap(m)

    if boundary_gdf is not None and len(boundary_gdf) > 0:
        b_wgs = ensure_crs(boundary_gdf, CRS_GEOGRAPHIC)
        folium.GeoJson(
            b_wgs[["boundary_id", "name", "geometry"]].to_json(),
            name="Study Boundary",
            style_function=lambda _: {"color": "#00e5ff", "weight": 2.0, "dashArray": "6 4", "fillOpacity": 0.02},
        ).add_to(m)

    unc_sub = gdf_wgs[gdf_wgs["coverage_status"].isin([STATUS_UNCOVERED, STATUS_UNREACHABLE])]
    if len(unc_sub) > 0:
        folium.GeoJson(
            unc_sub[["cell_id", "demand_weight", "nearest_distance_km", "geometry"]].to_json(),
            name="Baseline Uncovered Cells",
            style_function=lambda _: {"color": UNCOVERED_BORDER, "weight": 0.8, "fillColor": UNCOVERED_COLOR, "fillOpacity": 0.34},
        ).add_to(m)

    if stations_gdf is not None and len(stations_gdf) > 0:
        st_wgs = ensure_crs(stations_gdf, CRS_GEOGRAPHIC)
        for _, r in st_wgs.iterrows():
            folium.CircleMarker(
                location=[float(r["latitude"]), float(r["longitude"])],
                radius=6.0,
                color="#ffffff",
                weight=1.8,
                fill=True,
                fill_color=EXISTING_STN_COLOR,
                fill_opacity=0.9,
                tooltip=f"[EXISTING SYNTHETIC] {r['station_id']}",
            ).add_to(m)

    max_cells = max(int(impact_df["newly_covered_cells"].max()), 1) if len(impact_df) > 0 else 1
    for idx, row in impact_df.iterrows():
        rank = int(row.get("impact_rank", idx + 1))
        is_top = rank <= top_highlight_n
        rad = 5.0 + 7.0 * (float(row["newly_covered_cells"]) / max_cells)
        folium.CircleMarker(
            location=[float(row["latitude"]), float(row["longitude"])],
            radius=rad,
            color="#ffffff" if is_top else CANDIDATE_COLOR,
            weight=2.0 if is_top else 1.2,
            fill=True,
            fill_color=SELECTED_CAND_COLOR if is_top else CANDIDATE_COLOR,
            fill_opacity=0.92 if is_top else 0.68,
            tooltip=(
                f"Rank #{rank} | {row['candidate_id']} (SYNTHETIC): "
                f"+{int(row['newly_covered_cells'])} cells"
            ),
        ).add_to(m)

    _add_legend_box(
        m,
        "Candidate Marginal Impact",
        [
            f'<div><span style="display:inline-block;width:11px;height:11px;background:{UNCOVERED_COLOR};margin-right:6px;"></span>Baseline Uncovered Cells</div>',
            f'<div><span style="display:inline-block;width:10px;height:10px;background:{SELECTED_CAND_COLOR};border:1.5px solid #fff;border-radius:50%;margin-right:6px;"></span>Top {top_highlight_n} Marginal Impact</div>',
            f'<div><span style="display:inline-block;width:9px;height:9px;background:{CANDIDATE_COLOR};border-radius:50%;margin-right:6px;"></span>Other Candidates</div>',
        ],
    )
    return m
