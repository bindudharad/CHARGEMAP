"""Interactive Tumakuru GIS Folium map builders for Distance & Similarity Studio."""

from __future__ import annotations

from typing import Any, Sequence

import folium
import geopandas as gpd
import pandas as pd

from src.analysis.distance_engine import DistanceResult, RoadRouteResult
from src.geospatial.spatial_helpers import ensure_crs, validate_lat_lon
from src.utils.constants import CRS_GEOGRAPHIC, PILOT_CENTER_LAT, PILOT_CENTER_LON

CYAN = "#00e5ff"
TEAL = "#14b8a6"
AMBER = "#f59e0b"
CORAL = "#ff6b6b"


def _add_dark_osm_basemap(m: folium.Map) -> None:
    """Attach dark-filtered OpenStreetMap Streets basemap without API-key watermarks."""
    folium.TileLayer(
        tiles="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        attr='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
        name="Dark OSM Streets",
        overlay=False,
        control=True,
        show=True,
    ).add_to(m)

    m.get_root().header.add_child(
        folium.Element(
            "<style>"
            ".leaflet-container { background: #050a10 !important; }"
            ".leaflet-tile-pane { filter: invert(100%) hue-rotate(180deg) brightness(86%) contrast(92%) saturate(75%); }"
            "</style>"
        )
    )


