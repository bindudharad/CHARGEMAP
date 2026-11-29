"""Demand-profile similarity engine (Cosine Similarity, Pearson Correlation, Standardization)."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from src.analysis.distance_engine import haversine_distance
from src.analysis.feature_preprocessing import (
    FEATURE_LABELS,
    PRIMARY_DEMAND_FEATURES,
    SUPPORTED_SCALING_METHODS,
    discover_demand_features,
    preprocess_demand_features,
)

AVAILABLE_DEMAND_FEATURES: tuple[str, ...] = PRIMARY_DEMAND_FEATURES
SUPPORTED_SIMILARITY_METHODS = ("cosine", "pearson")
SUPPORTED_STANDARDIZATION_METHODS = SUPPORTED_SCALING_METHODS


@dataclass(frozen=True)
class SimilarityResult:
    """Structured result for a pairwise feature-profile similarity calculation."""

    method: str
    score: float | None
    percentage: float | None
    valid: bool
    n_features_used: int
    features_used: tuple[str, ...]
    dropped_features: tuple[str, ...] = ()
    interpretation: str = ""
    details: dict[str, Any] = field(default_factory=dict)


def get_available_demand_features(df: pd.DataFrame) -> list[str]:
    """Return the ordered list of numerical demand-profile features present in df."""
    return discover_demand_features(df).available_features


def align_feature_vectors(
    vec_a: Sequence[float] | np.ndarray | pd.Series | Mapping[str, float],
    vec_b: Sequence[float] | np.ndarray | pd.Series | Mapping[str, float],
    features: Sequence[str] | None = None,
    drop_missing: bool = True,
) -> tuple[np.ndarray, np.ndarray, tuple[str, ...], tuple[str, ...]]:
    """
    Validate and align two feature vectors into clean float64 NumPy arrays.

    Supports dict/Mapping, pd.Series, lists, and NumPy arrays.
    Never mutates input objects.
    """
    if isinstance(vec_a, Mapping) or isinstance(vec_b, Mapping):
        if not (isinstance(vec_a, Mapping) and isinstance(vec_b, Mapping)):
            raise ValueError("Both inputs must be mappings when aligning by feature name.")
        if features is not None:
            keys = list(features)
            missing_a = [k for k in keys if k not in vec_a]
            missing_b = [k for k in keys if k not in vec_b]
            if missing_a or missing_b:
                raise ValueError(
                    f"Missing requested features (A missing: {missing_a}, B missing: {missing_b})."
                )
        else:
            keys_a = set(vec_a.keys())
            keys_b = set(vec_b.keys())
            if keys_a != keys_b:
                raise ValueError(
                    f"Feature mismatch between vectors: A-only={sorted(keys_a - keys_b)}, "
                    f"B-only={sorted(keys_b - keys_a)}."
                )
            keys = sorted(keys_a)
        raw_a = np.array([np.nan if vec_a[k] is None else float(vec_a[k]) for k in keys], dtype=float)
        raw_b = np.array([np.nan if vec_b[k] is None else float(vec_b[k]) for k in keys], dtype=float)
    elif isinstance(vec_a, pd.Series) or isinstance(vec_b, pd.Series):
        if not (isinstance(vec_a, pd.Series) and isinstance(vec_b, pd.Series)):
            raise ValueError("Both inputs must be pandas Series when aligning by Series index.")
        if features is not None:
            keys = list(features)
            missing_a = [k for k in keys if k not in vec_a.index]
            missing_b = [k for k in keys if k not in vec_b.index]
            if missing_a or missing_b:
                raise ValueError(
                    f"Missing requested features (A missing: {missing_a}, B missing: {missing_b})."
                )
        else:
            if set(vec_a.index) != set(vec_b.index):
                raise ValueError("Series feature indices do not match; cannot align safely.")
            keys = list(vec_a.index)
        raw_a = pd.to_numeric(vec_a.reindex(keys), errors="coerce").to_numpy(dtype=float)
        raw_b = pd.to_numeric(vec_b.reindex(keys), errors="coerce").to_numpy(dtype=float)
    else:
        arr_a = np.asarray(vec_a, dtype=object)
        arr_b = np.asarray(vec_b, dtype=object)
        if arr_a.ndim != 1 or arr_b.ndim != 1:
            raise ValueError("Feature vectors must be 1-dimensional.")
        if len(arr_a) != len(arr_b):
            raise ValueError(
                f"Feature vector length mismatch: {len(arr_a)} vs {len(arr_b)}."
            )
        if features is not None:
            keys = list(features)
            if len(keys) != len(arr_a):
                raise ValueError("Length of feature names must match vector length.")
        else:
            keys = [f"f_{i}" for i in range(len(arr_a))]
        raw_a = np.array([np.nan if v is None else float(v) for v in arr_a], dtype=float)
        raw_b = np.array([np.nan if v is None else float(v) for v in arr_b], dtype=float)

    finite_mask = np.isfinite(raw_a) & np.isfinite(raw_b)
    if not drop_missing and not np.all(finite_mask):
        bad = [k for k, ok in zip(keys, finite_mask) if not ok]
        raise ValueError(f"Missing or non-finite values in features: {bad}.")

    kept_keys = tuple(k for k, ok in zip(keys, finite_mask) if ok)
    dropped_keys = tuple(k for k, ok in zip(keys, finite_mask) if not ok)
    return raw_a[finite_mask], raw_b[finite_mask], kept_keys, dropped_keys


def standardize_feature_matrix(
    df: pd.DataFrame,
    feature_cols: Sequence[str],
    method: str = "none",
    missing_policy: str = "exclude",
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """
    Delegate missing-data handling and reference-population scaling to feature_preprocessing.
    """
    return preprocess_demand_features(
        df=df,
        feature_cols=feature_cols,
        scaling_method=method,
        missing_policy=missing_policy,
    )


def cosine_similarity(
    vec_a: Sequence[float] | np.ndarray | pd.Series | Mapping[str, float],
    vec_b: Sequence[float] | np.ndarray | pd.Series | Mapping[str, float],
    features: Sequence[str] | None = None,
    drop_missing: bool = True,
) -> SimilarityResult:
    """
    Compute Cosine Similarity between two aligned demand feature vectors:
        cos(A, B) = (A · B) / (||A|| ||B||)

    Handles zero vectors, missing values, and floating-point bounds safely.
    """
    a, b, kept, dropped = align_feature_vectors(
        vec_a, vec_b, features=features, drop_missing=drop_missing
    )
    if len(kept) == 0:
        return SimilarityResult(
            method="Cosine Similarity",
            score=None,
            percentage=None,
            valid=False,
            n_features_used=0,
            features_used=kept,
            dropped_features=dropped,
            interpretation="Cosine similarity is undefined: no valid paired feature values remain.",
        )

    norm_a = float(np.linalg.norm(a))
    norm_b = float(np.linalg.norm(b))
    if norm_a == 0.0 or norm_b == 0.0:
        return SimilarityResult(
            method="Cosine Similarity",
            score=None,
            percentage=None,
            valid=False,
            n_features_used=len(kept),
            features_used=kept,
            dropped_features=dropped,
            interpretation="Cosine similarity is undefined when either feature vector has zero magnitude (||v|| = 0).",
            details={"dot_product": 0.0, "norm_a": norm_a, "norm_b": norm_b},
        )

    dot_val = float(np.dot(a, b))
    raw_cos = dot_val / (norm_a * norm_b)
    score = float(np.clip(raw_cos, -1.0, 1.0))

    # Percentage representation is only unambiguous for non-negative profiles (e.g. 0-100 raw or min-max)
    all_non_negative = bool(np.all(a >= 0.0) and np.all(b >= 0.0))
    pct = round(score * 100.0, 2) if (all_non_negative and score >= 0.0) else None

    if score >= 0.95:
        qual = "Very high directional profile alignment"
    elif score >= 0.80:
        qual = "Strong demand-profile similarity"
    elif score >= 0.50:
        qual = "Moderate demand-profile similarity"
    elif score >= 0.0:
        qual = "Low directional profile alignment"
    else:
        qual = "Opposing standardized demand deviations"

    interp = (
        f"{qual} (cos = {score:.4f}"
        + (f", {pct:.2f}% alignment on non-negative features" if pct is not None else "")
        + "). Note: Cosine similarity compares feature proportions, not geographic proximity."
    )

    return SimilarityResult(
        method="Cosine Similarity",
        score=score,
        percentage=pct,
        valid=True,
        n_features_used=len(kept),
        features_used=kept,
        dropped_features=dropped,
        interpretation=interp,
        details={
            "vec_a": [float(v) for v in a],
            "vec_b": [float(v) for v in b],
            "products": [float(x * y) for x, y in zip(a, b)],
            "dot_product": dot_val,
            "norm_a": norm_a,
            "norm_b": norm_b,
            "all_non_negative": all_non_negative,
        },
    )


def pearson_correlation(
    vec_a: Sequence[float] | np.ndarray | pd.Series | Mapping[str, float],
    vec_b: Sequence[float] | np.ndarray | pd.Series | Mapping[str, float],
    features: Sequence[str] | None = None,
    drop_missing: bool = True,
    min_observations: int = 2,
) -> SimilarityResult:
    """
    Compute Pearson correlation coefficient r between two aligned demand feature vectors.

    Measures linear co-variation across features (not absolute magnitude equality).
    Returns valid=False when observations < min_observations or either vector is constant.
    """
    a, b, kept, dropped = align_feature_vectors(
        vec_a, vec_b, features=features, drop_missing=drop_missing
    )
    if len(kept) < min_observations:
        return SimilarityResult(
            method="Pearson Correlation",
            score=None,
            percentage=None,
            valid=False,
            n_features_used=len(kept),
            features_used=kept,
            dropped_features=dropped,
            interpretation=(
                f"Pearson correlation requires at least {min_observations} valid paired features "
                f"(received {len(kept)})."
            ),
        )

    mean_a = float(np.mean(a))
    mean_b = float(np.mean(b))
    da = a - mean_a
    db = b - mean_b
    norm_da = float(np.linalg.norm(da))
    norm_db = float(np.linalg.norm(db))

    if norm_da == 0.0 or norm_db == 0.0:
        return SimilarityResult(
            method="Pearson Correlation",
            score=None,
            percentage=None,
            valid=False,
            n_features_used=len(kept),
            features_used=kept,
            dropped_features=dropped,
            interpretation=(
                "Pearson correlation is undefined for a constant feature vector "
                "(zero variance across selected features)."
            ),
            details={"mean_a": mean_a, "mean_b": mean_b, "std_a": 0.0 if norm_da == 0 else norm_da},
        )

    raw_r = float(np.dot(da, db) / (norm_da * norm_db))
    score = float(np.clip(raw_r, -1.0, 1.0))

    if score >= 0.7:
        qual = "Strong positive linear relationship"
    elif score >= 0.3:
        qual = "Moderate positive linear relationship"
    elif score > -0.3:
        qual = "Weak or no linear relationship"
    elif score > -0.7:
        qual = "Moderate negative linear relationship"
    else:
        qual = "Strong negative linear relationship"

    small_sample_note = " (caution: n < 3 features)" if len(kept) < 3 else ""
    interp = (
        f"{qual} (r = {score:.4f}){small_sample_note}. "
        "Correlation measures linear pattern co-variation, not equal feature magnitudes or geographic closeness."
    )

    return SimilarityResult(
        method="Pearson Correlation",
        score=score,
        percentage=None,  # Pearson r in [-1, 1] is not a percentage
        valid=True,
        n_features_used=len(kept),
        features_used=kept,
        dropped_features=dropped,
        interpretation=interp,
        details={
            "vec_a": [float(v) for v in a],
            "vec_b": [float(v) for v in b],
            "mean_a": mean_a,
            "mean_b": mean_b,
            "centered_a": [float(v) for v in da],
            "centered_b": [float(v) for v in db],
            "sum_sq_a": float(np.dot(da, da)),
            "sum_sq_b": float(np.dot(db, db)),
            "covariance_num": float(np.dot(da, db)),
            "denom": norm_da * norm_db,
        },
    )


def compute_similarity_matrix(
    df: pd.DataFrame,
    id_col: str,
    feature_cols: Sequence[str],
    method: str = "cosine",
    standardize: str = "none",
    missing_policy: str = "exclude",
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """
    Compute a vectorized pairwise similarity matrix across rows of df.

    Returns (matrix_df, metadata) without mutating df. Undefined pairs (zero-norm or
    constant-vector rows) are represented cleanly as NaN.
    """
    method_key = method.strip().lower()
    if method_key not in SUPPORTED_SIMILARITY_METHODS:
        raise ValueError(
            f"Unsupported similarity method '{method}'. Choose from {SUPPORTED_SIMILARITY_METHODS}."
        )
    if df is None or len(df) == 0:
        raise ValueError("Input DataFrame must contain at least one row.")
    if len(feature_cols) == 0:
        raise ValueError("Select at least one feature column.")
    if method_key == "pearson" and len(feature_cols) < 2:
        raise ValueError("Pearson correlation requires at least 2 selected feature columns.")

    scaled_df, scaling_meta = standardize_feature_matrix(
        df, feature_cols, method=standardize, missing_policy=missing_policy
    )
    ids = scaled_df[id_col].astype(str).tolist()
    mat = scaled_df[list(feature_cols)].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)

    # Check if any rows contain NaNs; if so, compute safely pairwise, else fast BLAS matmul
    has_nans = bool(np.isnan(mat).any())
    n = mat.shape[0]
    sim_mat = np.full((n, n), np.nan, dtype=float)

    if not has_nans:
        work = mat if method_key == "cosine" else (mat - np.mean(mat, axis=1, keepdims=True))
        norms = np.linalg.norm(work, axis=1)
        valid_rows = norms > 0.0
        if np.any(valid_rows):
            normalized = np.zeros_like(work)
            normalized[valid_rows] = work[valid_rows] / norms[valid_rows, None]
            prod = normalized @ normalized.T
            prod = np.clip(prod, -1.0, 1.0)
            valid_mask = np.outer(valid_rows, valid_rows)
            sim_mat[valid_mask] = prod[valid_mask]
    else:
        fn = cosine_similarity if method_key == "cosine" else pearson_correlation
        for i in range(n):
            for j in range(i, n):
                res = fn(mat[i], mat[j], features=feature_cols, drop_missing=True)
                if res.valid and res.score is not None:
                    sim_mat[i, j] = res.score
                    sim_mat[j, i] = res.score

    matrix_df = pd.DataFrame(sim_mat, index=ids, columns=ids)
    return matrix_df, {
        "method": method_key,
        "standardization": scaling_meta,
        "features": list(feature_cols),
    }


def rank_similar_zones(
    df: pd.DataFrame,
    reference_id: str,
    feature_cols: Sequence[str],
    id_col: str = "cell_id",
    method: str = "cosine",
    standardize: str = "none",
    missing_policy: str = "exclude",
    top_n: int = 10,
    include_geo_distance: bool = True,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """
    Rank all other zones by demand-profile similarity to reference_id.

    Explicitly separates demand-profile similarity from geographical Haversine distance
    so users can see that similar zones need not be geographically adjacent.
    """
    if id_col not in df.columns:
        raise ValueError(f"Column '{id_col}' not found in DataFrame.")
    matches = df[df[id_col].astype(str) == str(reference_id)]
    if len(matches) == 0:
        raise ValueError(f"Reference ID '{reference_id}' not found.")

    method_key = method.strip().lower()
    if method_key not in SUPPORTED_SIMILARITY_METHODS:
        raise ValueError(
            f"Unsupported similarity method '{method}'. Choose from {SUPPORTED_SIMILARITY_METHODS}."
        )
    if method_key == "pearson" and len(feature_cols) < 2:
        raise ValueError("Pearson correlation requires at least 2 selected features.")

    scaled_df, scaling_meta = standardize_feature_matrix(
        df, feature_cols, method=standardize, missing_policy=missing_policy
    )
    ref_idx = scaled_df.index[scaled_df[id_col].astype(str) == str(reference_id)][0]
    ref_vec = scaled_df.loc[ref_idx, list(feature_cols)]

    ref_lat = float(df.loc[ref_idx, "latitude"]) if "latitude" in df.columns else None
    ref_lon = float(df.loc[ref_idx, "longitude"]) if "longitude" in df.columns else None

    fn = cosine_similarity if method_key == "cosine" else pearson_correlation
    rows: list[dict[str, Any]] = []

    for idx, row in scaled_df.iterrows():
        cid = str(row[id_col])
        if cid == str(reference_id):
            continue
        res = fn(ref_vec, row[list(feature_cols)], features=feature_cols, drop_missing=True)
        geo_km = None
        if include_geo_distance and ref_lat is not None and ref_lon is not None and "latitude" in df.columns and "longitude" in df.columns:
            geo_km = round(
                haversine_distance(
                    ref_lat,
                    ref_lon,
                    float(df.loc[idx, "latitude"]),
                    float(df.loc[idx, "longitude"]),
                ).distance_km
                or 0.0,
                3,
            )

        rec: dict[str, Any] = {
            id_col: cid,
            "zone_type": str(df.loc[idx, "zone_type"]) if "zone_type" in df.columns else "N/A",
            "demand_score": round(float(df.loc[idx, "demand_score"]), 2) if "demand_score" in df.columns else None,
            "demand_category": str(df.loc[idx, "demand_category"]) if "demand_category" in df.columns else "N/A",
            "similarity_method": res.method,
            "similarity_score": round(res.score, 4) if res.score is not None else np.nan,
            "similarity_pct": res.percentage,
            "valid": res.valid,
            "geo_distance_km": geo_km,
        }
        rows.append(rec)

    ranked = pd.DataFrame(rows)
    if len(ranked) > 0:
        ranked = ranked.sort_values(
            by=["valid", "similarity_score"],
            ascending=[False, False],
            na_position="last",
        ).reset_index(drop=True)
        ranked.insert(0, "rank", range(1, len(ranked) + 1))
        if top_n > 0:
            ranked = ranked.head(int(top_n)).copy()

    return ranked, {
        "reference_id": str(reference_id),
        "method": method_key,
        "standardization": scaling_meta,
        "features": list(feature_cols),
    }


def find_analytical_similarity_cases(
    demand_df: pd.DataFrame,
    feature_cols: Sequence[str],
    id_col: str = "cell_id",
) -> dict[str, dict[str, Any]]:
    """
    Discover real project pairs illustrating key similarity concepts (Part 8.4):
    1. 'distant_similar': High cosine similarity despite large geographical separation.
    2. 'different_magnitude_similar': High cosine similarity despite differing overall demand magnitudes.
    3. 'contrasting_patterns': Lowest cosine similarity pair showing distinct activity mixes.
    """
    if demand_df is None or len(demand_df) < 2 or len(feature_cols) == 0:
        return {}

    sim_mat, _ = compute_similarity_matrix(demand_df, id_col=id_col, feature_cols=feature_cols, method="cosine")
    ids = demand_df[id_col].astype(str).tolist()
    lats = demand_df["latitude"].to_numpy(dtype=float)
    lons = demand_df["longitude"].to_numpy(dtype=float)
    vecs = demand_df[list(feature_cols)].to_numpy(dtype=float)
    norms = np.linalg.norm(vecs, axis=1)

    sim_arr = sim_mat.to_numpy(dtype=float)
    n = len(ids)

    best_distant = None
    best_distant_score = -1.0
    best_mag = None
    best_mag_score = -1.0
    best_contrast = None
    best_contrast_val = 2.0

    # Sample top/diverse pairs efficiently (O(N^2) for N=315 is ~49k fast numpy ops)
    for i in range(n):
        for j in range(i + 1, n):
            s = sim_arr[i, j]
            if not math.isfinite(s):
                continue
            d_km = haversine_distance(lats[i], lons[i], lats[j], lons[j]).distance_km or 0.0
            norm_ratio = max(norms[i], norms[j]) / max(min(norms[i], norms[j]), 1e-6)

            if d_km >= 3.0 and s > best_distant_score:
                best_distant_score = s
                best_distant = (i, j, s, d_km, norm_ratio)

            if norm_ratio >= 1.25 and s > best_mag_score:
                best_mag_score = s
                best_mag = (i, j, s, d_km, norm_ratio)

            if s < best_contrast_val:
                best_contrast_val = s
                best_contrast = (i, j, s, d_km, norm_ratio)

    cases: dict[str, dict[str, Any]] = {}
    for key, label, tup in (
        ("distant_similar", "High Similarity Despite Geographic Separation (>= 3 km)", best_distant),
        ("different_magnitude_similar", "Similar Pattern, Different Demand Magnitude", best_mag),
        ("contrasting_patterns", "Contrasting Activity Patterns (Lowest Cosine)", best_contrast),
    ):
        if tup is not None:
            i, j, s, d_km, norm_ratio = tup
            cases[key] = {
                "label": label,
                "cell_a_id": ids[i],
                "cell_b_id": ids[j],
                "cosine_similarity": round(float(s), 4),
                "geo_distance_km": round(float(d_km), 3),
                "norm_ratio": round(float(norm_ratio), 2),
            }
    return cases
