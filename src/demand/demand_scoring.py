"""Configurable weighted EV demand scoring and categorization."""

from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np
import pandas as pd

from src.utils.constants import DEFAULT_DEMAND_THRESHOLDS, DEFAULT_DEMAND_WEIGHTS

REQUIRED_SCORE_FEATURES = (
    "ev_demand_proxy",
    "population_proxy",
    "commercial_activity",
    "road_accessibility",
)


@dataclass
class DemandScoringSummary:
    """Metadata describing the weights, normalization, and score statistics."""

    weights_used: dict[str, float]
    was_normalized: bool
    normalization_note: str
    low_max: float
    medium_max: float
    mean_score: float
    min_score: float
    max_score: float
    high_count: int
    medium_count: int
    low_count: int


def validate_and_resolve_weights(
    weights: dict[str, float] | None = None,
    normalize_weights: bool = True,
) -> tuple[dict[str, float], bool, str]:
    """Validate demand feature weights and optionally normalize them to sum to 1.0."""
    resolved = dict(DEFAULT_DEMAND_WEIGHTS if weights is None else weights)

    missing_keys = [k for k in REQUIRED_SCORE_FEATURES if k not in resolved]
    if missing_keys:
        raise ValueError(f"Missing weight(s) for required demand features: {missing_keys}")

    extra_keys = [k for k in resolved if k not in REQUIRED_SCORE_FEATURES]
    if extra_keys:
        raise ValueError(f"Unexpected weight key(s): {extra_keys}")

    clean: dict[str, float] = {}
    for k in REQUIRED_SCORE_FEATURES:
        val = float(resolved[k])
        if math.isnan(val) or math.isinf(val) or val < 0.0:
            raise ValueError(f"Weight for '{k}' must be finite and non-negative, got {val}.")
        clean[k] = val

    total = sum(clean.values())
    if total <= 0.0:
        raise ValueError("Sum of demand weights must be strictly greater than zero.")

    if abs(total - 1.0) <= 1e-6:
        return clean, False, "Weights already sum to 1.0000; no normalization needed."

    if not normalize_weights:
        raise ValueError(f"Demand weights must sum to 1.0, got {total:.4f}.")

    normalized = {k: round(v / total, 6) for k, v in clean.items()}
    # Ensure exact float sum consistency on the final key
    diff = 1.0 - sum(normalized.values())
    last_key = REQUIRED_SCORE_FEATURES[-1]
    normalized[last_key] = round(normalized[last_key] + diff, 6)
    note = (
        f"Raw weights summed to {total:.4f} and were explicitly normalized "
        f"to sum to 1.0000: {normalized}."
    )
    return normalized, True, note


def categorize_demand_score(
    score: float,
    low_max: float = DEFAULT_DEMAND_THRESHOLDS["low_max"],
    medium_max: float = DEFAULT_DEMAND_THRESHOLDS["medium_max"],
) -> str:
    """Assign Low / Medium / High demand category using configurable thresholds."""
    if score < low_max:
        return "Low"
    if score < medium_max:
        return "Medium"
    return "High"


def compute_demand_scores(
    df: pd.DataFrame,
    weights: dict[str, float] | None = None,
    normalize_weights: bool = True,
    low_max: float = DEFAULT_DEMAND_THRESHOLDS["low_max"],
    medium_max: float = DEFAULT_DEMAND_THRESHOLDS["medium_max"],
) -> tuple[pd.DataFrame, DemandScoringSummary]:
    """
    Compute weighted synthetic EV demand scores (0-100) and demand categories.

    Note: The output score is a synthetic priority indicator, not a measured EV forecast.
    """
    if not (0.0 < low_max < medium_max < 100.0):
        raise ValueError(
            f"Thresholds must satisfy 0 < low_max < medium_max < 100, got ({low_max}, {medium_max})."
        )

    missing_cols = [c for c in REQUIRED_SCORE_FEATURES if c not in df.columns]
    if missing_cols:
        raise ValueError(f"Input DataFrame missing required scoring columns: {missing_cols}")

    if len(df) == 0:
        raise ValueError("Cannot compute demand scores on an empty DataFrame.")

    clean_weights, was_norm, norm_note = validate_and_resolve_weights(
        weights=weights,
        normalize_weights=normalize_weights,
    )

    out = df.copy()
    for col in REQUIRED_SCORE_FEATURES:
        series = pd.to_numeric(out[col], errors="raise")
        if series.isna().any():
            raise ValueError(f"Column '{col}' contains missing/NaN values.")
        if (series < 0.0).any() or (series > 100.0).any():
            raise ValueError(f"Column '{col}' values must be within [0, 100].")

    raw_score = np.zeros(len(out), dtype=float)
    for col, w in clean_weights.items():
        raw_score += w * out[col].to_numpy(dtype=float)

    scores = np.clip(np.round(raw_score, 2), 0.0, 100.0)
    out["demand_score"] = scores
    out["demand_category"] = [
        categorize_demand_score(float(s), low_max=low_max, medium_max=medium_max)
        for s in scores
    ]

    cats = out["demand_category"].value_counts().to_dict()
    summary = DemandScoringSummary(
        weights_used=clean_weights,
        was_normalized=was_norm,
        normalization_note=norm_note,
        low_max=float(low_max),
        medium_max=float(medium_max),
        mean_score=float(np.mean(scores)),
        min_score=float(np.min(scores)),
        max_score=float(np.max(scores)),
        high_count=int(cats.get("High", 0)),
        medium_count=int(cats.get("Medium", 0)),
        low_count=int(cats.get("Low", 0)),
    )
    return out, summary
