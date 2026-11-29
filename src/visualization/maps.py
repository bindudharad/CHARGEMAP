"""Interactive Folium map builders and click-selection helpers for ChargeMap."""

from __future__ import annotations

from typing import Any

import folium
from folium.plugins import HeatMap
import geopandas as gpd
import pandas as pd
from shapely.geometry import Point

from src.geospatial.spatial_helpers import ensure_crs, validate_lat_lon
from src.utils.constants import (
    COLORS,
    CRS_GEOGRAPHIC,
    PILOT_CENTER_LAT,
    PILOT_CENTER_LON,
)


def _demand_fill_color(score: float | None) -> str:
    if score is None:
        return COLORS["primary_blue"]
    if score >= 65.0:
        return COLORS["danger"]
    if score >= 35.0:
        return COLORS["warning"]
    return COLORS["primary_blue"]


def _add_map_legend(
    m: folium.Map,
    show_boundary: bool,
    show_grid: bool,
    has_selected_cell: bool,
    show_roads: bool,
    show_demand_heatmap: bool = False,
    show_stations: bool = False,
    show_candidates: bool = False,
) -> None:
    """Attach a restrained light-theme legend to the bottom-right corner of the Folium map."""
    items: list[str] = []
    if show_boundary:
        items.append(
            f'<div><span style="display:inline-block;width:14px;height:3px;'
            f'background:{COLORS["dark_slate"]};vertical-align:middle;margin-right:6px;">'
            f"</span>Study Boundary</div>"
        )
    if show_grid:
        items.append(
            f'<div><span style="display:inline-block;width:12px;height:12px;'
            f'border:1.5px solid {COLORS["primary_blue"]};background:rgba(37,99,235,0.12);'
            f'vertical-align:middle;margin-right:6px;"></span>Grid Cells</div>'
        )
    if has_selected_cell:
        items.append(
            f'<div><span style="display:inline-block;width:12px;height:12px;'
            f'border:2px solid {COLORS["teal"]};background:rgba(15,118,110,0.30);'
            f'vertical-align:middle;margin-right:6px;"></span>Selected Cell</div>'
        )
    if show_roads:
        items.append(
            f'<div><span style="display:inline-block;width:14px;height:3px;'
            f'background:{COLORS["warning"]};vertical-align:middle;margin-right:6px;">'
            f"</span>Road Network (OSM)</div>"
        )
    if show_demand_heatmap:
        items.append(
            f'<div><span style="display:inline-block;width:12px;height:12px;'
            f'background:{COLORS["danger"]};opacity:0.65;border-radius:2px;'
            f'vertical-align:middle;margin-right:6px;"></span>Demand Heatmap (SYNTHETIC)</div>'
        )
    if show_stations:
        items.append(
            f'<div><span style="display:inline-block;width:10px;height:10px;'
            f'background:{COLORS["success"]};border:2px solid #FFFFFF;border-radius:50%;'
            f'vertical-align:middle;margin-right:6px;"></span>Existing Stations (SYNTHETIC)</div>'
        )
    if show_candidates:
        items.append(
            f'<div><span style="display:inline-block;width:10px;height:10px;'
            f'background:{COLORS["warning"]};border:1.5px solid #1E293B;border-radius:2px;'
            f'vertical-align:middle;margin-right:6px;"></span>Candidate Sites (SYNTHETIC)</div>'
        )

    if not items:
        return

    legend_html = (
        '<div style="position: fixed; bottom: 24px; right: 24px; z-index: 9999; '
        'background: rgba(255, 255, 255, 0.94); border: 1px solid #E2E8F0; '
        'border-radius: 8px; padding: 10px 12px; font-size: 12px; '
        'color: #1E293B; box-shadow: 0 2px 6px rgba(15,23,42,0.08); line-height: 1.7;">'
        '<div style="font-weight: 600; margin-bottom: 4px;">Map Legend</div>'
        + "".join(items)
        + "</div>"
    )
    m.get_root().html.add_child(folium.Element(legend_html))


