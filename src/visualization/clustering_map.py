"""Interactive Tumakuru GIS Folium cluster map builder."""

from __future__ import annotations

from typing import Any

import folium
import geopandas as gpd
import numpy as np
import pandas as pd

from src.geospatial.spatial_helpers import ensure_crs
from src.utils.constants import CRS_GEOGRAPHIC, PILOT_CENTER_LAT, PILOT_CENTER_LON
from src.visualization.distance_similarity_map import _add_dark_osm_basemap

CLUSTER_PALETTE: tuple[str, ...] = (
    "#00e5ff",  # Cluster 0: Electric Cyan
    "#f59e0b",  # Cluster 1: Amber
    "#14b8a6",  # Cluster 2: Teal
    "#a78bfa",  # Cluster 3: Violet
    "#fb7185",  # Cluster 4: Rose
    "#34d399",  # Cluster 5: Emerald
    "#38bdf8",  # Cluster 6: Sky
    "#facc15",  # Cluster 7: Gold
    "#f97316",  # Cluster 8: Orange
    "#e879f9",  # Cluster 9: Magenta
)
NOISE_COLOR = "#64748b"
NOISE_BORDER = "#ff6b6b"


def get_cluster_color(cluster_id: int) -> str:
    """Return a consistent, accessible hex color for a cluster ID (-1 = Noise)."""
    if int(cluster_id) == -1:
        return NOISE_COLOR
    return CLUSTER_PALETTE[int(cluster_id) % len(CLUSTER_PALETTE)]


