"""Offline unit tests for study-area boundary ingestion and validation."""

import io
import json
from pathlib import Path
import zipfile

import geopandas as gpd
import pytest
from shapely.geometry import MultiPolygon, Point, Polygon

from src.ingestion.boundary_loader import (
    BoundaryMetadata,
    BoundaryValidationError,
    MissingCRSError,
    load_boundary_file,
    load_default_tumakuru_boundary,
    save_processed_boundary,
    validate_boundary_gdf,
)
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


def _synthetic_square_utm() -> Polygon:
    # Synthetic 2 km x 2 km square in UTM Zone 43N (for algorithm tests only)
    return Polygon(
        [
            (727000, 1475000),
            (729000, 1475000),
            (729000, 1477000),
            (727000, 1477000),
            (727000, 1475000),
        ]
    )


def test_valid_geojson_polygon_load(tmp_path: Path) -> None:
    poly_utm = _synthetic_square_utm()
    gdf_utm = gpd.GeoDataFrame({"name": ["TestPoly"]}, geometry=[poly_utm], crs=CRS_PROJECTED)
    geojson_path = tmp_path / "test_poly.geojson"
    gdf_utm.to_crs(CRS_GEOGRAPHIC).to_file(geojson_path, driver="GeoJSON")

    loaded = load_boundary_file(geojson_path)
    assert str(loaded.gdf_wgs84.crs) == CRS_GEOGRAPHIC
    assert str(loaded.gdf_projected.crs) == CRS_PROJECTED
    assert pytest.approx(loaded.area_sqkm, rel=1e-4) == 4.0


def test_multipolygon_handling() -> None:
    p1 = Polygon([(727000, 1475000), (728000, 1475000), (728000, 1476000), (727000, 1476000)])
    p2 = Polygon([(728500, 1475000), (729500, 1475000), (729500, 1476000), (728500, 1476000)])
    mp = MultiPolygon([p1, p2])
    gdf = gpd.GeoDataFrame({"id": [1]}, geometry=[mp], crs=CRS_PROJECTED)

    loaded = validate_boundary_gdf(gdf)
    assert loaded.gdf_wgs84.geometry.iloc[0].geom_type == "MultiPolygon"
    assert pytest.approx(loaded.area_sqkm, rel=1e-4) == 2.0


def test_missing_crs_detection_and_explicit_override(tmp_path: Path) -> None:
    poly = _synthetic_square_utm()
    gdf_no_crs = gpd.GeoDataFrame({"name": ["NoCRS"]}, geometry=[poly], crs=None)

    with pytest.raises(MissingCRSError):
        validate_boundary_gdf(gdf_no_crs)

    # Also verify zipped shapefile without .prj raises MissingCRSError
    shp_dir = tmp_path / "shp_noprj"
    shp_dir.mkdir()
    shp_path = shp_dir / "boundary.shp"
    gdf_no_crs.to_file(shp_path)
    prj_path = shp_dir / "boundary.prj"
    if prj_path.exists():
        prj_path.unlink()

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w") as zf:
        for file in shp_dir.iterdir():
            zf.write(file, arcname=file.name)
    zip_buf.seek(0)

    with pytest.raises(MissingCRSError):
        load_boundary_file(zip_buf, filename="boundary.zip")

    # Explicit CRS resolves the missing CRS cleanly
    zip_buf.seek(0)
    loaded = load_boundary_file(zip_buf, filename="boundary.zip", explicit_crs=CRS_PROJECTED)
    assert pytest.approx(loaded.area_sqkm, rel=1e-4) == 4.0


def test_invalid_geometry_rejected() -> None:
    # Self-intersecting bowtie polygon
    bowtie = Polygon([(727000, 1475000), (729000, 1477000), (729000, 1475000), (727000, 1477000)])
    gdf = gpd.GeoDataFrame({"name": ["Invalid"]}, geometry=[bowtie], crs=CRS_PROJECTED)

    with pytest.raises(BoundaryValidationError, match="invalid geometry"):
        validate_boundary_gdf(gdf)


def test_empty_and_unsupported_geometry_rejected() -> None:
    empty_gdf = gpd.GeoDataFrame({"name": []}, geometry=[], crs=CRS_GEOGRAPHIC)
    with pytest.raises(BoundaryValidationError, match="zero features"):
        validate_boundary_gdf(empty_gdf)

    empty_geom_gdf = gpd.GeoDataFrame({"name": ["Empty"]}, geometry=[Polygon()], crs=CRS_GEOGRAPHIC)
    with pytest.raises(BoundaryValidationError, match="empty geometry"):
        validate_boundary_gdf(empty_geom_gdf)

    point_gdf = gpd.GeoDataFrame({"name": ["Pt"]}, geometry=[Point(77.1, 13.3)], crs=CRS_GEOGRAPHIC)
    with pytest.raises(BoundaryValidationError, match="Unsupported geometry"):
        validate_boundary_gdf(point_gdf)


def test_reprojection_from_utm_to_wgs84(tmp_path: Path) -> None:
    poly_utm = _synthetic_square_utm()
    gdf_utm = gpd.GeoDataFrame({"id": [1]}, geometry=[poly_utm], crs=CRS_PROJECTED)
    gpkg_path = tmp_path / "utm_boundary.gpkg"
    gdf_utm.to_file(gpkg_path, driver="GPKG")

    loaded = load_boundary_file(gpkg_path)
    minx, miny, maxx, maxy = loaded.gdf_wgs84.total_bounds
    assert 77.0 < minx < maxx < 77.3
    assert 13.2 < miny < maxy < 13.5

    meta = BoundaryMetadata(
        boundary_id="T1",
        boundary_name="Test",
        source_organization="Unit Test",
        source_url="N/A",
        collection_date="2026-11-28",
        crs=CRS_PROJECTED,
        geographical_type="Polygon",
        boundary_classification="Synthetic Test",
        verification_status="UNVERIFIED_PROVISIONAL",
        license="N/A",
    )
    loaded.metadata = meta
    gj_path, meta_path = save_processed_boundary(loaded, output_dir=tmp_path)
    assert gj_path.exists()
    assert json.loads(meta_path.read_text(encoding="utf-8"))["boundary_id"] == "T1"


def test_default_kgis_tumakuru_boundary_loads_when_present() -> None:
    loaded = load_default_tumakuru_boundary(save_processed=False)
    assert loaded is not None
    assert loaded.metadata.verification_status == "VERIFIED_OFFICIAL_GIS"
    assert 60.0 < loaded.area_sqkm < 70.0
    assert 13.30 < loaded.centroid_lat < 13.38
    assert 77.06 < loaded.centroid_lon < 77.15
