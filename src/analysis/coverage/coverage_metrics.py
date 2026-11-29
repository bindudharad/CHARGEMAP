"""Coverage KPI metrics, distance-band distributions, station assignments, and cluster summaries."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np
import pandas as pd

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.coverage.coverage_engine import (
    STATUS_COVERED,
    STATUS_UNAVAILABLE,
    STATUS_UNCOVERED,
    STATUS_UNREACHABLE,
    CoverageEvaluationResult,
)

DEFAULT_DISTANCE_BAND_CUTOFFS_KM: tuple[float, ...] = (1.0, 2.0, 3.0, 5.0)


@dataclass(frozen=True)
class CoverageMetricsReport:
    """Comprehensive coverage, demand-weighted coverage, and accessibility KPI summary."""

    total_cells: int
    evaluated_cells: int
    covered_cells: int
    uncovered_cells: int
    unreachable_cells: int
    unavailable_cells: int
    count_coverage_pct: float | None
    weighted_coverage_available: bool
    demand_weighted_coverage_pct: float | None
    total_demand_weight: float | None
    covered_demand_weight: float | None
    uncovered_demand_weight: float | None
    uncovered_demand_pct: float | None
    mean_nearest_km: float | None
    median_nearest_km: float | None
    p90_nearest_km: float | None
    max_nearest_km: float | None
    is_partial_result: bool
    metadata: dict[str, Any]


def compute_coverage_metrics(evaluation: CoverageEvaluationResult) -> CoverageMetricsReport:
    """
    Compute count-based coverage, demand-weighted coverage, uncovered weight, and distance KPIs.

    Explicitly omits or marks metrics unavailable when evaluation pairs are missing or
    demand weights are invalid.
    """
    df = evaluation.cell_results_df
    total_cells = int(len(df))
    if total_cells == 0:
        raise AnalysisValidationError("Cannot compute metrics on an empty coverage evaluation.")

    covered_mask = df["coverage_status"] == STATUS_COVERED
    uncovered_mask = df["coverage_status"] == STATUS_UNCOVERED
    unreachable_mask = df["coverage_status"] == STATUS_UNREACHABLE
    unavailable_mask = df["coverage_status"] == STATUS_UNAVAILABLE

    covered_cells = int(covered_mask.sum())
    uncovered_cells = int(uncovered_mask.sum())
    unreachable_cells = int(unreachable_mask.sum())
    unavailable_cells = int(unavailable_mask.sum())
    evaluated_cells = covered_cells + uncovered_cells + unreachable_cells
    not_covered_evaluated = uncovered_cells + unreachable_cells

    is_partial = unavailable_cells > 0 or not evaluation.is_complete_evaluation
    # Do not publish a definitive coverage % if > 50% of cells are unevaluated
    if evaluated_cells == 0 or (unavailable_cells > 0 and evaluated_cells < total_cells * 0.5):
        count_cov_pct: float | None = None
    else:
        count_cov_pct = round(100.0 * covered_cells / evaluated_cells, 2)

    ws = evaluation.weight_status
    if ws.available and count_cov_pct is not None:
        eval_df = df[~unavailable_mask]
        weights = pd.to_numeric(eval_df["demand_weight"], errors="coerce").to_numpy(dtype=float)
        indicators = np.where(eval_df["coverage_status"] == STATUS_COVERED, 1.0, 0.0)
        total_w = float(np.sum(weights))
        if total_w > 0.0 and np.all(np.isfinite(weights)):
            cov_w = float(np.sum(weights * indicators))
            uncov_w = float(np.sum(weights * (1.0 - indicators)))
            w_cov_pct: float | None = round(100.0 * cov_w / total_w, 2)
            w_uncov_pct: float | None = round(100.0 * uncov_w / total_w, 2)
            total_w_out: float | None = round(total_w, 2)
            cov_w_out: float | None = round(cov_w, 2)
            uncov_w_out: float | None = round(uncov_w, 2)
            weighted_avail = True
        else:
            weighted_avail = False
            w_cov_pct = w_uncov_pct = total_w_out = cov_w_out = uncov_w_out = None
    else:
        weighted_avail = False
        w_cov_pct = w_uncov_pct = total_w_out = cov_w_out = uncov_w_out = None

    valid_dists = df["nearest_distance_km"].dropna().to_numpy(dtype=float)
    valid_dists = valid_dists[np.isfinite(valid_dists)]
    if valid_dists.size > 0:
        mean_d = round(float(np.mean(valid_dists)), 3)
        med_d = round(float(np.median(valid_dists)), 3)
        p90_d = round(float(np.percentile(valid_dists, 90)), 3)
        max_d = round(float(np.max(valid_dists)), 3)
    else:
        mean_d = med_d = p90_d = max_d = None

    metadata = {
        "distance_method": evaluation.distance_method,
        "distance_method_label": evaluation.distance_method_label,
        "distance_unit": "km",
        "crs_used": evaluation.crs_used,
        "coverage_threshold_km": evaluation.threshold_km,
        "eligible_demand_cells": total_cells,
        "evaluated_cells": evaluated_cells,
        "unavailable_cells": unavailable_cells,
        "station_count": evaluation.station_count,
        "evaluated_pairs": evaluation.evaluated_pairs,
        "unavailable_pairs": evaluation.unavailable_pairs,
        "unreachable_pairs": evaluation.unreachable_pairs,
        "demand_weight_field": ws.weight_field or "Unavailable",
        "demand_weight_available": weighted_avail,
        "data_provenance": "REAL_GIS_BOUNDARY_GRID + SYNTHETIC_EV_STATIONS_AND_DEMAND",
        "calculation_timestamp_utc": evaluation.timestamp_utc,
    }

    return CoverageMetricsReport(
        total_cells=total_cells,
        evaluated_cells=evaluated_cells,
        covered_cells=covered_cells,
        uncovered_cells=not_covered_evaluated,
        unreachable_cells=unreachable_cells,
        unavailable_cells=unavailable_cells,
        count_coverage_pct=count_cov_pct,
        weighted_coverage_available=weighted_avail,
        demand_weighted_coverage_pct=w_cov_pct,
        total_demand_weight=total_w_out,
        covered_demand_weight=cov_w_out,
        uncovered_demand_weight=uncov_w_out,
        uncovered_demand_pct=w_uncov_pct,
        mean_nearest_km=mean_d,
        median_nearest_km=med_d,
        p90_nearest_km=p90_d,
        max_nearest_km=max_d,
        is_partial_result=is_partial,
        metadata=metadata,
    )


def validate_band_cutoffs(cutoffs_km: Sequence[float]) -> list[float]:
    """Validate strictly increasing positive distance-band upper cutoffs in km."""
    if not cutoffs_km or len(cutoffs_km) == 0:
        raise AnalysisValidationError("Provide at least one positive distance-band cutoff (km).")
    cleaned = [float(v) for v in cutoffs_km]
    if any(not np.isfinite(v) or v <= 0.0 for v in cleaned):
        raise AnalysisValidationError("All distance-band cutoffs must be finite and > 0 km.")
    if any(b <= a for a, b in zip(cleaned[:-1], cleaned[1:])):
        raise AnalysisValidationError(
            f"Distance-band cutoffs must be strictly increasing without overlap, got {cleaned}."
        )
    return cleaned


def compute_distance_band_summary(
    evaluation: CoverageEvaluationResult,
    cutoffs_km: Sequence[float] = DEFAULT_DISTANCE_BAND_CUTOFFS_KM,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Partition every demand cell into non-overlapping accessibility distance bands.

    Returns (band_summary_df, cell_with_band_df).
    Bands are [0, c1], (c1, c2], ..., (cK, inf), plus explicit Unreachable/Unavailable rows
    only when present so every eligible cell belongs to exactly one bucket.
    """
    cuts = validate_band_cutoffs(cutoffs_km)
    df = evaluation.cell_results_df.copy()
    n_total = len(df)
    has_weights = evaluation.weight_status.available
    total_w = float(df["demand_weight"].sum()) if has_weights else None

    labels: list[str] = []
    for idx, c in enumerate(cuts):
        if idx == 0:
            labels.append(f"Within {c:g} km")
        else:
            labels.append(f"{cuts[idx - 1]:g}–{c:g} km")
    beyond_label = f"Beyond {cuts[-1]:g} km"
    labels.append(beyond_label)

    def _assign_band(row: pd.Series) -> str:
        st_val = str(row["coverage_status"])
        d = row["nearest_distance_km"]
        if st_val == STATUS_UNAVAILABLE:
            return "Routing Unavailable"
        if st_val == STATUS_UNREACHABLE or pd.isna(d):
            return "Unreachable / No Station"
        val = float(d)
        for idx, c in enumerate(cuts):
            if idx == 0:
                if val <= c:
                    return labels[0]
            else:
                if cuts[idx - 1] < val <= c:
                    return labels[idx]
        return beyond_label

    df["distance_band"] = df.apply(_assign_band, axis=1)

    ordered_buckets = list(labels)
    if (df["distance_band"] == "Unreachable / No Station").any():
        ordered_buckets.append("Unreachable / No Station")
    if (df["distance_band"] == "Routing Unavailable").any():
        ordered_buckets.append("Routing Unavailable")

    summary_rows: list[dict[str, Any]] = []
    for bucket in ordered_buckets:
        sub = df[df["distance_band"] == bucket]
        cnt = int(len(sub))
        pct_cells = round(100.0 * cnt / max(n_total, 1), 2)
        if has_weights and total_w and total_w > 0:
            w_sum = round(float(sub["demand_weight"].sum()), 2)
            pct_w = round(100.0 * w_sum / total_w, 2)
        else:
            w_sum = None
            pct_w = None
        summary_rows.append(
            {
                "distance_band": bucket,
                "cell_count": cnt,
                "pct_of_cells": pct_cells,
                "demand_weight_sum": w_sum,
                "pct_of_demand_weight": pct_w,
            }
        )

    return pd.DataFrame(summary_rows), df