def build_infrastructure_map(
    center_lat: float = PILOT_CENTER_LAT,
    center_lon: float = PILOT_CENTER_LON,
    zoom_start: int = 12,
    boundary_gdf: gpd.GeoDataFrame | None = None,
    grid_gdf: gpd.GeoDataFrame | None = None,
    roads_gdf: gpd.GeoDataFrame | None = None,
    selected_cell_id: str | None = None,
    show_boundary: bool = True,
    show_grid: bool = True,
    show_roads: bool = False,
    demand_df: pd.DataFrame | None = None,
    stations_gdf: gpd.GeoDataFrame | None = None,
    candidates_gdf: gpd.GeoDataFrame | None = None,
    anchors: list[dict[str, Any]] | None = None,
    show_demand_heatmap: bool = False,
    show_stations: bool = False,
    show_candidates: bool = False,
    show_anchors: bool = False,
    real_stations_gdf: gpd.GeoDataFrame | None = None,
    show_real_stations: bool = False,
) -> folium.Map:
    """
    Build an interactive Folium map of Tumakuru with OSM basemap, boundary, grid, roads,
    and optional Milestone 3 SYNTHETIC demand, station, and candidate layers.
    """
    lat, lon = validate_lat_lon(center_lat, center_lon)

    m = folium.Map(
        location=[lat, lon],
        zoom_start=zoom_start,
        tiles=None,
        control_scale=True,
    )

    folium.TileLayer(
        tiles="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        attr='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
        name="OpenStreetMap Streets",
        overlay=False,
        control=True,
        show=True,
    ).add_to(m)

    # Optional road reference layer
    roads_rendered = False
    if show_roads and roads_gdf is not None and len(roads_gdf) > 0:
        roads_wgs = ensure_crs(roads_gdf, CRS_GEOGRAPHIC)
        display_roads = roads_wgs
        if len(display_roads) > 3500:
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
                "tertiary_link",
            }
            filtered = display_roads[display_roads["highway_type"].isin(major_types)]
            if len(filtered) > 0:
                display_roads = filtered

        def _road_style(feature: dict) -> dict:
            htype = feature.get("properties", {}).get("highway_type", "")
            is_major = htype in {"motorway", "trunk", "primary", "secondary"}
            return {
                "color": COLORS["warning"] if is_major else COLORS["secondary_slate"],
                "weight": 2.2 if is_major else 1.1,
                "opacity": 0.72 if is_major else 0.45,
            }

        folium.GeoJson(
            display_roads[["road_id", "road_name", "highway_type", "geometry"]].to_json(),
            name="OSM Road Network",
            style_function=_road_style,
            tooltip=folium.GeoJsonTooltip(
                fields=["road_name", "highway_type"],
                aliases=["Road:", "Type:"],
            ),
            show=True,
        ).add_to(m)
        roads_rendered = True

    # Study-area boundary layer
    boundary_rendered = False
    if show_boundary and boundary_gdf is not None and len(boundary_gdf) > 0:
        boundary_wgs = ensure_crs(boundary_gdf, CRS_GEOGRAPHIC)
        folium.GeoJson(
            boundary_wgs[["boundary_id", "name", "boundary_status", "geometry"]].to_json(),
            name="Study-Area Boundary",
            style_function=lambda _: {
                "color": COLORS["dark_slate"],
                "weight": 2.5,
                "dashArray": "6 4",
                "fillColor": COLORS["primary_blue"],
                "fillOpacity": 0.04,
            },
            tooltip=folium.GeoJsonTooltip(
                fields=["name", "boundary_status"],
                aliases=["Study Area:", "Status:"],
            ),
            show=True,
        ).add_to(m)
        boundary_rendered = True

    # Optional SYNTHETIC demand heatmap layer
    heatmap_rendered = False
    if show_demand_heatmap and demand_df is not None and len(demand_df) > 0:
        heat_points = [
            [float(r["latitude"]), float(r["longitude"]), float(r["demand_score"]) / 100.0]
            for _, r in demand_df.iterrows()
        ]
        HeatMap(
            heat_points,
            name="SYNTHETIC EV Demand Heatmap",
            radius=24,
            blur=18,
            min_opacity=0.25,
            max_zoom=15,
        ).add_to(m)
        heatmap_rendered = True

    # Analytical grid layer (optionally enriched with synthetic demand tooltips/colours)
    grid_rendered = False
    has_selected = False
    if show_grid and grid_gdf is not None and len(grid_gdf) > 0:
        grid_wgs = ensure_crs(grid_gdf, CRS_GEOGRAPHIC).copy()
        has_demand_cols = False
        if demand_df is not None and len(demand_df) > 0 and "cell_id" in demand_df.columns:
            grid_wgs = grid_wgs.merge(
                demand_df[["cell_id", "zone_type", "demand_score", "demand_category"]],
                on="cell_id",
                how="left",
            )
            has_demand_cols = "demand_score" in grid_wgs.columns and not grid_wgs["demand_score"].isna().all()

        base_cols = [
            "cell_id",
            "grid_size_m",
            "area_sqm",
            "area_sqkm",
            "centroid_latitude",
            "centroid_longitude",
            "geometry",
        ]
        if has_demand_cols:
            cols = base_cols[:-1] + ["zone_type", "demand_score", "demand_category", "geometry"]
            tooltip_fields = [
                "cell_id",
                "zone_type",
                "demand_score",
                "demand_category",
                "area_sqkm",
            ]
            tooltip_aliases = [
                "Cell ID:",
                "Zone (SYNTHETIC):",
                "Demand Score (SYNTHETIC):",
                "Category:",
                "Area (km²):",
            ]

            def _grid_style(feature: dict) -> dict:
                score = feature.get("properties", {}).get("demand_score")
                return {
                    "color": COLORS["primary_blue"],
                    "weight": 0.9,
                    "fillColor": _demand_fill_color(score),
                    "fillOpacity": 0.28 if show_demand_heatmap else 0.12,
                }
        else:
            cols = base_cols
            tooltip_fields = ["cell_id", "area_sqkm", "centroid_latitude", "centroid_longitude"]
            tooltip_aliases = ["Cell ID:", "Area (km²):", "Centroid Lat:", "Centroid Lon:"]

            def _grid_style(_feature: dict) -> dict:
                return {
                    "color": COLORS["primary_blue"],
                    "weight": 1.0,
                    "fillColor": COLORS["primary_blue"],
                    "fillOpacity": 0.08,
                }

        folium.GeoJson(
            grid_wgs[cols].to_json(),
            name="Analytical Grid Cells",
            style_function=_grid_style,
            highlight_function=lambda _: {
                "color": COLORS["teal"],
                "weight": 2.2,
                "fillColor": COLORS["teal"],
                "fillOpacity": 0.24,
            },
            tooltip=folium.GeoJsonTooltip(
                fields=tooltip_fields,
                aliases=tooltip_aliases,
                localize=True,
            ),
            show=True,
        ).add_to(m)
        grid_rendered = True

        if selected_cell_id:
            sel = grid_wgs[grid_wgs["cell_id"] == selected_cell_id]
            if len(sel) > 0:
                folium.GeoJson(
                    sel[cols].to_json(),
                    name="Selected Grid Cell",
                    style_function=lambda _: {
                        "color": COLORS["teal"],
                        "weight": 3.0,
                        "fillColor": COLORS["teal"],
                        "fillOpacity": 0.30,
                    },
                    tooltip=folium.GeoJsonTooltip(
                        fields=["cell_id", "area_sqm", "area_sqkm"],
                        aliases=["Selected Cell:", "Area (m²):", "Area (km²):"],
                    ),
                    show=True,
                ).add_to(m)
                has_selected = True

    # Optional SYNTHETIC Candidate Sites layer
    candidates_rendered = False
    if show_candidates and candidates_gdf is not None and len(candidates_gdf) > 0:
        cand_wgs = ensure_crs(candidates_gdf, CRS_GEOGRAPHIC)
        cand_group = folium.FeatureGroup(name="Candidate Sites (SYNTHETIC)", show=True)
        for _, row in cand_wgs.iterrows():
            popup_html = (
                f"<b>[SYNTHETIC CANDIDATE] {row['candidate_id']}</b><br>"
                f"Site Type: {row.get('site_type', 'N/A')}<br>"
                f"Cell: {row.get('associated_cell_id', 'N/A')}<br>"
                f"Nearby Demand (SYNTHETIC): {row.get('nearby_demand_score', 'N/A')}<br>"
                f"Nearest Stn Dist: {row.get('nearest_station_distance', 'N/A')} m<br>"
                f"Land/Grid Feasibility: {row.get('land_feasibility', 'UNKNOWN')} / "
                f"{row.get('grid_feasibility', 'UNKNOWN')}"
            )
            folium.CircleMarker(
                location=[float(row["latitude"]), float(row["longitude"])],
                radius=5,
                color=COLORS["dark_slate"],
                weight=1.3,
                fill=True,
                fill_color=COLORS["warning"],
                fill_opacity=0.88,
                tooltip=f"[SYNTHETIC CANDIDATE] {row['candidate_id']} (Score: {row.get('nearby_demand_score', '-')})",
                popup=folium.Popup(popup_html, max_width=280),
            ).add_to(cand_group)
        cand_group.add_to(m)
        candidates_rendered = True

    # Optional SYNTHETIC Existing Charging Stations layer
    stations_rendered = False
    if show_stations and stations_gdf is not None and len(stations_gdf) > 0:
        stn_wgs = ensure_crs(stations_gdf, CRS_GEOGRAPHIC)
        stn_group = folium.FeatureGroup(name="Existing Stations (SYNTHETIC)", show=True)
        for _, row in stn_wgs.iterrows():
            popup_html = (
                f"<b>[SYNTHETIC STATION] {row['station_id']}</b><br>"
                f"{row.get('station_name', '')}<br>"
                f"Type: {row.get('charger_type', '')} ({row.get('power_kw', '')} kW)<br>"
                f"Operator: {row.get('operator', '')}<br>"
                f"Cell: {row.get('associated_cell_id', '')}<br>"
                f"Origin: {row.get('data_origin', 'SYNTHETIC')}"
            )
            folium.CircleMarker(
                location=[float(row["latitude"]), float(row["longitude"])],
                radius=7,
                color="#FFFFFF",
                weight=2,
                fill=True,
                fill_color=COLORS["success"],
                fill_opacity=0.95,
                tooltip=f"[SYNTHETIC STATION] {row['station_id']} ({row.get('charger_type', '')} {row.get('power_kw', '')} kW)",
                popup=folium.Popup(popup_html, max_width=280),
            ).add_to(stn_group)
        stn_group.add_to(m)
        stations_rendered = True

    # Optional SYNTHETIC Hotspot Anchors layer
    if show_anchors and anchors:
        anchor_group = folium.FeatureGroup(name="SYNTHETIC Hotspot Anchors", show=True)
        for anc in anchors:
            folium.Marker(
                location=[float(anc["latitude"]), float(anc["longitude"])],
                icon=folium.Icon(color="blue", icon="star", prefix="fa"),
                tooltip=f"[SYNTHETIC HOTSPOT ANCHOR] {anc['anchor_id']}: {anc['anchor_role']}",
            ).add_to(anchor_group)
        anchor_group.add_to(m)

    # Optional VERIFIED REAL BEE Charging Stations layer (registered BEFORE LayerControl)
    if show_real_stations and real_stations_gdf is not None and len(real_stations_gdf) > 0:
        import html as _html

        real_group = folium.FeatureGroup(
            name=f"Verified Real BEE Sites ({len(real_stations_gdf)} in Tumkur CC)",
            show=True,
        )
        for _, row in real_stations_gdf.iterrows():
            sname = _html.escape(str(row.get("station_name", "BEE Site")))
            opname = _html.escape(str(row.get("operator_name", "")))
            cid = _html.escape(str(row.get("canonical_site_id", "")))
            ost = _html.escape(str(row.get("station_operational_status", "listed_status_unknown")))
            popup_html = (
                f"<b>{sname}</b><br>"
                f"ID: {cid}<br>"
                f"Operator: {opname}<br>"
                f"Status: {ost} (BEE Oct 2025)"
            )
            folium.CircleMarker(
                location=[float(row["latitude"]), float(row["longitude"])],
                radius=7,
                color="#00332B",
                weight=2,
                fill=True,
                fill_color="#00E5B5",
                fill_opacity=0.95,
                tooltip=f"[REAL BEE] {sname} ({opname})",
                popup=folium.Popup(popup_html, max_width=280),
            ).add_to(real_group)
        real_group.add_to(m)

    # Fit bounds cleanly to boundary or grid if available
    target_fit = None
    if boundary_gdf is not None and len(boundary_gdf) > 0:
        target_fit = ensure_crs(boundary_gdf, CRS_GEOGRAPHIC)
    elif grid_gdf is not None and len(grid_gdf) > 0:
        target_fit = ensure_crs(grid_gdf, CRS_GEOGRAPHIC)
    if target_fit is not None:
        minx, miny, maxx, maxy = target_fit.total_bounds
        m.fit_bounds([[miny, minx], [maxy, maxx]])

    folium.LayerControl(collapsed=True).add_to(m)
    _add_map_legend(
        m,
        show_boundary=boundary_rendered,
        show_grid=grid_rendered,
        has_selected_cell=has_selected,
        show_roads=roads_rendered,
        show_demand_heatmap=heatmap_rendered,
        show_stations=stations_rendered,
        show_candidates=candidates_rendered,
    )
    return m


def extract_clicked_cell_id(
    map_output: dict | None,
    grid_gdf: gpd.GeoDataFrame | None,
) -> str | None:
    """Resolve the clicked grid cell_id from streamlit-folium interaction state."""
    if not map_output or grid_gdf is None or len(grid_gdf) == 0:
        return None

    active = map_output.get("last_active_drawing")
    if isinstance(active, dict):
        props = active.get("properties") or {}
        if "cell_id" in props and props["cell_id"]:
            return str(props["cell_id"])

    last_clicked = map_output.get("last_clicked")
    if isinstance(last_clicked, dict) and "lat" in last_clicked and "lng" in last_clicked:
        try:
            lat, lon = validate_lat_lon(last_clicked["lat"], last_clicked["lng"])
            pt = Point(lon, lat)
            grid_wgs = ensure_crs(grid_gdf, CRS_GEOGRAPHIC)
            matches = grid_wgs[grid_wgs.geometry.covers(pt)]
            if len(matches) > 0:
                return str(matches.iloc[0]["cell_id"])
        except ValueError:
            return None

    return None
