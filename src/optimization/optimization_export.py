"""CSV, JSON, and EPSG:4326 GeoJSON exporters for Optimal Charging Location Studio."""

from __future__ import annotations

import json
from typing import Any

import geopandas as gpd
import pandas as pd

from src.analysis.analysis_validation import AnalysisValidationError
from src.geospatial.spatial_helpers import ensure_crs
from src.optimization.coverage_matrix import OptimizationCoverageInputs
from src.optimization.optimization_data import OptimizationWorkspace
from src.optimization.sensitivity_service import BudgetSensitivityResult, ThresholdSensitivityResult
from src.optimization.solution_validator import OptimizationRunBundle
from src.utils.constants import CRS_GEOGRAPHIC


def _stamp_df(df: pd.DataFrame, meta: dict[str, Any], extra_cols: dict[str, Any] | None = None) -> pd.DataFrame:
    out = df.copy()
    out["run_id"] = meta["run_id"]
    out["solver_name"] = meta["solver_name"]
    out["solver_status"] = meta["solver_status"]
    out["objective_value"] = meta["objective_value"]
    out["station_budget_p"] = meta["station_budget_p"]
    out["threshold_km"] = meta["threshold_km"]
    out["distance_method"] = meta["distance_method"]
    out["weight_field"] = meta["weight_field"]
    out["distance_unit"] = "km"
    out["timestamp_utc"] = meta["timestamp_utc"]
    out["data_provenance"] = meta["data_provenance"]
    if extra_cols:
        for k, v in extra_cols.items():
            out[k] = v
    return out


def export_candidate_assessment_csv_bytes(bundle: OptimizationRunBundle) -> bytes:
    """1. Eligible candidate assessment CSV."""
    df = _stamp_df(bundle.candidate_assessment_df, bundle.metadata)
    return df.to_csv(index=False).encode("utf-8")


def export_candidate_distance_matrix_csv_bytes(
    cov_inputs: OptimizationCoverageInputs,
    bundle: OptimizationRunBundle,
) -> bytes:
    """2. Candidate-demand distance matrix CSV (km) with run provenance header."""
    df = cov_inputs.candidate_distance_matrix.matrix_km.copy()
    df.insert(0, "cell_id", df.index.astype(str))
    df = _stamp_df(df.reset_index(drop=True), bundle.metadata)
    return df.to_csv(index=False).encode("utf-8")


def export_candidate_coverage_matrix_csv_bytes(
    cov_inputs: OptimizationCoverageInputs,
    bundle: OptimizationRunBundle,
) -> bytes:
    """3. Binary candidate coverage eligibility matrix CSV (a_{ij} in {0, 1})."""
    df = cov_inputs.a_matrix_df.copy()
    df.insert(0, "cell_id", df.index.astype(str))
    df = _stamp_df(df.reset_index(drop=True), bundle.metadata)
    return df.to_csv(index=False).encode("utf-8")


def export_selected_locations_csv_bytes(bundle: OptimizationRunBundle) -> bytes:
    """4. Selected candidate locations and explainability CSV."""
    if bundle.selected_candidates_df is None or len(bundle.selected_candidates_df) == 0:
        empty_df = _stamp_df(pd.DataFrame(columns=["candidate_id", "explanation"]), bundle.metadata)
        return empty_df.to_csv(index=False).encode("utf-8")
    df = _stamp_df(bundle.selected_candidates_df, bundle.metadata)
    return df.to_csv(index=False).encode("utf-8")


def export_demand_assignments_csv_bytes(bundle: OptimizationRunBundle) -> bytes:
    """5. Demand-cell optimization assignments CSV."""
    df = _stamp_df(bundle.demand_assignments_df, bundle.metadata)
    return df.to_csv(index=False).encode("utf-8")