def compute_station_assignment_summary(
    evaluation: CoverageEvaluationResult,
    stations_df: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """
    Summarize nearest-station spatial demand associations (NOT actual charger usage or capacity).
    """
    df = evaluation.cell_results_df
    assigned = df[df["nearest_station_id"].isin(evaluation.station_ids)].copy()

    stn_meta: dict[str, dict[str, Any]] = {}
    if stations_df is not None and len(stations_df) > 0 and "station_id" in stations_df.columns:
        for _, r in stations_df.iterrows():
            stn_meta[str(r["station_id"])] = r.to_dict()

    has_weights = evaluation.weight_status.available
    rows: list[dict[str, Any]] = []
    for sid in evaluation.station_ids:
        sub = assigned[assigned["nearest_station_id"] == sid]
        meta = stn_meta.get(sid, {})
        cnt = int(len(sub))
        cov_cnt = int((sub["coverage_status"] == STATUS_COVERED).sum()) if cnt > 0 else 0
        dists = sub["nearest_distance_km"].dropna().to_numpy(dtype=float)

        rows.append(
            {
                "station_id": sid,
                "station_name": str(meta.get("station_name", sid)),
                "charger_type": str(meta.get("charger_type", "N/A")),
                "data_origin": str(meta.get("data_origin", "SYNTHETIC")),
                "assigned_cells": cnt,
                "assigned_cells_within_threshold": cov_cnt,
                "assigned_demand_weight": round(float(sub["demand_weight"].sum()), 2) if (has_weights and cnt > 0) else (0.0 if has_weights else np.nan),
                "mean_assigned_distance_km": round(float(np.mean(dists)), 3) if dists.size > 0 else np.nan,
                "median_assigned_distance_km": round(float(np.median(dists)), 3) if dists.size > 0 else np.nan,
                "max_assigned_distance_km": round(float(np.max(dists)), 3) if dists.size > 0 else np.nan,
                "association_note": "Spatial nearest-station association (SYNTHETIC; not actual utilization or capacity)",
            }
        )

    out = pd.DataFrame(rows)
    if len(out) > 0:
        out = out.sort_values(
            by=["assigned_cells", "station_id"], ascending=[False, True]
        ).reset_index(drop=True)
    return out


def compute_cluster_coverage_summary(
    evaluation: CoverageEvaluationResult,
    cluster_info: dict[str, Any],
) -> pd.DataFrame | None:
    """
    Summarize coverage & demand-weighted coverage across valid Spatial Clustering labels.

    Returns None when no valid, synchronized clustering run is available.
    """
    if not cluster_info or not cluster_info.get("available"):
        return None
    labels_df = cluster_info.get("labels_df")
    if labels_df is None or len(labels_df) == 0:
        return None

    merged = evaluation.cell_results_df.merge(
        labels_df[["cell_id", "cluster_id", "cluster_label"]],
        on="cell_id",
        how="inner",
    )
    if len(merged) == 0:
        return None

    has_w = evaluation.weight_status.available
    rows: list[dict[str, Any]] = []
    for cid in sorted([int(c) for c in merged["cluster_id"].unique()]):
        sub = merged[merged["cluster_id"] == cid]
        lbl = str(sub["cluster_label"].iloc[0])
        eval_sub = sub[sub["coverage_status"] != STATUS_UNAVAILABLE]
        n_cells = int(len(sub))
        n_cov = int((sub["coverage_status"] == STATUS_COVERED).sum())
        n_uncov = int((sub["coverage_status"].isin([STATUS_UNCOVERED, STATUS_UNREACHABLE])).sum())
        cov_pct = round(100.0 * n_cov / len(eval_sub), 2) if len(eval_sub) > 0 else None

        if has_w and len(eval_sub) > 0:
            w_arr = pd.to_numeric(eval_sub["demand_weight"], errors="coerce").to_numpy(dtype=float)
            tot_w = float(np.sum(w_arr))
            cov_w = float(np.sum(w_arr[eval_sub["coverage_status"] == STATUS_COVERED]))
            uncov_w = float(tot_w - cov_w)
            w_cov_pct = round(100.0 * cov_w / tot_w, 2) if tot_w > 0 else None
        else:
            tot_w = cov_w = uncov_w = w_cov_pct = None

        dists = sub["nearest_distance_km"].dropna().to_numpy(dtype=float)
        rows.append(
            {
                "cluster_id": cid,
                "cluster_label": lbl,
                "cell_count": n_cells,
                "covered_cells": n_cov,
                "uncovered_cells": n_uncov,
                "count_coverage_pct": cov_pct,
                "weighted_coverage_pct": w_cov_pct,
                "uncovered_demand_weight": round(uncov_w, 2) if uncov_w is not None else None,
                "mean_nearest_distance_km": round(float(np.mean(dists)), 3) if dists.size > 0 else None,
                "clustering_run_id": cluster_info.get("run_id", "UNKNOWN"),
                "clustering_mode": cluster_info.get("clustering_mode", "unknown"),
            }
        )

    return pd.DataFrame(rows)
