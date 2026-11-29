"""Feature discovery, missing-data policy, and reference-population scaling for similarity analysis."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

import numpy as np
import pandas as pd

PRIMARY_DEMAND_FEATURES: tuple[str, ...] = (
    "ev_demand_proxy",
    "population_proxy",
    "commercial_activity",
    "employment_activity",
    "institutional_activity",
    "transport_activity",
    "road_accessibility",
)

FEATURE_LABELS: dict[str, str] = {
    "ev_demand_proxy": "EV Demand Proxy",
    "population_proxy": "Population Proxy",
    "commercial_activity": "Commercial Activity",
    "employment_activity": "Employment Activity",
    "institutional_activity": "Institutional Activity",
    "transport_activity": "Transport Activity",
    "road_accessibility": "Road Accessibility",
}

EXCLUDED_COLUMN_REASONS: dict[str, str] = {
    "cell_id": "Grid cell identifier",
    "row_index": "Grid row index",
    "column_index": "Grid column index",
    "grid_size_m": "Grid cell resolution metadata",
    "area_sqm": "Grid cell area (square metres)",
    "area_sqkm": "Grid cell area (square kilometres)",
    "latitude": "Geographic coordinate (excluded from profile similarity/clustering)",
    "longitude": "Geographic coordinate (excluded from profile similarity/clustering)",
    "centroid_latitude": "Grid centroid latitude (excluded from profile features)",
    "centroid_longitude": "Grid centroid longitude (excluded from profile features)",
    "proj_x_m": "Projected Easting coordinate (used only in geographical/combined mode)",
    "proj_y_m": "Projected Northing coordinate (used only in geographical/combined mode)",
    "zone_type": "Categorical urban zone label",
    "demand_score": "Composite weighted index (excluded to avoid double-counting base indicators)",
    "demand_category": "Categorical demand tier",
    "data_origin": "Provenance tag",
    "scenario_id": "Scenario identifier",
    "random_seed": "Reproducibility seed",
    "cluster_id": "Previous clustering label",
    "cluster_label": "Previous clustering label",
    "geometry": "GIS geometry object",
}

SUPPORTED_SCALING_METHODS = ("none", "minmax", "zscore")
SUPPORTED_MISSING_POLICIES = ("exclude", "median_impute")


@dataclass(frozen=True)
class FeatureDiscoveryReport:
    """Summary of available numerical demand features and excluded metadata columns."""

    available_features: list[str]
    excluded_columns: list[dict[str, str]]
    missing_counts: dict[str, int]
    constant_features: list[str]
    feature_ranges: dict[str, tuple[float, float]]


def discover_demand_features(df: pd.DataFrame | None) -> FeatureDiscoveryReport:
    """Inspect an actual demand DataFrame to report analytical features and excluded columns."""
    if df is None or len(df) == 0:
        return FeatureDiscoveryReport(
            available_features=[],
            excluded_columns=[],
            missing_counts={},
            constant_features=[],
            feature_ranges={},
        )

    available = [col for col in PRIMARY_DEMAND_FEATURES if col in df.columns]
    # Include any extra numeric columns not in the excluded list
    for col in df.columns:
        if col in available or col in EXCLUDED_COLUMN_REASONS:
            continue
        if pd.api.types.is_numeric_dtype(df[col]) and not pd.api.types.is_bool_dtype(df[col]):
            available.append(col)

    excluded: list[dict[str, str]] = []
    for col in df.columns:
        if col not in available:
            excluded.append(
                {
                    "column": str(col),
                    "reason": EXCLUDED_COLUMN_REASONS.get(
                        str(col), "Non-analytical identifier or non-numeric attribute"
                    ),
                }
            )

    missing_counts: dict[str, int] = {}
    constant_features: list[str] = []
    feature_ranges: dict[str, tuple[float, float]] = {}

    for col in available:
        num = pd.to_numeric(df[col], errors="coerce")
        missing_counts[col] = int(num.isna().sum())
        valid = num.dropna()
        if len(valid) == 0:
            constant_features.append(col)
            feature_ranges[col] = (0.0, 0.0)
        else:
            mn = float(valid.min())
            mx = float(valid.max())
            feature_ranges[col] = (mn, mx)
            if mx == mn:
                constant_features.append(col)

    return FeatureDiscoveryReport(
        available_features=available,
        excluded_columns=excluded,
        missing_counts=missing_counts,
        constant_features=constant_features,
        feature_ranges=feature_ranges,
    )


def preprocess_demand_features(
    df: pd.DataFrame,
    feature_cols: Sequence[str],
    scaling_method: str = "none",
    missing_policy: str = "exclude",
    id_col: str = "cell_id",
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """
    Apply missing-data policy and feature-wise scaling across the reference DataFrame.

    Never mutates the input DataFrame. Fits scaling parameters across the same reference
    population for all profiles and tracks any median-imputed entries explicitly.
    """
    scale_key = scaling_method.strip().lower()
    if scale_key not in SUPPORTED_SCALING_METHODS:
        raise ValueError(
            f"Unsupported scaling method '{scaling_method}'. Choose from {SUPPORTED_SCALING_METHODS}."
        )
    miss_key = missing_policy.strip().lower()
    if miss_key not in SUPPORTED_MISSING_POLICIES:
        raise ValueError(
            f"Unsupported missing-data policy '{missing_policy}'. Choose from {SUPPORTED_MISSING_POLICIES}."
        )

    missing_cols = [c for c in feature_cols if c not in df.columns]
    if missing_cols:
        raise ValueError(f"Feature columns missing from DataFrame: {missing_cols}.")

    out = df.copy()
    imputed_records: list[dict[str, Any]] = []
    medians_used: dict[str, float] = {}

    for col in feature_cols:
        series = pd.to_numeric(out[col], errors="coerce").astype(float)
        if miss_key == "median_impute" and series.isna().any():
            valid_vals = series.dropna()
            if len(valid_vals) > 0:
                med = float(valid_vals.median())
                medians_used[col] = med
                na_mask = series.isna()
                for row_idx in out.index[na_mask]:
                    rid = str(out.loc[row_idx, id_col]) if id_col in out.columns else str(row_idx)
                    imputed_records.append({"record_id": rid, "feature": col, "imputed_value": round(med, 4)})
                series = series.fillna(med)
        out[col] = series

    zero_var_cols: list[str] = []
    stats: dict[str, dict[str, float]] = {}

    for col in feature_cols:
        series = out[col].astype(float)
        if scale_key == "none":
            if series.notna().any():
                stats[col] = {"min": float(series.min()), "max": float(series.max())}
            continue

        if scale_key == "zscore":
            mean_val = float(series.mean(skipna=True)) if series.notna().any() else 0.0
            std_val = float(series.std(ddof=0, skipna=True)) if series.notna().any() else 0.0
            if not math.isfinite(std_val) or std_val == 0.0:
                zero_var_cols.append(col)
                out[col] = np.where(series.notna(), 0.0, np.nan)
            else:
                out[col] = (series - mean_val) / std_val
            stats[col] = {"mean": mean_val, "std": std_val}
        else:  # minmax
            min_val = float(series.min(skipna=True)) if series.notna().any() else 0.0
            max_val = float(series.max(skipna=True)) if series.notna().any() else 0.0
            span = max_val - min_val
            if not math.isfinite(span) or span == 0.0:
                zero_var_cols.append(col)
                out[col] = np.where(series.notna(), 0.0, np.nan)
            else:
                out[col] = (series - min_val) / span
            stats[col] = {"min": min_val, "max": max_val}

    scale_warning = (
        "Raw values active: features with larger numerical magnitudes or variance may dominate unscaled comparisons."
        if scale_key == "none"
        else f"Applied reference-population '{scale_key}' scaling cleanly without mutating source data."
    )

    return out, {
        "method": scale_key,
        "missing_policy": miss_key,
        "zero_variance_cols": zero_var_cols,
        "imputed_records": imputed_records,
        "medians_used": medians_used,
        "stats": stats,
        "scale_warning": scale_warning,
    }