def build_distance_pair_map(
    origin: dict[str, Any],
    destination: dict[str, Any],
    selected_method: str,
    distance_km: float | None,
    boundary_gdf: gpd.GeoDataFrame | None = None,
    grid_gdf: gpd.GeoDataFrame | None = None,
    roads_gdf: gpd.GeoDataFrame | None = None,
    stations_gdf: gpd.GeoDataFrame | None = None,
    candidates_gdf: gpd.GeoDataFrame | None = None,
    manhattan_res: DistanceResult | None = None,
    road_res: RoadRouteResult | None = None,
) -> folium.Map:
    """
    Build a dark-cyan Tumakuru GIS Folium map highlighting two selected locations,
    their connecting measurement path, and optional real OSRM road route.
    """
    o_lat, o_lon = validate_lat_lon(origin["latitude"], origin["longitude"])
    d_lat, d_lon = validate_lat_lon(destination["latitude"], destination["longitude"])

    center_lat = 0.5 * (o_lat + d_lat) if (o_lat != d_lat or o_lon != d_lon) else PILOT_CENTER_LAT
    center_lon = 0.5 * (o_lon + d_lon) if (o_lat != d_lat or o_lon != d_lon) else PILOT_CENTER_LON

    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=13,
        tiles=None,
        control_scale=True,
    )
    _add_dark_osm_basemap(m)

    if roads_gdf is not None and len(roads_gdf) > 0:
        roads_wgs = ensure_crs(roads_gdf, CRS_GEOGRAPHIC)
        major_types = {"motorway", "trunk", "primary", "secondary", "tertiary"}
        major = roads_wgs[roads_wgs["highway_type"].isin(major_types)]
        if len(major) > 0:
            folium.GeoJson(
                major[["road_id", "road_name", "highway_type", "geometry"]].to_json(),
                name="OSM Arterial Roads",
                style_function=lambda _: {"color": "#334155", "weight": 1.3, "opacity": 0.65},
                show=True,
            ).add_to(m)

    if boundary_gdf is not None and len(boundary_gdf) > 0:
        b_wgs = ensure_crs(boundary_gdf, CRS_GEOGRAPHIC)
        folium.GeoJson(
            b_wgs[["boundary_id", "name", "boundary_status", "geometry"]].to_json(),
            name="Tumakuru Study Boundary",
            style_function=lambda _: {
                "color": CYAN,
                "weight": 2.0,
                "dashArray": "6 4",
                "fillColor": CYAN,
                "fillOpacity": 0.03,
            },
            show=True,
        ).add_to(m)

    if grid_gdf is not None and len(grid_gdf) > 0:
        g_wgs = ensure_crs(grid_gdf, CRS_GEOGRAPHIC)
        folium.GeoJson(
            g_wgs[["cell_id", "area_sqkm", "geometry"]].to_json(),
            name="Metric Grid Cells",
            style_function=lambda _: {
                "color": CYAN,
                "weight": 0.6,
                "opacity": 0.32,
                "fillColor": "#0ea5e9",
                "fillOpacity": 0.05,
            },
            tooltip=folium.GeoJsonTooltip(fields=["cell_id", "area_sqkm"], aliases=["Cell:", "Area (km²):"]),
            show=True,
        ).add_to(m)

        hl_ids = {origin.get("associated_cell_id"), destination.get("associated_cell_id")}
        hl_cells = g_wgs[g_wgs["cell_id"].isin([cid for cid in hl_ids if cid])]
        if len(hl_cells) > 0:
            folium.GeoJson(
                hl_cells[["cell_id", "geometry"]].to_json(),
                name="Selected Cell Footprint",
                style_function=lambda _: {
                    "color": CYAN,
                    "weight": 2.2,
                    "fillColor": CYAN,
                    "fillOpacity": 0.22,
                },
                show=True,
            ).add_to(m)

    if stations_gdf is not None and len(stations_gdf) > 0:
        stn_wgs = ensure_crs(stations_gdf, CRS_GEOGRAPHIC)
        stn_group = folium.FeatureGroup(name="Stations (SYNTHETIC)", show=True)
        for _, row in stn_wgs.iterrows():
            folium.CircleMarker(
                location=[float(row["latitude"]), float(row["longitude"])],
                radius=4.5,
                color="#ffffff",
                weight=1.2,
                fill=True,
                fill_color=TEAL,
                fill_opacity=0.85,
                tooltip=f"[SYNTHETIC STATION] {row['station_id']}",
            ).add_to(stn_group)
        stn_group.add_to(m)

    if candidates_gdf is not None and len(candidates_gdf) > 0:
        cand_wgs = ensure_crs(candidates_gdf, CRS_GEOGRAPHIC)
        cand_group = folium.FeatureGroup(name="Candidate Sites (SYNTHETIC)", show=False)
        for _, row in cand_wgs.iterrows():
            folium.CircleMarker(
                location=[float(row["latitude"]), float(row["longitude"])],
                radius=4.0,
                color="#030712",
                weight=1.0,
                fill=True,
                fill_color=AMBER,
                fill_opacity=0.85,
                tooltip=f"[SYNTHETIC CANDIDATE] {row['candidate_id']}",
            ).add_to(cand_group)
        cand_group.add_to(m)

    method_lower = selected_method.strip().lower()
    dist_txt = f"{distance_km:.3f} km" if distance_km is not None else "Unavailable"

    if (o_lat, o_lon) != (d_lat, d_lon):
        if method_lower == "road network":
            if road_res is not None and road_res.available and len(road_res.route_coords_latlon) >= 2:
                folium.PolyLine(
                    locations=road_res.route_coords_latlon,
                    color=AMBER,
                    weight=4.2,
                    opacity=0.95,
                    tooltip=f"Actual OSRM Road Route: {dist_txt}",
                ).add_to(m)
            folium.PolyLine(
                locations=[(o_lat, o_lon), (d_lat, d_lon)],
                color=CYAN,
                weight=1.5,
                dash_array="4 6",
                opacity=0.45,
                tooltip="Straight-line reference",
            ).add_to(m)
        elif method_lower == "manhattan" and manhattan_res is not None:
            e_lat = manhattan_res.details.get("elbow_lat")
            e_lon = manhattan_res.details.get("elbow_lon")
            if e_lat is not None and e_lon is not None:
                folium.PolyLine(
                    locations=[(o_lat, o_lon), (float(e_lat), float(e_lon)), (d_lat, d_lon)],
                    color=TEAL,
                    weight=3.4,
                    opacity=0.95,
                    tooltip=f"Manhattan L1 Path (EPSG:32643): {dist_txt}",
                ).add_to(m)
            folium.PolyLine(
                locations=[(o_lat, o_lon), (d_lat, d_lon)],
                color=CYAN,
                weight=1.6,
                dash_array="5 5",
                opacity=0.50,
                tooltip="Straight-line reference",
            ).add_to(m)
        else:
            folium.PolyLine(
                locations=[(o_lat, o_lon), (d_lat, d_lon)],
                color=CYAN,
                weight=3.4,
                dash_array="7 5",
                opacity=0.95,
                tooltip=f"{selected_method}: {dist_txt}",
            ).add_to(m)

    folium.CircleMarker(
        location=[o_lat, o_lon],
        radius=9,
        color="#ffffff",
        weight=2.5,
        fill=True,
        fill_color=CYAN,
        fill_opacity=1.0,
        tooltip=f"Origin (A): {origin['label']}",
        popup=f"<b>Origin A</b><br>{origin['label']}<br>({o_lat:.6f}, {o_lon:.6f})",
    ).add_to(m)

    folium.CircleMarker(
        location=[d_lat, d_lon],
        radius=9,
        color="#ffffff",
        weight=2.5,
        fill=True,
        fill_color=AMBER,
        fill_opacity=1.0,
        tooltip=f"Destination (B): {destination['label']}",
        popup=f"<b>Destination B</b><br>{destination['label']}<br>({d_lat:.6f}, {d_lon:.6f})",
    ).add_to(m)

    if boundary_gdf is not None and len(boundary_gdf) > 0:
        minx, miny, maxx, maxy = ensure_crs(boundary_gdf, CRS_GEOGRAPHIC).total_bounds
        m.fit_bounds([[miny, minx], [maxy, maxx]])
    else:
        m.fit_bounds([[min(o_lat, d_lat), min(o_lon, d_lon)], [max(o_lat, d_lat), max(o_lon, d_lon)]])

    badge_html = (
        '<div style="position:fixed;top:14px;left:54px;z-index:9999;'
        'background:rgba(6,11,17,0.92);border:1px solid rgba(0,229,255,0.45);'
        'border-radius:8px;padding:8px 12px;color:#f1f6fa;font-family:monospace;font-size:12px;'
        'box-shadow:0 4px 16px rgba(0,0,0,0.45);">'
        f'<div style="color:#00e5ff;font-weight:700;">{selected_method.upper()} · {dist_txt}</div>'
        f'<div style="color:#94a3b8;font-size:11px;">A: {origin["id"]} &rarr; B: {destination["id"]}</div>'
        "</div>"
    )
    m.get_root().html.add_child(folium.Element(badge_html))
    folium.LayerControl(collapsed=True).add_to(m)
    return m


