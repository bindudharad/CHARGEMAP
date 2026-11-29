"""Offline unit tests for Folium map builder, road parser, and click-selection helpers."""

import folium
import geopandas as gpd
from shapely.geometry import LineString, Polygon

from src.demand.demand_generator import generate_synthetic_demand
from src.demand.station_generator import generate_synthetic_stations
from src.demand.candidate_generator import generate_synthetic_candidates
from src.geospatial.grid_generator import generate_study_grid
from src.ingestion.boundary_loader import validate_boundary_gdf
from src.ingestion.road_loader import parse_overpass_ways_to_gdf
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED, PILOT_CENTER_LAT, PILOT_CENTER_LON
from src.visualization.maps import build_infrastructure_map, extract_clicked_cell_id


def _sample_boundary_and_grid() -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    poly = Polygon(
        [
            (727000, 1475000),
            (728000, 1475000),
            (728000, 1476000),
            (727000, 1476000),
            (727000, 1475000),
        ]
    )
    raw = gpd.GeoDataFrame({"name": ["Test"]}, geometry=[poly], crs=CRS_PROJECTED)
    loaded = validate_boundary_gdf(raw)
    grid = generate_study_grid(loaded.gdf_wgs84, grid_size_m=500)
    return loaded.gdf_wgs84, grid


def test_map_generation_without_boundary_or_roads() -> None:
    m = build_infrastructure_map()
    assert isinstance(m, folium.Map)
    assert m.location == [PILOT_CENTER_LAT, PILOT_CENTER_LON]
    html = m.get_root().render()
    assert "openstreetmap.org" in html


def test_map_with_boundary_grid_and_selected_cell() -> None:
    boundary_wgs, grid_wgs = _sample_boundary_and_grid()
    first_cell = str(grid_wgs.iloc[0]["cell_id"])

    m = build_infrastructure_map(
        center_lat=float(grid_wgs["centroid_latitude"].mean()),
        center_lon=float(grid_wgs["centroid_longitude"].mean()),
        boundary_gdf=boundary_wgs,
        grid_gdf=grid_wgs,
        roads_gdf=None,
        selected_cell_id=first_cell,
        show_boundary=True,
        show_grid=True,
        show_roads=True,  # must gracefully handle roads_gdf=None
    )
    html = m.get_root().render()
    assert first_cell in html
    assert "Study-Area Boundary" in html
    assert "Analytical Grid Cells" in html
    assert "Selected Grid Cell" in html


def test_extract_clicked_cell_id_from_drawing_and_coordinates() -> None:
    _, grid_wgs = _sample_boundary_and_grid()
    target_row = grid_wgs.iloc[0]
    target_id = str(target_row["cell_id"])

    # 1. Via last_active_drawing properties
    assert (
        extract_clicked_cell_id(
            {"last_active_drawing": {"properties": {"cell_id": target_id}}},
            grid_wgs,
        )
        == target_id
    )

    # 2. Via last_clicked lat/lng spatial lookup
    assert (
        extract_clicked_cell_id(
            {
                "last_clicked": {
                    "lat": float(target_row["centroid_latitude"]),
                    "lng": float(target_row["centroid_longitude"]),
                }
            },
            grid_wgs,
        )
        == target_id
    )

    # 3. Outside grid returns None
    assert extract_clicked_cell_id({"last_clicked": {"lat": 0.0, "lng": 0.0}}, grid_wgs) is None


def test_overpass_parser_offline() -> None:
    boundary_wgs, _ = _sample_boundary_and_grid()
    minx, miny, maxx, maxy = boundary_wgs.total_bounds
    cx, cy = (minx + maxx) / 2.0, (miny + maxy) / 2.0

    fake_overpass = {
        "elements": [
            {"type": "node", "id": 1, "lat": cy, "lon": minx},
            {"type": "node", "id": 2, "lat": cy, "lon": maxx},
            {
                "type": "way",
                "id": 999,
                "nodes": [1, 2],
                "tags": {"highway": "primary", "name": "BH Road Test", "oneway": "no"},
            },
        ]
    }
    roads = parse_overpass_ways_to_gdf(fake_overpass, clip_boundary_wgs84=boundary_wgs)
    assert len(roads) == 1
    assert roads.iloc[0]["road_id"] == "osm_way_999"
    assert roads.iloc[0]["highway_type"] == "primary"
    assert str(roads.crs) == CRS_GEOGRAPHIC
    assert isinstance(roads.iloc[0].geometry, LineString)


def test_map_renders_synthetic_layers() -> None:
    boundary_wgs, grid_wgs = _sample_boundary_and_grid()
    demand_res = generate_synthetic_demand(grid_wgs, seed=42)
    _, stn_gdf = generate_synthetic_stations(
        grid_wgs, demand_res.demand_df, boundary_wgs, anchors=demand_res.anchors, count=3, seed=42
    )
    _, cand_gdf = generate_synthetic_candidates(
        grid_wgs, demand_res.demand_df, stn_gdf, boundary_wgs, count=4, seed=42
    )
    m = build_infrastructure_map(
        boundary_gdf=boundary_wgs,
        grid_gdf=grid_wgs,
        demand_df=demand_res.demand_df,
        stations_gdf=stn_gdf,
        candidates_gdf=cand_gdf,
        anchors=demand_res.anchors,
        show_demand_heatmap=True,
        show_stations=True,
        show_candidates=True,
        show_anchors=True,
    )
    html = m.get_root().render()
    assert "SYN_STN_001" in html
    assert "SYN_CAND_001" in html
    assert "SYNTHETIC EV Demand Heatmap" in html

