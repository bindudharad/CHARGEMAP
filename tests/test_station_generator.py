"""Offline unit tests for synthetic EV charging station generation."""

import geopandas as gpd
from shapely.geometry import Polygon

from src.demand.demand_generator import generate_synthetic_demand
from src.demand.station_generator import generate_synthetic_stations
from src.geospatial.grid_generator import generate_study_grid
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED, SYNTHETIC_DATA_ORIGIN


def _test_boundary_and_grid():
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
    grid = generate_study_grid(boundary, grid_size_m=500)
    return boundary.to_crs(CRS_GEOGRAPHIC), grid


def test_default_stations_and_schema() -> None:
    boundary, grid = _test_boundary_and_grid()
    demand_res = generate_synthetic_demand(grid, seed=42)
    df, gdf = generate_synthetic_stations(
        grid_gdf=grid,
        demand_df=demand_res.demand_df,
        boundary_gdf=boundary,
        anchors=demand_res.anchors,
        count=12,
        scenario="uneven_coverage",
        seed=42,
    )

    assert len(df) == 12
    assert df["station_id"].is_unique
    assert set(df["charger_type"]).issubset({"AC", "DC"})
    assert (df["power_kw"] > 0).all()
    assert (df["data_origin"] == SYNTHETIC_DATA_ORIGIN).all()
    assert (df["record_type"] == "SYNTHETIC_DEMO_STATION").all()
    assert df["operator"].str.contains("SYNTHETIC").all()
    assert set(df["associated_cell_id"]).issubset(set(grid["cell_id"]))

    study_poly = boundary.geometry.union_all().buffer(1e-7)
    assert all(study_poly.covers(pt) for pt in gdf.geometry)


def test_stations_reproducible_and_balanced_option() -> None:
    boundary, grid = _test_boundary_and_grid()
    demand_res = generate_synthetic_demand(grid, seed=42)

    df1, _ = generate_synthetic_stations(
        grid, demand_res.demand_df, boundary, anchors=demand_res.anchors, seed=42
    )
    df2, _ = generate_synthetic_stations(
        grid, demand_res.demand_df, boundary, anchors=demand_res.anchors, seed=42
    )
    assert df1.equals(df2)

    df_bal, _ = generate_synthetic_stations(
        grid,
        demand_res.demand_df,
        boundary,
        anchors=demand_res.anchors,
        scenario="balanced_coverage",
        seed=42,
    )
    assert len(df_bal) == 12
    assert df_bal["station_id"].is_unique
