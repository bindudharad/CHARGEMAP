"""Offline unit tests for synthetic candidate EV charging location generation."""

import geopandas as gpd
from shapely.geometry import LineString, Polygon

from src.demand.candidate_generator import generate_synthetic_candidates
from src.demand.demand_generator import generate_synthetic_demand
from src.demand.station_generator import generate_synthetic_stations
from src.geospatial.grid_generator import generate_study_grid
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED, SYNTHETIC_DATA_ORIGIN


def _test_setup():
    poly = Polygon(
        [
            (726000, 1474000),
            (729000, 1474000),
            (729000, 1477000),
            (726000, 1477000),
            (726000, 1474000),
        ]
    )
    boundary = gpd.GeoDataFrame({"name": ["TestBoundary"]}, geometry=[poly], crs=CRS_PROJECTED)
    grid = generate_study_grid(boundary, grid_size_m=500)  # 36 cells
    roads = gpd.GeoDataFrame(
        {
            "road_id": ["r1", "r2"],
            "highway_type": ["primary", "secondary"],
            "geometry": [
                LineString([(726200, 1475500), (728800, 1475500)]),
                LineString([(727500, 1474200), (727500, 1476800)]),
            ],
        },
        crs=CRS_PROJECTED,
    ).to_crs(CRS_GEOGRAPHIC)
    return boundary.to_crs(CRS_GEOGRAPHIC), grid, roads


def test_candidates_adapt_to_grid_count_and_stay_inside_boundary() -> None:
    boundary, grid, roads = _test_setup()
    demand_res = generate_synthetic_demand(grid, roads_gdf=roads, seed=42)
    _, stations_gdf = generate_synthetic_stations(
        grid, demand_res.demand_df, boundary, anchors=demand_res.anchors, count=6, seed=42
    )

    # Request 40 candidates on a 36-cell grid -> adapts cleanly to 36
    df, gdf = generate_synthetic_candidates(
        grid_gdf=grid,
        demand_df=demand_res.demand_df,
        stations_gdf=stations_gdf,
        boundary_gdf=boundary,
        roads_gdf=roads,
        count=40,
        seed=42,
    )

    assert len(df) == len(grid) == 36
    assert df["candidate_id"].is_unique
    assert (df["land_feasibility"] == "UNKNOWN").all()
    assert (df["grid_feasibility"] == "UNKNOWN").all()
    assert (df["data_origin"] == SYNTHETIC_DATA_ORIGIN).all()
    assert set(df["associated_cell_id"]).issubset(set(grid["cell_id"]))
    assert "OSM_ROAD_ALIGNED_SYNTHETIC" in set(df["candidate_generation_method"])
    assert (df["nearest_station_distance"] >= 0).all()

    study_poly = boundary.geometry.union_all().buffer(1e-7)
    assert all(study_poly.covers(pt) for pt in gdf.geometry)


def test_candidates_without_roads_fallback() -> None:
    boundary, grid, _ = _test_setup()
    demand_res = generate_synthetic_demand(grid, roads_gdf=None, seed=42)
    _, stations_gdf = generate_synthetic_stations(
        grid, demand_res.demand_df, boundary, anchors=demand_res.anchors, count=4, seed=42
    )

    df, _ = generate_synthetic_candidates(
        grid_gdf=grid,
        demand_df=demand_res.demand_df,
        stations_gdf=stations_gdf,
        boundary_gdf=boundary,
        roads_gdf=None,
        count=15,
        seed=42,
    )

    assert len(df) == 15
    assert (df["candidate_generation_method"] == "GRID_CELL_REPRESENTATIVE_SYNTHETIC").all()
    assert df["nearest_road_distance_m"].isna().all()
