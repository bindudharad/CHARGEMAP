"""Underserved-area identification, gap classification, and transparent ranking."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.coverage.coverage_engine import (
    STATUS_UNAVAILABLE,
    STATUS_UNCOVERED,
    STATUS_UNREACHABLE,
    CoverageEvaluationResult,
)


@dataclass
class GapAnalysisResult:
    """Structured underserved-cell dataset, summary counts, and ranking metadata."""

    uncovered_df: pd.DataFrame
    uncovered_count: int
    total_evaluated_cells: int
    uncovered_pct_of_evaluated: float | None
    uncovered_demand_weight: float | None
    demand_quantile_q33: float | None
    demand_quantile_q67: float | None
    long_distance_cutoff_km: float
    classification_counts: dict[str, int]
    ranking_basis: str
    priority_formula_note: str


def _minmax_norm(values: np.ndarray) -> np.ndarray:
    finite = np.isfinite(values)
    if not np.any(finite):
        return np.zeros_like(values, dtype=float)
    vmin = float(np.min(values[finite]))
    vmax = float(np.max(values[finite]))
    if vmax <= vmin:
        return np.where(finite, 0.5, 0.0)
    out = np.zeros_like(values, dtype=float)
    out[finite] = (values[finite] - vmin) / (vmax - vmin)
    return out


def analyze_coverage_gaps(
    evaluation: CoverageEvaluationResult,
    sort_by: str = "uncovered_demand_weight",
    long_distance_multiplier: float = 1.5,
    demand_priority_weight: float = 0.60,
    distance_priority_weight: float = 0.40,
    high_demand_cutoff: float | None = None,
    medium_demand_cutoff: float | None = None,
) -> GapAnalysisResult:
    """
    Identify and transparently classify uncovered demand grid cells.

    Excludes cells with UNAVAILABLE routing status from the uncovered set so routing
    failures are never mislabelled as uncovered demand areas.
    """
    if long_distance_multiplier <= 1.0:
        raise AnalysisValidationError("Long-distance multiplier must be > 1.0.")
    if demand_priority_weight < 0.0 or distance_priority_weight < 0.0:
        raise AnalysisValidationError("Priority weights must be non-negative.")
    if (demand_priority_weight + distance_priority_weight) <= 0.0:
        raise AnalysisValidationError("Sum of priority weights must be > 0.")

    df = evaluation.cell_results_df.copy()
    evaluated_df = df[df["coverage_status"] != STATUS_UNAVAILABLE].copy()
    uncovered_mask = df["coverage_status"].isin([STATUS_UNCOVERED, STATUS_UNREACHABLE])
    uncov = df[uncovered_mask].copy()

    long_cutoff_km = round(evaluation.threshold_km * float(long_distance_multiplier), 3)
    has_weights = evaluation.weight_status.available

    # Compute dataset-relative quantiles from the full evaluated demand distribution
    q33: float | None = None
    q67: float | None = None
    if has_weights and len(evaluated_df) > 0:
        w_all = pd.to_numeric(evaluated_df["demand_weight"], errors="coerce").dropna().to_numpy(dtype=float)
        if len(w_all) > 0:
            q33 = round(float(np.percentile(w_all, 33.33)), 2)
            q67 = round(float(np.percentile(w_all, 66.67)), 2)

    eff_high = float(high_demand_cutoff) if high_demand_cutoff is not None else (q67 if q67 is not None else 65.0)
    eff_med = float(medium_demand_cutoff) if medium_demand_cutoff is not None else (q33 if q33 is not None else 35.0)

    if len(uncov) == 0:
        empty_cols = list(df.columns) + [
            "uncovered_demand_contribution",
            "distance_excess_km",
            "relative_demand_tier",
            "gap_classification",
            "illustrative_priority_index",
            "gap_rank",
        ]
        return GapAnalysisResult(
            uncovered_df=pd.DataFrame(columns=empty_cols),
            uncovered_count=0,
            total_evaluated_cells=int(len(evaluated_df)),
            uncovered_pct_of_evaluated=0.0 if len(evaluated_df) > 0 else None,
            uncovered_demand_weight=0.0 if has_weights else None,
            demand_quantile_q33=q33,
            demand_quantile_q67=q67,
            long_distance_cutoff_km=long_cutoff_km,
            classification_counts={},
            ranking_basis=sort_by,
            priority_formula_note="No uncovered cells under the current threshold.",
        )

    w_series = pd.to_numeric(uncov["demand_weight"], errors="coerce") if has_weights else pd.Series(np.nan, index=uncov.index)
    d_series = pd.to_numeric(uncov["nearest_distance_km"], errors="coerce")

    uncov["uncovered_demand_contribution"] = np.round(w_series, 4) if has_weights else np.nan
    uncov["distance_excess_km"] = np.round(d_series - evaluation.threshold_km, 4)

    tiers: list[str] = []
    classifications: list[str] = []
    for _, row in uncov.iterrows():
        w_val = row["uncovered_demand_contribution"]
        d_val = row["nearest_distance_km"]
        is_unreach = str(row["coverage_status"]) == STATUS_UNREACHABLE

        if not has_weights or pd.isna(w_val):
            tier = "Unweighted"
        elif float(w_val) >= eff_high:
            tier = "High"
        elif float(w_val) >= eff_med:
            tier = "Medium"
        else:
            tier = "Low"
        tiers.append(tier)

        is_long_gap = is_unreach or (pd.notna(d_val) and float(d_val) > long_cutoff_km)
        if tier == "High" and not is_long_gap:
            cls_label = "Nearby high-demand uncovered area"
        elif tier == "High" and is_long_gap:
            cls_label = "High-demand uncovered area (Long-distance gap)"
        elif is_long_gap:
            cls_label = "Long-distance accessibility gap"
        elif tier == "Medium":
            cls_label = "Medium-demand uncovered area"
        elif tier == "Low":
            cls_label = "Low-demand uncovered area"
        else:
            cls_label = "Uncovered area (Weight unavailable)"
        classifications.append(cls_label)

    uncov["relative_demand_tier"] = tiers
    uncov["gap_classification"] = classifications

    # Transparent normalized priority index (explicitly marked illustrative, not an official model)
    tot_pw = demand_priority_weight + distance_priority_weight
    wn_dem = demand_priority_weight / tot_pw
    wn_dist = distance_priority_weight / tot_pw
    norm_dem = _minmax_norm(w_series.to_numpy(dtype=float)) if has_weights else np.zeros(len(uncov))
    # For unreachable cells with NaN distance, treat normalized distance term as 1.0 (worst accessibility)
    raw_dist = d_series.to_numpy(dtype=float)
    finite_d = np.isfinite(raw_dist)
    max_d_fill = float(np.max(raw_dist[finite_d])) if np.any(finite_d) else evaluation.threshold_km
    filled_dist = np.where(finite_d, raw_dist, max_d_fill)
    norm_dist = _minmax_norm(filled_dist)
    if has_weights:
        priority_idx = np.round(wn_dem * norm_dem + wn_dist * norm_dist, 4)
    else:
        priority_idx = np.round(norm_dist, 4)
    uncov["illustrative_priority_index"] = priority_idx

    sort_map: dict[str, tuple[list[str], list[bool]]] = {
        "uncovered_demand_weight": (
            ["uncovered_demand_contribution", "nearest_distance_km"],
            [False, False],
        ),
        "nearest_distance_km": (
            ["nearest_distance_km", "uncovered_demand_contribution"],
            [False, False],
        ),
        "ev_demand_proxy": (
            ["ev_demand_proxy", "nearest_distance_km"],
            [False, False],
        ),
        "illustrative_priority_index": (
            ["illustrative_priority_index", "uncovered_demand_contribution"],
            [False, False],
        ),
    }
    sort_cols, ascending_flags = sort_map.get(
        sort_by,
        (["uncovered_demand_contribution", "nearest_distance_km"], [False, False]),
    )
    valid_sort_cols = [c for c in sort_cols if c in uncov.columns and not uncov[c].isna().all()]
    if valid_sort_cols:
        valid_flags = ascending_flags[: len(valid_sort_cols)]
        uncov = uncov.sort_values(by=valid_sort_cols, ascending=valid_flags, na_position="last")
    uncov = uncov.reset_index(drop=True)
    uncov["gap_rank"] = np.arange(1, len(uncov) + 1)

    n_eval = int(len(evaluated_df))
    uncov_pct = round(100.0 * len(uncov) / n_eval, 2) if n_eval > 0 else None
    uncov_w_sum = round(float(w_series.sum()), 2) if has_weights else None
    cls_counts = {str(k): int(v) for k, v in uncov["gap_classification"].value_counts().to_dict().items()}

    formula_note = (
        f"Illustrative Priority Index = {wn_dem:.2f} * minmax(demand_weight) + "
        f"{wn_dist:.2f} * minmax(nearest_distance_km). Relative quantile cutoffs: "
        f"Medium >= {eff_med:.2f}, High >= {eff_high:.2f}; Long-distance cutoff > {long_cutoff_km:.2f} km. "
        "Prototype exploratory ranking only — not an official municipal priority standard."
    )

    return GapAnalysisResult(
        uncovered_df=uncov,
        uncovered_count=int(len(uncov)),
        total_evaluated_cells=n_eval,
        uncovered_pct_of_evaluated=uncov_pct,
        uncovered_demand_weight=uncov_w_sum,
        demand_quantile_q33=q33,
        demand_quantile_q67=q67,
        long_distance_cutoff_km=long_cutoff_km,
        classification_counts=cls_counts,
        ranking_basis=sort_by,
        priority_formula_note=formula_note,
    )