def export_baseline_vs_optimized_csv_bytes(bundle: OptimizationRunBundle) -> bytes:
    """6. Baseline vs optimized comparison CSV."""
    if bundle.scenario_comparison is None:
        empty_df = _stamp_df(pd.DataFrame(columns=["Metric", "Existing", "Proposed Union", "Delta / Change"]), bundle.metadata)
        return empty_df.to_csv(index=False).encode("utf-8")
    comp = bundle.scenario_comparison.comparison_table_df.rename(
        columns={"Proposed Union": "Optimized Scenario"}
    )
    df = _stamp_df(comp, bundle.metadata)
    return df.to_csv(index=False).encode("utf-8")


def export_budget_sensitivity_csv_bytes(
    budget_res: BudgetSensitivityResult,
    bundle: OptimizationRunBundle,
) -> bytes:
    """7. Station-budget sensitivity CSV."""
    df = _stamp_df(
        budget_res.curve_df,
        bundle.metadata,
        extra_cols={"scenario_type": "budget_sensitivity"},
    )
    return df.to_csv(index=False).encode("utf-8")


def export_threshold_sensitivity_csv_bytes(
    thresh_res: ThresholdSensitivityResult,
    bundle: OptimizationRunBundle,
) -> bytes:
    """8. Coverage-threshold sensitivity CSV."""
    df = _stamp_df(
        thresh_res.curve_df,
        bundle.metadata,
        extra_cols={"scenario_type": "threshold_sensitivity"},
    )
    return df.to_csv(index=False).encode("utf-8")


def export_optimization_metadata_json_bytes(bundle: OptimizationRunBundle) -> bytes:
    """9. Full optimization run metadata & validation report JSON."""
    payload = {
        **bundle.metadata,
        "validation_report": {
            "passed": bundle.validation_report.passed,
            "recomputed_newly_covered_cells": bundle.validation_report.recomputed_newly_covered_cells,
            "recomputed_newly_covered_weight": bundle.validation_report.recomputed_newly_covered_weight,
            "objective_diff": bundle.validation_report.objective_diff,
            "checks": bundle.validation_report.checks,
            "failure_reasons": bundle.validation_report.failure_reasons,
        },
        "greedy_comparison": (
            {
                "selected_candidate_ids": bundle.greedy_comparison.selected_candidate_ids,
                "objective_newly_covered_weight": bundle.greedy_comparison.objective_newly_covered_weight,
                "newly_covered_cells_count": bundle.greedy_comparison.newly_covered_cells_count,
                "note": bundle.greedy_comparison.heuristic_note,
            }
            if bundle.greedy_comparison is not None
            else None
        ),
    }
    return json.dumps(payload, indent=2, default=str).encode("utf-8")


def export_optimized_coverage_geojson_bytes(
    opt_ws: OptimizationWorkspace,
    bundle: OptimizationRunBundle,
) -> bytes:
    """10. Optimized demand-cell coverage polygons exported strictly in EPSG:4326 GeoJSON."""
    if opt_ws.demand_gdf is None or len(opt_ws.demand_gdf) == 0:
        raise AnalysisValidationError("Cannot export GeoJSON from an empty demand GeoDataFrame.")

    gdf = ensure_crs(opt_ws.demand_gdf[["cell_id", "zone_type", "demand_category", "geometry"]].copy(), CRS_GEOGRAPHIC)
    assign = bundle.demand_assignments_df[
        [
            "cell_id",
            "demand_weight_used",
            "baseline_covered",
            "optimized_covered",
            "newly_covered",
            "coverage_transition",
            "covering_selected_candidates",
        ]
    ].copy()
    merged = gdf.merge(assign, on="cell_id", how="inner")
    merged["run_id"] = bundle.run_id
    merged["solver_name"] = bundle.model_result.solver_name
    merged["solver_status"] = bundle.model_result.solver_status
    merged["threshold_km"] = bundle.metadata["threshold_km"]
    merged["distance_method"] = bundle.metadata["distance_method"]
    merged["data_provenance"] = bundle.metadata["data_provenance"]

    geo = gpd.GeoDataFrame(merged, geometry="geometry", crs=CRS_GEOGRAPHIC)
    return geo.to_json().encode("utf-8")