def build_similarity_profile_map(
    reference_id: str,
    comparable_ids: Sequence[str],
    demand_df: pd.DataFrame,
    boundary_gdf: gpd.GeoDataFrame | None = None,
    grid_gdf: gpd.GeoDataFrame | None = None,
    similarity_scores: dict[str, float] | None = None,
) -> folium.Map:
    """
    Highlight a reference demand grid cell and comparable demand cells on the Tumakuru GIS map,
    showing SYNTHETIC demand-profile values in tooltips and spatial separation lines.
    """
    center_lat, center_lon = PILOT_CENTER_LAT, PILOT_CENTER_LON
    if boundary_gdf is not None and len(boundary_gdf) > 0:
        minx, miny, maxx, maxy = ensure_crs(boundary_gdf, CRS_GEOGRAPHIC).total_bounds
        center_lat = 0.5 * (miny + maxy)
        center_lon = 0.5 * (minx + maxx)

    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=12,
        tiles=None,
        control_scale=True,
    )
    _add_dark_osm_basemap(m)

    if boundary_gdf is not None and len(boundary_gdf) > 0:
        b_wgs = ensure_crs(boundary_gdf, CRS_GEOGRAPHIC)
        folium.GeoJson(
            b_wgs[["boundary_id", "name", "geometry"]].to_json(),
            name="Tumakuru Study Boundary",
            style_function=lambda _: {
                "color": CYAN,
                "weight": 1.8,
                "dashArray": "6 4",
                "fillColor": CYAN,
                "fillOpacity": 0.02,
            },
            show=True,
        ).add_to(m)

    if grid_gdf is not None and len(grid_gdf) > 0:
        g_wgs = ensure_crs(grid_gdf, CRS_GEOGRAPHIC).merge(
            demand_df[
                [
                    "cell_id",
                    "zone_type",
                    "demand_score",
                    "ev_demand_proxy",
                    "population_proxy",
                    "commercial_activity",
                ]
            ],
            on="cell_id",
            how="left",
        )
        folium.GeoJson(
            g_wgs[["cell_id", "zone_type", "demand_score", "geometry"]].to_json(),
            name="Grid Cells (SYNTHETIC Demand)",
            style_function=lambda _: {
                "color": "#38bdf8",
                "weight": 0.55,
                "opacity": 0.28,
                "fillColor": "#0ea5e9",
                "fillOpacity": 0.04,
            },
            tooltip=folium.GeoJsonTooltip(
                fields=["cell_id", "zone_type", "demand_score"],
                aliases=["Cell:", "Zone (SYNTHETIC):", "Demand Score (SYNTHETIC):"],
            ),
            show=True,
        ).add_to(m)

        comp_set = set(str(c) for c in comparable_ids if str(c) != str(reference_id))
        comp_cells = g_wgs[g_wgs["cell_id"].astype(str).isin(comp_set)]
        if len(comp_cells) > 0:
            folium.GeoJson(
                comp_cells[
                    [
                        "cell_id",
                        "zone_type",
                        "demand_score",
                        "ev_demand_proxy",
                        "population_proxy",
                        "commercial_activity",
                        "geometry",
                    ]
                ].to_json(),
                name="Comparable Demand Cells (SYNTHETIC)",
                style_function=lambda _: {
                    "color": AMBER,
                    "weight": 2.2,
                    "fillColor": AMBER,
                    "fillOpacity": 0.34,
                },
                tooltip=folium.GeoJsonTooltip(
                    fields=[
                        "cell_id",
                        "zone_type",
                        "demand_score",
                        "ev_demand_proxy",
                        "population_proxy",
                        "commercial_activity",
                    ],
                    aliases=[
                        "Comparable Cell:",
                        "Zone (SYNTHETIC):",
                        "Demand Score (SYNTHETIC):",
                        "EV Proxy:",
                        "Population Proxy:",
                        "Commercial Activity:",
                    ],
                ),
                show=True,
            ).add_to(m)

        ref_cell_gdf = g_wgs[g_wgs["cell_id"].astype(str) == str(reference_id)]
        if len(ref_cell_gdf) > 0:
            folium.GeoJson(
                ref_cell_gdf[
                    [
                        "cell_id",
                        "zone_type",
                        "demand_score",
                        "ev_demand_proxy",
                        "population_proxy",
                        "commercial_activity",
                        "geometry",
                    ]
                ].to_json(),
                name="Reference Cell",
                style_function=lambda _: {
                    "color": "#ffffff",
                    "weight": 2.8,
                    "fillColor": CYAN,
                    "fillOpacity": 0.48,
                },
                tooltip=folium.GeoJsonTooltip(
                    fields=[
                        "cell_id",
                        "zone_type",
                        "demand_score",
                        "ev_demand_proxy",
                        "population_proxy",
                        "commercial_activity",
                    ],
                    aliases=[
                        "Reference Cell:",
                        "Zone (SYNTHETIC):",
                        "Demand Score (SYNTHETIC):",
                        "EV Proxy:",
                        "Population Proxy:",
                        "Commercial Activity:",
                    ],
                ),
                show=True,
            ).add_to(m)

    # Point markers and spatial separation lines
    ref_row = demand_df[demand_df["cell_id"].astype(str) == str(reference_id)]
    if len(ref_row) > 0:
        r0 = ref_row.iloc[0]
        rlat, rlon = float(r0["latitude"]), float(r0["longitude"])
        folium.CircleMarker(
            location=[rlat, rlon],
            radius=8.5,
            color="#ffffff",
            weight=2.2,
            fill=True,
            fill_color=CYAN,
            fill_opacity=1.0,
            tooltip=f"Reference: {reference_id} ({r0['zone_type']}, SYNTHETIC)",
        ).add_to(m)

        for cid in comparable_ids:
            if str(cid) == str(reference_id):
                continue
            crow = demand_df[demand_df["cell_id"].astype(str) == str(cid)]
            if len(crow) == 0:
                continue
            c0 = crow.iloc[0]
            clat, clon = float(c0["latitude"]), float(c0["longitude"])
            sim_txt = (
                f" | Sim: {similarity_scores[str(cid)]:.3f}"
                if similarity_scores and str(cid) in similarity_scores
                else ""
            )
            folium.PolyLine(
                locations=[(rlat, rlon), (clat, clon)],
                color=TEAL,
                weight=1.8,
                dash_array="5 5",
                opacity=0.72,
            ).add_to(m)
            folium.CircleMarker(
                location=[clat, clon],
                radius=6.5,
                color="#030712",
                weight=1.5,
                fill=True,
                fill_color=AMBER,
                fill_opacity=0.95,
                tooltip=f"Comparable: {cid} ({c0['zone_type']}{sim_txt}, SYNTHETIC)",
            ).add_to(m)

    folium.LayerControl(collapsed=True).add_to(m)
    return m
