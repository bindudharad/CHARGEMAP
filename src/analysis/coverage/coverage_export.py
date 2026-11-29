"""CSV and EPSG:4326 GeoJSON export builders with full provenance and metadata."""

from __future__ import annotations

from typing import Any

import pandas as pd

from src.analysis.coverage.candidate_impact_analysis import CandidateImpactResult
from src.analysis.coverage.coverage_engine import CoverageEvaluationResult
from src.analysis.coverage.coverage_gap_analysis import GapAnalysisResult
from src.analysis.coverage.coverage_metrics import CoverageMetricsReport
from src.analysis.coverage.scenario_comparison import (
    ScenarioComparisonResult,
    SensitivityCurveResult,
)
from src.geospatial.spatial_helpers import ensure_crs
from src.utils.constants import CRS_GEOGRAPHIC


def export_coverage_cells_csv_bytes(evaluation: CoverageEvaluationResult) -> bytes:
    """Export per-cell coverage classification, nearest station, and provenance as UTF-8 CSV."""
    df = evaluation.cell_results_df.copy()
    df["crs_used"] = evaluation.crs_used
    df["calculation_timestamp_utc"] = evaluation.timestamp_utc
    return df.to_csv(index=False).encode("utf-8")


def export_coverage_geojson_bytes(evaluation: CoverageEvaluationResult) -> bytes:
    """Export per-cell coverage polygons and metrics in EPSG:4326 GeoJSON."""
    gdf_wgs = ensure_crs(evaluation.cell_results_gdf.copy(), CRS_GEOGRAPHIC)
    gdf_wgs["crs_used"] = evaluation.crs_used
    gdf_wgs["calculation_timestamp_utc"] = evaluation.timestamp_utc
    return gdf_wgs.to_json().encode("utf-8")


def export_coverage_summary_csv_bytes(metrics: CoverageMetricsReport) -> bytes:
    """Export coverage KPI summary and full method metadata as UTF-8 CSV."""
    rows: list[dict[str, Any]] = [
        {"metric": "total_eligible_cells", "value": metrics.total_cells},
        {"metric": "evaluated_cells", "value": metrics.evaluated_cells},
        {"metric": "covered_cells", "value": metrics.covered_cells},
        {"metric": "uncovered_cells", "value": metrics.uncovered_cells},
        {"metric": "unreachable_cells", "value": metrics.unreachable_cells},
        {"metric": "unavailable_cells", "value": metrics.unavailable_cells},
        {"metric": "count_coverage_pct", "value": metrics.count_coverage_pct if metrics.count_coverage_pct is not None else "UNAVAILABLE"},
        {"metric": "demand_weighted_coverage_pct", "value": metrics.demand_weighted_coverage_pct if metrics.demand_weighted_coverage_pct is not None else "UNAVAILABLE"},
        {"metric": "total_demand_weight", "value": metrics.total_demand_weight if metrics.total_demand_weight is not None else "UNAVAILABLE"},
        {"metric": "covered_demand_weight", "value": metrics.covered_demand_weight if metrics.covered_demand_weight is not None else "UNAVAILABLE"},
        {"metric": "uncovered_demand_weight", "value": metrics.uncovered_demand_weight if metrics.uncovered_demand_weight is not None else "UNAVAILABLE"},
        {"metric": "uncovered_demand_pct", "value": metrics.uncovered_demand_pct if metrics.uncovered_demand_pct is not None else "UNAVAILABLE"},
        {"metric": "mean_nearest_km", "value": metrics.mean_nearest_km if metrics.mean_nearest_km is not None else "UNAVAILABLE"},
        {"metric": "median_nearest_km", "value": metrics.median_nearest_km if metrics.median_nearest_km is not None else "UNAVAILABLE"},
        {"metric": "p90_nearest_km", "value": metrics.p90_nearest_km if metrics.p90_nearest_km is not None else "UNAVAILABLE"},
        {"metric": "max_nearest_km", "value": metrics.max_nearest_km if metrics.max_nearest_km is not None else "UNAVAILABLE"},
    ]
    for k, v in metrics.metadata.items():
        rows.append({"metric": f"meta_{k}", "value": v})
    return pd.DataFrame(rows).to_csv(index=False).encode("utf-8")


def export_underserved_cells_csv_bytes(gap_result: GapAnalysisResult) -> bytes:
    """Export ranked underserved demand cells with gap classifications and provenance."""
    df = gap_result.uncovered_df.copy()
    df["ranking_basis"] = gap_result.ranking_basis
    df["long_distance_cutoff_km"] = gap_result.long_distance_cutoff_km
    return df.to_csv(index=False).encode("utf-8")


def export_station_assignments_csv_bytes(station_summary_df: pd.DataFrame) -> bytes:
    """Export nearest-station spatial demand association table as UTF-8 CSV."""
    return station_summary_df.to_csv(index=False).encode("utf-8")


def export_scenario_comparison_csv_bytes(comparison: ScenarioComparisonResult) -> bytes:
    """Export Existing vs Proposed scenario metric comparison table as UTF-8 CSV."""
    df = comparison.comparison_table_df.copy()
    df["selected_candidates"] = "|".join(comparison.selected_candidate_ids) if comparison.selected_candidate_ids else "NONE"
    df["threshold_km"] = comparison.existing_eval.threshold_km
    df["distance_method"] = comparison.existing_eval.distance_method
    df["data_provenance"] = "REAL_GIS + SYNTHETIC_PROTOTYPE_SCENARIO"
    return df.to_csv(index=False).encode("utf-8")


def export_candidate_impact_csv_bytes(impact: CandidateImpactResult) -> bytes:
    """Export single-candidate marginal impact ranking as UTF-8 CSV."""
    df = impact.impact_df.copy()
    df["threshold_km"] = impact.threshold_km
    df["distance_method"] = impact.distance_method
    df["limitation_note"] = impact.limitation_note
    return df.to_csv(index=False).encode("utf-8")


def export_sensitivity_csv_bytes(sensitivity: SensitivityCurveResult) -> bytes:
    """Export threshold sensitivity curve table as UTF-8 CSV."""
    df = sensitivity.curve_df.copy()
    df["distance_method"] = sensitivity.distance_method
    df["weight_field"] = sensitivity.weight_field or "NONE"
    return df.to_csv(index=False).encode("utf-8")
