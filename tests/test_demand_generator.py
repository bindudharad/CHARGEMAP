"""Offline unit tests for spatially coherent synthetic EV demand generation."""

import geopandas as gpd
from shapely.geometry import Polygon

from src.demand.demand_generator import FEATURE_COLUMNS, generate_synthetic_demand
from src.geospatial.grid_generator import generate_study_grid
from src.utils.constants import CRS_PROJECTED, SYNTHETIC_DATA_ORIGIN, ZONE_TYPES


def _test_grid() -> gpd.GeoDataFrame:
    # Synthetic 3 km x 3 km square in UTM Zone 43N -> 36 cells at 500 m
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
    return generate_study_grid(boundary, grid_size_m=500)


def test_one_record_per_cell_and_valid_ranges() -> None:
    grid = _test_grid()
    res = generate_synthetic_demand(grid, seed=42)
    df = res.demand_df

    assert len(df) == len(grid)
    assert df["cell_id"].is_unique
    assert set(df["cell_id"]) == set(grid["cell_id"])
    assert set(df["zone_type"]).issubset(set(ZONE_TYPES))
    assert (df["data_origin"] == SYNTHETIC_DATA_ORIGIN).all()
    assert (df["random_seed"] == 42).all()
    assert not df.isna().any().any()

    for col in (*FEATURE_COLUMNS, "demand_score"):
        assert df[col].between(0.0, 100.0).all()

    assert len(res.anchors) == 5
    assert all(a["data_origin"] == "SYNTHETIC_HOTSPOT_ANCHOR" for a in res.anchors)


def test_reproducibility_with_fixed_seed() -> None:
    grid = _test_grid()
    r1 = generate_synthetic_demand(grid, seed=101)
    r2 = generate_synthetic_demand(grid, seed=101)
    r3 = generate_synthetic_demand(grid, seed=202)

    assert r1.demand_df.equals(r2.demand_df)
    assert not r1.demand_df["demand_score"].equals(r3.demand_df["demand_score"])


def test_spatial_coherence_around_primary_anchor() -> None:
    grid = _test_grid()
    res = generate_synthetic_demand(grid, seed=42)
    df = res.demand_df
    primary_cell = res.anchors[0]["cell_id"]
    primary_score = float(df.loc[df["cell_id"] == primary_cell, "demand_score"].iloc[0])
    assert primary_score > float(df["demand_score"].median())
