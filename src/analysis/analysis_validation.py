"""Centralized coordinate, CRS, geometry, and feature validation for ChargeMap analysis."""

from __future__ import annotations

import math
from typing import Sequence

import pandas as pd
from pyproj import CRS

from src.geospatial.spatial_helpers import validate_lat_lon


class AnalysisValidationError(ValueError):
    """Domain-specific validation error with user-friendly diagnostic messages."""


def validate_coordinate_pair(latitude: float, longitude: float) -> tuple[float, float]:
    """Validate scalar WGS84 latitude [-90, 90] and longitude [-180, 180]."""
    try:
        return validate_lat_lon(latitude, longitude)
    except (TypeError, ValueError) as exc:
        raise AnalysisValidationError(str(exc)) from exc


def verify_projected_metric_crs(crs_spec: str) -> CRS:
    """
    Verify that a CRS is projected (not geographic degrees) and uses metre units.

    Rejects EPSG:4326 or any angular CRS for Euclidean / Manhattan distance calculations.
    """
    if not crs_spec or not str(crs_spec).strip():
        raise AnalysisValidationError("Projected CRS specification cannot be empty.")
    try:
        crs = CRS.from_user_input(crs_spec)
    except Exception as exc:
        raise AnalysisValidationError(f"Invalid CRS '{crs_spec}': {exc}") from exc

    if crs.is_geographic or not crs.is_projected:
        raise AnalysisValidationError(
            f"CRS '{crs_spec}' is geographic/unprojected. "
            "Euclidean and Manhattan distances require a projected metric CRS (e.g., EPSG:32643)."
        )

    axis_info = crs.axis_info
    if not axis_info or "metre" not in axis_info[0].unit_name.lower():
        unit_name = axis_info[0].unit_name if axis_info else "unknown"
        raise AnalysisValidationError(
            f"CRS '{crs_spec}' uses '{unit_name}' instead of metre units."
        )
    return crs


def validate_projected_xy(x: float, y: float) -> tuple[float, float]:
    """Validate finite projected (x, y) coordinates."""
    if x is None or y is None:
        raise AnalysisValidationError("Projected coordinates must not be None.")
    fx, fy = float(x), float(y)
    if not (math.isfinite(fx) and math.isfinite(fy)):
        raise AnalysisValidationError(f"Projected coordinates must be finite numbers, got ({x}, {y}).")
    return fx, fy


def validate_required_columns(
    df: pd.DataFrame | None,
    dataset_name: str,
    required_cols: Sequence[str],
) -> None:
    """Validate that a DataFrame is non-empty and contains all required columns."""
    if df is None or len(df) == 0:
        raise AnalysisValidationError(f"{dataset_name} dataset is empty or missing.")
    missing = [col for col in required_cols if col not in df.columns]
    if missing:
        raise AnalysisValidationError(
            f"{dataset_name} is missing required column(s): {missing}."
        )
