"""Side-by-side comparison of two IntegratedWorkflowRun scenarios."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from src.workflow.workflow_models import IntegratedWorkflowRun


@dataclass
class WorkflowRunComparison:
    """Structured comparison between Scenario A and Scenario B workflow runs."""

    run_a_id: str
    run_b_id: str
    methodology_compatible: bool
    compatibility_warnings: list[str]
    comparison_df: pd.DataFrame


def _safe_diff(val_b: float | int | None, val_a: float | int | None, decimals: int = 2) -> float | str:
    if val_a is None or val_b is None:
        return "Unavailable"
    try:
        return round(float(val_b) - float(val_a), decimals)
    except (TypeError, ValueError):
        return "Unavailable"


def compare_workflow_runs(
    run_a: IntegratedWorkflowRun,
    run_b: IntegratedWorkflowRun,
) -> WorkflowRunComparison:
    """
    Compare two IntegratedWorkflowRun instances, checking methodology compatibility
    (distance method, threshold R, demand weight) and highlighting differences prominently.
    """
    compat_warnings: list[str] = []
    if run_a.config.distance_method != run_b.config.distance_method:
        compat_warnings.append(
            f"Distance method differs: Scenario A uses '{run_a.config.distance_method}' vs "
            f"Scenario B '{run_b.config.distance_method}'."
        )
    if abs(run_a.config.coverage_threshold_km - run_b.config.coverage_threshold_km) > 1e-6:
        compat_warnings.append(
            f"Coverage threshold differs: Scenario A R={run_a.config.coverage_threshold_km} km vs "
            f"Scenario B R={run_b.config.coverage_threshold_km} km."
        )
    if (run_a.config.weight_field, run_a.config.equal_weights) != (
        run_b.config.weight_field,
        run_b.config.equal_weights,
    ):
        compat_warnings.append("Demand-weight definitions differ between Scenario A and Scenario B.")

    def _extract_metrics(run: IntegratedWorkflowRun) -> dict[str, Any]:
        n_cells = len(run.master_data.grid_demand_gdf) if run.master_data else None
        n_clusters = run.clustering_result.n_clusters if run.clustering_result else None
        ex_cov = run.coverage_result.metrics.demand_weighted_coverage_pct if run.coverage_result else None
        if ex_cov is None and run.coverage_result:
            ex_cov = run.coverage_result.metrics.count_coverage_pct

        opt_res = run.optimization_result
        opt_cov = opt_res.recomputed_weighted_coverage_pct if opt_res else None
        if opt_cov is None and opt_res:
            opt_cov = opt_res.recomputed_count_coverage_pct
        budget = opt_res.station_budget_p if opt_res else run.config.station_budget_p
        newly_c = opt_res.newly_covered_cells if opt_res else None

        w_imp = (
            round(float(opt_cov) - float(ex_cov), 2)
            if opt_cov is not None and ex_cov is not None
            else None
        )

        rem_uncov_w = None
        if opt_res and opt_res.run_bundle.scenario_comparison is not None:
            rem_uncov_w = opt_res.run_bundle.scenario_comparison.proposed_metrics.uncovered_demand_weight
        elif run.coverage_result:
            rem_uncov_w = run.coverage_result.metrics.uncovered_demand_weight

        return {
            "demand_cells": n_cells,
            "clusters": n_clusters,
            "existing_coverage_pct": ex_cov,
            "optimized_coverage_pct": opt_cov,
            "station_budget_p": budget,
            "newly_covered_cells": newly_c,
            "weighted_improvement_pp": w_imp,
            "remaining_uncovered_weight": rem_uncov_w,
        }

    ma = _extract_metrics(run_a)
    mb = _extract_metrics(run_b)

    specs = [
        ("Demand Cells", "demand_cells", 0),
        ("Clusters Identified", "clusters", 0),
        ("Existing Coverage (%)", "existing_coverage_pct", 2),
        ("Optimized Coverage (%)", "optimized_coverage_pct", 2),
        ("Additional Station Budget (P)", "station_budget_p", 0),
        ("Newly Covered Cells", "newly_covered_cells", 0),
        ("Coverage Improvement (pp)", "weighted_improvement_pp", 2),
        ("Remaining Uncovered Weight", "remaining_uncovered_weight", 2),
    ]

    rows: list[dict[str, Any]] = []
    for label, key, dec in specs:
        va = ma[key]
        vb = mb[key]
        rows.append(
            {
                "metric": label,
                "scenario_a": va if va is not None else "Unavailable",
                "scenario_b": vb if vb is not None else "Unavailable",
                "difference_b_minus_a": _safe_diff(vb, va, decimals=dec),
                "methodology_compatible": len(compat_warnings) == 0,
            }
        )

    return WorkflowRunComparison(
        run_a_id=run_a.workflow_run_id,
        run_b_id=run_b.workflow_run_id,
        methodology_compatible=(len(compat_warnings) == 0),
        compatibility_warnings=compat_warnings,
        comparison_df=pd.DataFrame(rows),
    )
