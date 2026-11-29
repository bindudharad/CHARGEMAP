"""Geographical area coverage calculation using projected circular buffer unions."""

from __future__ import annotations

from dataclasses import dataclass

import geopandas as gpd
import pandas as pd
from shapely.geometry import Point
from shapely.ops import unary_union

from src.analysis.analysis_validation import AnalysisValidationError, verify_projected_metric_crs
from src.analysis.coverage.coverage_engine import validate_threshold_km
from src.geospatial.spatial_helpers import ensure_crs
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


@dataclass
class AreaCoverageResult:
    """Projected circular buffer-union geographical area coverage result."""

    available: bool
    area_coverage_pct: float | None
    covered_area_sqkm: float | None
    uncovered_area_sqkm: float | None
    study_area_sqkm: float | None
    radius_km: float
    station_count: int
    projected_crs: str
    individual_buffers_wgs84: gpd.GeoDataFrame | None
    covered_union_wgs84: gpd.GeoDataFrame | None
    uncovered_area_wgs84: gpd.GeoDataFrame | None
    disclaimer: str
    message: str


def _safe_valid_geometry(geom):
    if geom is None or geom.is_empty:
        return None
    if not geom.is_valid:
        repaired = geom.buffer(0)
        if repaired.is_empty or not repaired.is_valid:
            return None
        return repaired
    return geom


