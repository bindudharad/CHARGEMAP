"""Feature selection, missing-data policies, scaling, and mode preparation for clustering."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import geopandas as gpd
import numpy as np
import pandas as pd

from src.analysis.analysis_validation import AnalysisValidationError, verify_projected_metric_crs
from src.analysis.feature_preprocessing import preprocess_demand_features

SUPPORTED_CLUSTERING_MODES = ("geographical", "demand_profile", "combined")
SUPPORTED_CLUSTERING_SCALERS = ("none", "standard", "minmax")
SUPPORTED_MISSING_POLICIES = ("exclude", "median_impute")


@dataclass
class PreparedClusteringData:
    """Preprocessed clustering matrix aligned with eligible grid-cell records."""

    mode: str
    eligible_gdf: gpd.GeoDataFrame
    cell_ids: list[str]
    feature_columns: list[str]
    X_transformed: np.ndarray
    X_unweighted_scaled: np.ndarray
    coords_radians: np.ndarray  # (n, 2) [lat_rad, lon_rad] for geographic Haversine DBSCAN
    scaling_method: str
    missing_policy: str
    weights_normalized: dict[str, float]
    weights_applied: bool
    removed_count: int
    imputed_records: list[dict[str, Any]]
    constant_columns: list[str]
    scale_warning: str | None
    preprocessing_metadata: dict[str, Any] = field(default_factory=dict)


def normalize_feature_weights(
    feature_cols: Sequence[str],
    raw_weights: Mapping[str, float] | None,
) -> tuple[dict[str, float], bool]:
    """
    Validate and normalize non-negative feature weights to sum to 1.0.

    Returns (normalized_weights, weights_applied_flag).
    """
    if len(feature_cols) == 0:
        return {}, False
    if not raw_weights:
        equal = 1.0 / len(feature_cols)
        return {col: equal for col in feature_cols}, False

    vals: dict[str, float] = {}
    for col in feature_cols:
        w = float(raw_weights.get(col, 1.0))
        if not np.isfinite(w) or w < 0.0:
            raise AnalysisValidationError(f"Feature weight for '{col}' must be finite and >= 0 (got {w}).")
        vals[col] = w

    total = sum(vals.values())
    if total <= 0.0:
        raise AnalysisValidationError("Sum of selected feature weights must be greater than 0.")
    normed = {col: vals[col] / total for col in feature_cols}
    # Check if materially different from uniform
    uniform = 1.0 / len(feature_cols)
    is_custom = any(abs(normed[col] - uniform) > 1e-6 for col in feature_cols)
    return normed, is_custom


def prepare_clustering_inputs(
    merged_gdf: gpd.GeoDataFrame,
    mode: str = "demand_profile",
    selected_features: Sequence[str] | None = None,
    scaling_method: str = "standard",
    missing_policy: str = "exclude",
    feature_weights: Mapping[str, float] | None = None,
    combined_spatial_weight: float = 0.35,
    projected_crs: str = "EPSG:32643",
    weight_norm_power: float = 0.5,
) -> PreparedClusteringData:
    """
    Build the exact preprocessed numerical feature matrix X for clustering without mutating merged_gdf.

    Modes:
    - 'geographical': uses verified metric projected coordinates ['proj_x_m', 'proj_y_m'] (never raw degrees).
    - 'demand_profile': uses selected numerical demand attributes (never coordinates or IDs).
    - 'combined': blends standardized demand features and standardized projected coordinates using
      explicit user-configurable spatial vs. demand weighting.
    """
    mode_key = mode.strip().lower()
    if mode_key not in SUPPORTED_CLUSTERING_MODES:
        raise AnalysisValidationError(
            f"Unsupported clustering mode '{mode}'. Choose from {SUPPORTED_CLUSTERING_MODES}."
        )
    scaler_key = scaling_method.strip().lower()
    if scaler_key not in SUPPORTED_CLUSTERING_SCALERS:
        raise AnalysisValidationError(
            f"Unsupported scaling method '{scaling_method}'. Choose from {SUPPORTED_CLUSTERING_SCALERS}."
        )
    miss_key = missing_policy.strip().lower()
    if miss_key not in SUPPORTED_MISSING_POLICIES:
        raise AnalysisValidationError(
            f"Unsupported missing policy '{missing_policy}'. Choose from {SUPPORTED_MISSING_POLICIES}."
        )

    verify_projected_metric_crs(projected_crs)
    work_gdf = merged_gdf.copy().reset_index(drop=True)

    if mode_key == "geographical":
        cols = ["proj_x_m", "proj_y_m"]
    else:
        if not selected_features:
            raise AnalysisValidationError("Select at least one numerical demand attribute for clustering.")
        forbidden = {"cell_id", "latitude", "longitude", "proj_x_m", "proj_y_m", "geometry"}
        bad = [c for c in selected_features if c in forbidden]
        if bad:
            raise AnalysisValidationError(
                f"Columns {bad} cannot be used as demand-profile features."
            )
        missing_cols = [c for c in selected_features if c not in work_gdf.columns]
        if missing_cols:
            raise AnalysisValidationError(f"Selected feature(s) missing from dataset: {missing_cols}.")
        cols = list(selected_features) if mode_key == "demand_profile" else (list(selected_features) + ["proj_x_m", "proj_y_m"])

    # Coerce selected numeric columns and handle missing values
    df_no_geom = work_gdf.drop(columns=["geometry"]).copy()
    for c in cols:
        df_no_geom[c] = pd.to_numeric(df_no_geom[c], errors="coerce")

    preproc_scale = "zscore" if scaler_key == "standard" else scaler_key
    # For combined mode, never allow raw unscaled mixing of UTM metres and 0-100 demand proxies
    effective_scale = "zscore" if (mode_key == "combined" and scaler_key == "none") else preproc_scale

    scaled_df, prep_meta = preprocess_demand_features(
        df=df_no_geom,
        feature_cols=cols,
        scaling_method=effective_scale,
        missing_policy=miss_key,
        id_col="cell_id",
    )

    finite_mask = np.all(np.isfinite(scaled_df[cols].to_numpy(dtype=float)), axis=1)
    removed_count = int(np.sum(~finite_mask))
    eligible_gdf = work_gdf.loc[finite_mask].reset_index(drop=True)
    eligible_scaled = scaled_df.loc[finite_mask].reset_index(drop=True)

    if len(eligible_gdf) == 0:
        raise AnalysisValidationError("Zero eligible observations remain after handling missing/invalid values.")

    if len(prep_meta["zero_variance_cols"]) == len(cols) and effective_scale != "none":
        raise AnalysisValidationError(
            "All selected clustering features are constant (zero variance); clustering cannot distinguish profiles."
        )

    X_base = eligible_scaled[cols].to_numpy(dtype=float)

    # Apply weights cleanly
    weights_normed: dict[str, float]
    weights_applied = False

    if mode_key == "geographical":
        weights_normed = {"proj_x_m": 0.5, "proj_y_m": 0.5}
        X_weighted = X_base.copy()
    elif mode_key == "demand_profile":
        weights_normed, weights_applied = normalize_feature_weights(cols, feature_weights)
        if weights_applied:
            # Multiply each column by w_j^0.5 for L2 Euclidean or w_j^1.0 for L1 Manhattan
            w_arr = np.array([weights_normed[c] * len(cols) for c in cols], dtype=float)
            X_weighted = X_base * np.power(w_arr, weight_norm_power)
        else:
            X_weighted = X_base.copy()
    else:  # combined
        sw = float(combined_spatial_weight)
        if not (0.0 <= sw <= 1.0):
            raise AnalysisValidationError("Combined spatial weight must lie in [0.0, 1.0].")
        dw = 1.0 - sw
        demand_cols = [c for c in cols if c not in ("proj_x_m", "proj_y_m")]
        d_weights, _ = normalize_feature_weights(demand_cols, feature_weights)
        col_scales = []
        weights_normed = {}
        for c in cols:
            if c in ("proj_x_m", "proj_y_m"):
                w_c = 0.5 * sw
                # Normalize group contribution by sqrt(2) so spatial group weight matches sw
                factor = np.power(w_c * len(cols), weight_norm_power)
            else:
                w_c = d_weights[c] * dw
                factor = np.power(w_c * len(cols), weight_norm_power)
            weights_normed[c] = w_c
            col_scales.append(factor)
        X_weighted = X_base * np.asarray(col_scales, dtype=float)
        weights_applied = True

    coords_rad = np.radians(eligible_gdf[["latitude", "longitude"]].to_numpy(dtype=float))

    scale_warning = None
    if mode_key == "demand_profile" and scaler_key == "none":
        scale_warning = (
            "No scaling applied: features with larger numerical ranges or variance may dominate "
            "distance-based clustering."
        )
    elif mode_key == "combined" and scaler_key == "none":
        scale_warning = (
            "Combined mode automatically applied Z-Score standardization because UTM metres and demand "
            "indicators cannot be combined on raw unscaled units."
        )

    return PreparedClusteringData(
        mode=mode_key,
        eligible_gdf=eligible_gdf,
        cell_ids=eligible_gdf["cell_id"].astype(str).tolist(),
        feature_columns=cols,
        X_transformed=X_weighted,
        X_unweighted_scaled=X_base,
        coords_radians=coords_rad,
        scaling_method=("standard" if (mode_key == "combined" and scaler_key == "none") else scaler_key),
        missing_policy=miss_key,
        weights_normalized=weights_normed,
        weights_applied=weights_applied,
        removed_count=removed_count,
        imputed_records=prep_meta["imputed_records"],
        constant_columns=prep_meta["zero_variance_cols"],
        scale_warning=scale_warning,
        preprocessing_metadata=prep_meta,
    )