def build_cluster_map(
    clustered_gdf: gpd.GeoDataFrame,
    algorithm_name: str,
    boundary_gdf: gpd.GeoDataFrame | None = None,
    stations_gdf: gpd.GeoDataFrame | None = None,
    candidates_gdf: gpd.GeoDataFrame | None = None,
    centroids_df: pd.DataFrame | None = None,
    medoids_df: pd.DataFrame | None = None,
    show_medoid_spokes: bool = False,
    show_cluster_extents: bool = False,
    show_stations: bool = False,
    show_candidates: bool = False,
    selected_cluster_id: int | None = None,
    selected_cell_id: str | None = None,
    zoom_start: int = 12,
) -> folium.Map:
    """
    Build an interactive Tumakuru GIS Folium map colored by cluster assignment.

    - Uses verified boundary & grid cell geometries in EPSG:4326.
    - Centers explicitly at zoom_start=12 so maps inside hidden Streamlit tabs never collapse to zoom 0.
    - Uses distinct symbols for centroids (diamonds), medoids (ringed circles), DBSCAN noise,
      existing synthetic stations, and candidate locations.
    """
    gdf_wgs = ensure_crs(clustered_gdf.copy(), CRS_GEOGRAPHIC)
    center_lat, center_lon = PILOT_CENTER_LAT, PILOT_CENTER_LON
    if boundary_gdf is not None and len(boundary_gdf) > 0:
        b_wgs = ensure_crs(boundary_gdf, CRS_GEOGRAPHIC)
        minx, miny, maxx, maxy = b_wgs.total_bounds
        center_lat = 0.5 * (miny + maxy)
        center_lon = 0.5 * (minx + maxx)
    else:
        b_wgs = None
        if len(gdf_wgs) > 0:
            minx, miny, maxx, maxy = gdf_wgs.total_bounds
            center_lat = 0.5 * (miny + maxy)
            center_lon = 0.5 * (minx + maxx)

    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=zoom_start,
        tiles=None,
        control_scale=True,
    )
    _add_dark_osm_basemap(m)

    if b_wgs is not None:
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
            show=True,
        ).add_to(m)

    # Ensure clean tooltip columns
    tooltip_fields = ["cell_id", "cluster_label", "zone_type", "demand_score"]
    tooltip_aliases = ["Cell ID:", "Assignment:", "Zone (SYNTHETIC):", "Demand Score (SYNTHETIC):"]
    keep_cols = [c for c in tooltip_fields if c in gdf_wgs.columns]
    if "cluster_id" not in keep_cols:
        keep_cols.append("cluster_id")
    if "geometry" not in keep_cols:
        keep_cols.append("geometry")

    def _cell_style(feature: dict[str, Any]) -> dict[str, Any]:
        props = feature.get("properties") or {}
        cid = int(props.get("cluster_id", -1))
        cell_str = str(props.get("cell_id", ""))
        is_noise = cid == -1
        color = get_cluster_color(cid)

        if selected_cell_id and cell_str == str(selected_cell_id):
            return {
                "color": "#ffffff",
                "weight": 3.0,
                "fillColor": color,
                "fillOpacity": 0.72,
            }

        if selected_cluster_id is not None:
            if cid == int(selected_cluster_id):
                return {
                    "color": "#ffffff" if not is_noise else NOISE_BORDER,
                    "weight": 1.8,
                    "dashArray": "4 3" if is_noise else None,
                    "fillColor": color,
                    "fillOpacity": 0.55,
                }
            return {
                "color": "#334155",
                "weight": 0.5,
                "fillColor": "#1e293b",
                "fillOpacity": 0.08,
            }

        return {
            "color": NOISE_BORDER if is_noise else color,
            "weight": 1.1 if is_noise else 0.85,
            "dashArray": "4 3" if is_noise else None,
            "fillColor": color,
            "fillOpacity": 0.20 if is_noise else 0.42,
        }

    avail_tt_fields = [f for f in tooltip_fields if f in gdf_wgs.columns]
    avail_tt_aliases = [tooltip_aliases[tooltip_fields.index(f)] for f in avail_tt_fields]

    folium.GeoJson(
        gdf_wgs[keep_cols].to_json(),
        name=f"{algorithm_name} Grid Clusters",
        style_function=_cell_style,
        highlight_function=lambda _: {"color": "#ffffff", "weight": 2.2, "fillOpacity": 0.65},
        tooltip=folium.GeoJsonTooltip(fields=avail_tt_fields, aliases=avail_tt_aliases),
        show=True,
    ).add_to(m)

    # Optional approximate dissolved cluster extents (explicitly labelled NOT official wards)
    if show_cluster_extents:
        ext_group = folium.FeatureGroup(name="Approximate Cluster Extents (Non-Official)", show=True)
        for cid in sorted([int(c) for c in gdf_wgs["cluster_id"].unique() if int(c) != -1]):
            sub = gdf_wgs[gdf_wgs["cluster_id"] == cid]
            if len(sub) < 1:
                continue
            hull = sub.geometry.union_all().convex_hull
            hull_gdf = gpd.GeoDataFrame(
                [{"cluster_id": cid, "extent_note": f"Cluster {cid} Approximate Extent (Not Official Ward)", "geometry": hull}],
                crs=CRS_GEOGRAPHIC,
            )
            col = get_cluster_color(cid)
            folium.GeoJson(
                hull_gdf.to_json(),
                style_function=lambda _f, c=col: {
                    "color": c,
                    "weight": 2.2,
                    "dashArray": "7 5",
                    "fillOpacity": 0.0,
                },
                tooltip=folium.GeoJsonTooltip(fields=["extent_note"], aliases=["Boundary Notice:"]),
            ).add_to(ext_group)
        ext_group.add_to(m)

    # Distinct DBSCAN noise markers
    noise_rows = gdf_wgs[gdf_wgs["cluster_id"] == -1]
    if len(noise_rows) > 0:
        noise_group = folium.FeatureGroup(name="DBSCAN Noise Points (-1)", show=True)
        for _, row in noise_rows.iterrows():
            folium.CircleMarker(
                location=[float(row["latitude"]), float(row["longitude"])],
                radius=4.0,
                color=NOISE_BORDER,
                weight=1.5,
                fill=True,
                fill_color=NOISE_COLOR,
                fill_opacity=0.85,
                tooltip=f"[NOISE -1] {row['cell_id']}",
            ).add_to(noise_group)
        noise_group.add_to(m)

    # K-Means mathematical centroids (diamond markers)
    if centroids_df is not None and len(centroids_df) > 0:
        cent_group = folium.FeatureGroup(name="K-Means Mathematical Centroids", show=True)
        for _, row in centroids_df.iterrows():
            cid = int(row["cluster_id"])
            col = get_cluster_color(cid)
            folium.RegularPolygonMarker(
                location=[float(row["centroid_latitude"]), float(row["centroid_longitude"])],
                number_of_sides=4,
                radius=9,
                rotation=0,
                color="#ffffff",
                weight=2.2,
                fill=True,
                fill_color=col,
                fill_opacity=1.0,
                tooltip=f"Cluster {cid} Centroid (Mathematical Mean, n={int(row['size'])})",
            ).add_to(cent_group)
        cent_group.add_to(m)

    # K-Medoids observed medoid cells (double-ringed circles + optional spokes)
    if medoids_df is not None and len(medoids_df) > 0:
        if show_medoid_spokes:
            spoke_group = folium.FeatureGroup(name="Observation-to-Medoid Links", show=True)
            med_lookup = {
                int(r["cluster_id"]): (float(r["latitude"]), float(r["longitude"]))
                for _, r in medoids_df.iterrows()
            }
            for _, row in gdf_wgs.iterrows():
                cid = int(row["cluster_id"])
                if cid in med_lookup:
                    mlat, mlon = med_lookup[cid]
                    folium.PolyLine(
                        locations=[(float(row["latitude"]), float(row["longitude"])), (mlat, mlon)],
                        color=get_cluster_color(cid),
                        weight=1.0,
                        opacity=0.45,
                    ).add_to(spoke_group)
            spoke_group.add_to(m)

        med_group = folium.FeatureGroup(name="K-Medoids Representatives (Observed Cells)", show=True)
        for _, row in medoids_df.iterrows():
            cid = int(row["cluster_id"])
            col = get_cluster_color(cid)
            folium.CircleMarker(
                location=[float(row["latitude"]), float(row["longitude"])],
                radius=9.5,
                color="#ffffff",
                weight=3.0,
                fill=True,
                fill_color=col,
                fill_opacity=1.0,
                tooltip=f"Cluster {cid} Medoid: {row['medoid_cell_id']} (Observed Cell, n={int(row['cluster_size'])})",
            ).add_to(med_group)
        med_group.add_to(m)

    # Optional SYNTHETIC Charging Stations
    if show_stations and stations_gdf is not None and len(stations_gdf) > 0:
        stn_wgs = ensure_crs(stations_gdf, CRS_GEOGRAPHIC)
        stn_group = folium.FeatureGroup(name="Existing Stations (SYNTHETIC)", show=True)
        for _, row in stn_wgs.iterrows():
            folium.CircleMarker(
                location=[float(row["latitude"]), float(row["longitude"])],
                radius=5.0,
                color="#030712",
                weight=1.5,
                fill=True,
                fill_color="#22c55e",
                fill_opacity=0.95,
                tooltip=f"[SYNTHETIC STATION] {row['station_id']} ({row.get('power_kw', '')} kW)",
            ).add_to(stn_group)
        stn_group.add_to(m)

    # Optional SYNTHETIC Candidate Sites
    if show_candidates and candidates_gdf is not None and len(candidates_gdf) > 0:
        cand_wgs = ensure_crs(candidates_gdf, CRS_GEOGRAPHIC)
        cand_group = folium.FeatureGroup(name="Candidate Sites (SYNTHETIC)", show=True)
        for _, row in cand_wgs.iterrows():
            folium.RegularPolygonMarker(
                location=[float(row["latitude"]), float(row["longitude"])],
                number_of_sides=3,
                radius=6,
                color="#030712",
                weight=1.2,
                fill=True,
                fill_color="#fde047",
                fill_opacity=0.92,
                tooltip=f"[SYNTHETIC CANDIDATE] {row['candidate_id']}",
            ).add_to(cand_group)
        cand_group.add_to(m)

    # Compact dark-cyan legend
    cluster_ids = sorted([int(c) for c in gdf_wgs["cluster_id"].unique() if int(c) != -1])
    leg_items = [
        f'<div><span style="display:inline-block;width:10px;height:10px;background:{get_cluster_color(cid)};'
        f'border-radius:2px;margin-right:6px;"></span>Cluster {cid}</div>'
        for cid in cluster_ids[:8]
    ]
    if len(cluster_ids) > 8:
        leg_items.append(f'<div style="color:#94a3b8;">+ {len(cluster_ids) - 8} more clusters</div>')
    if len(noise_rows) > 0:
        leg_items.append(
            f'<div><span style="display:inline-block;width:10px;height:10px;background:{NOISE_COLOR};'
            f'border:1px dashed {NOISE_BORDER};border-radius:50%;margin-right:6px;"></span>Noise (-1)</div>'
        )
    if centroids_df is not None and len(centroids_df) > 0:
        leg_items.append('<div>&#9670; Mathematical Centroid</div>')
    if medoids_df is not None and len(medoids_df) > 0:
        leg_items.append('<div>&#9678; Observed Medoid Cell</div>')
    if show_stations:
        leg_items.append('<div><span style="color:#22c55e;">&#9679;</span> Station (SYNTHETIC)</div>')
    if show_candidates:
        leg_items.append('<div><span style="color:#fde047;">&#9650;</span> Candidate (SYNTHETIC)</div>')

    legend_html = (
        '<div style="position:fixed;bottom:18px;right:18px;z-index:9999;'
        'background:rgba(6,11,17,0.92);border:1px solid rgba(0,229,255,0.40);'
        'border-radius:8px;padding:8px 11px;color:#f1f6fa;font-family:monospace;font-size:11px;line-height:1.55;">'
        f'<div style="color:#00e5ff;font-weight:700;margin-bottom:3px;">{algorithm_name}</div>'
        + "".join(leg_items)
        + "</div>"
    )
    m.get_root().html.add_child(folium.Element(legend_html))
    folium.LayerControl(collapsed=True).add_to(m)
    return m