def compute_geographical_area_coverage(
    boundary_gdf: gpd.GeoDataFrame | None,
    stations_df_or_gdf: pd.DataFrame | gpd.GeoDataFrame | None,
    radius_km: float = 2.0,
    projected_crs: str = CRS_PROJECTED,
    station_id_col: str = "station_id",
) -> AreaCoverageResult:
    """
    Calculate Area(Study Area ∩ Union_j Buffer(s_j, R)) / Area(Study Area) * 100 in projected CRS.

    Buffers are strictly generated in projected metric coordinates (e.g. EPSG:32643),
    unioned to prevent double-counting overlapping buffers, and clipped to the verified
    study-area polygon.
    """
    r_km = validate_threshold_km(radius_km)
    verify_projected_metric_crs(projected_crs)
    r_m = r_km * 1000.0

    disclaimer = (
        "Illustrative straight-line proximity-buffer area coverage in "
        f"{projected_crs} (metres). Distinct from demand-cell coverage, population coverage, "
        "road-network accessibility, and charger utilization/capacity."
    )

    if boundary_gdf is None or len(boundary_gdf) == 0:
        return AreaCoverageResult(
            available=False,
            area_coverage_pct=None,
            covered_area_sqkm=None,
            uncovered_area_sqkm=None,
            study_area_sqkm=None,
            radius_km=r_km,
            station_count=0,
            projected_crs=projected_crs,
            individual_buffers_wgs84=None,
            covered_union_wgs84=None,
            uncovered_area_wgs84=None,
            disclaimer=disclaimer,
            message="Study-area boundary polygon is unavailable; cannot compute geographical area coverage.",
        )

    if boundary_gdf.crs is None:
        raise AnalysisValidationError("Study-area boundary GeoDataFrame has no CRS defined.")

    b_proj = ensure_crs(boundary_gdf, projected_crs)
    valid_parts = [_safe_valid_geometry(g) for g in b_proj.geometry]
    valid_parts = [g for g in valid_parts if g is not None]
    if not valid_parts:
        raise AnalysisValidationError("Study-area boundary contains no valid non-empty polygons.")

    study_geom_proj = _safe_valid_geometry(unary_union(valid_parts))
    if study_geom_proj is None or study_geom_proj.area <= 0.0:
        raise AnalysisValidationError("Study-area boundary has zero projected area.")

    study_sqkm = float(study_geom_proj.area) / 1_000_000.0

    if stations_df_or_gdf is None or len(stations_df_or_gdf) == 0:
        uncov_gdf = gpd.GeoDataFrame(
            [{"layer": "Uncovered Study Area", "area_sqkm": round(study_sqkm, 4), "geometry": study_geom_proj}],
            crs=projected_crs,
        ).to_crs(CRS_GEOGRAPHIC)
        return AreaCoverageResult(
            available=True,
            area_coverage_pct=0.0,
            covered_area_sqkm=0.0,
            uncovered_area_sqkm=round(study_sqkm, 4),
            study_area_sqkm=round(study_sqkm, 4),
            radius_km=r_km,
            station_count=0,
            projected_crs=projected_crs,
            individual_buffers_wgs84=None,
            covered_union_wgs84=None,
            uncovered_area_wgs84=uncov_gdf,
            disclaimer=disclaimer,
            message="No active stations: 0.00% of study-area land lies within straight-line station buffers.",
        )

    # Convert station locations to projected metric points
    if isinstance(stations_df_or_gdf, gpd.GeoDataFrame) and "geometry" in stations_df_or_gdf.columns:
        if stations_df_or_gdf.crs is None:
            raise AnalysisValidationError("Stations GeoDataFrame has no CRS defined.")
        st_proj = ensure_crs(stations_df_or_gdf, projected_crs)
    else:
        pts_wgs = [
            Point(float(lon), float(lat))
            for lat, lon in zip(stations_df_or_gdf["latitude"], stations_df_or_gdf["longitude"])
        ]
        st_wgs = gpd.GeoDataFrame(stations_df_or_gdf.copy(), geometry=pts_wgs, crs=CRS_GEOGRAPHIC)
        st_proj = st_wgs.to_crs(projected_crs)

    indiv_rows = []
    buffers_proj = []
    for idx, row in st_proj.iterrows():
        pt = row.geometry
        if pt is None or pt.is_empty:
            continue
        buf = pt.buffer(r_m, quad_segs=32)
        if not buf.is_empty and buf.is_valid:
            buffers_proj.append(buf)
            sid = str(row[station_id_col]) if station_id_col in row else f"STN_{idx}"
            indiv_rows.append({"station_id": sid, "radius_km": r_km, "geometry": buf})

    if not buffers_proj:
        return AreaCoverageResult(
            available=True,
            area_coverage_pct=0.0,
            covered_area_sqkm=0.0,
            uncovered_area_sqkm=round(study_sqkm, 4),
            study_area_sqkm=round(study_sqkm, 4),
            radius_km=r_km,
            station_count=0,
            projected_crs=projected_crs,
            individual_buffers_wgs84=None,
            covered_union_wgs84=None,
            uncovered_area_wgs84=None,
            disclaimer=disclaimer,
            message="No valid station point geometries available for buffer calculation.",
        )

    union_geom = _safe_valid_geometry(unary_union(buffers_proj))
    clipped_cov = _safe_valid_geometry(study_geom_proj.intersection(union_geom)) if union_geom is not None else None
    cov_sqm = float(clipped_cov.area) if clipped_cov is not None else 0.0
    cov_sqm = min(cov_sqm, float(study_geom_proj.area))
    cov_sqkm = cov_sqm / 1_000_000.0
    uncov_sqkm = max(0.0, study_sqkm - cov_sqkm)
    pct = min(100.0, max(0.0, (cov_sqm / float(study_geom_proj.area)) * 100.0))

    indiv_wgs = gpd.GeoDataFrame(indiv_rows, crs=projected_crs).to_crs(CRS_GEOGRAPHIC)
    cov_wgs = (
        gpd.GeoDataFrame(
            [{"layer": "Union Buffer Coverage", "covered_area_sqkm": round(cov_sqkm, 4), "geometry": clipped_cov}],
            crs=projected_crs,
        ).to_crs(CRS_GEOGRAPHIC)
        if clipped_cov is not None and not clipped_cov.is_empty
        else None
    )

    uncov_geom = _safe_valid_geometry(study_geom_proj.difference(clipped_cov)) if clipped_cov is not None else study_geom_proj
    uncov_wgs = (
        gpd.GeoDataFrame(
            [{"layer": "Uncovered Study Area", "uncovered_area_sqkm": round(uncov_sqkm, 4), "geometry": uncov_geom}],
            crs=projected_crs,
        ).to_crs(CRS_GEOGRAPHIC)
        if uncov_geom is not None and not uncov_geom.is_empty
        else None
    )

    return AreaCoverageResult(
        available=True,
        area_coverage_pct=round(pct, 2),
        covered_area_sqkm=round(cov_sqkm, 4),
        uncovered_area_sqkm=round(uncov_sqkm, 4),
        study_area_sqkm=round(study_sqkm, 4),
        radius_km=r_km,
        station_count=len(buffers_proj),
        projected_crs=projected_crs,
        individual_buffers_wgs84=indiv_wgs,
        covered_union_wgs84=cov_wgs,
        uncovered_area_wgs84=uncov_wgs,
        disclaimer=disclaimer,
        message=(
            f"Unioned {len(buffers_proj)} circular buffer(s) of {r_km:g} km in {projected_crs}: "
            f"{cov_sqkm:.2f} km² of {study_sqkm:.2f} km² ({pct:.2f}%)."
        ),
    )
