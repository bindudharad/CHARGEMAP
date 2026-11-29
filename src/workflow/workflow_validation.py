"""Cross-stage consistency checks (Checks 1-9) and lineage validation for ChargeMap."""

from __future__ import annotations

from typing import Any

import numpy as np

from src.utils.constants import CRS_GEOGRAPHIC
from src.workflow.workflow_models import (
    STATUS_COMPLETED,
    STATUS_COMPLETED_WITH_WARNINGS,
    STATUS_STALE,
    CrossStageValidationReport,
    IntegratedWorkflowRun,
)


def validate_cross_stage_consistency(run: IntegratedWorkflowRun) -> CrossStageValidationReport:
    """
    Execute automatic cross-stage consistency Checks 1-9 across a workflow run.

    Blocks final report validity whenever master fingerprints, demand cell IDs,
    distance/threshold assumptions, demand weights, candidate IDs, geometries,
    or independent optimization verification disagree or are stale.
    """
    checks: list[dict[str, Any]] = []
    blocking_failures: list[str] = []
    warnings: list[str] = []

    master = run.master_data
    if master is None:
        msg = "Master dataset is missing; cannot validate workflow consistency."
        checks.append({"check_id": "Check 1", "name": "Master dataset identity", "passed": False, "detail": msg})
        return CrossStageValidationReport(passed=False, checks=checks, blocking_failures=[msg])

    master_fp = master.dataset_fingerprint
    master_ids = set(master.grid_demand_gdf["cell_id"].astype(str).tolist())

    # Check 1: Master dataset fingerprint consistency
    fp_mismatches: list[str] = []
    for stage_label, obj in (
        ("Distance", run.distance_result),
        ("Similarity", run.similarity_result),
        ("Clustering", run.clustering_result),
        ("Coverage", run.coverage_result),
        ("Optimization", run.optimization_result),
    ):
        if obj is not None and obj.master_fingerprint != master_fp:
            fp_mismatches.append(f"{stage_label} ({obj.master_fingerprint} != {master_fp})")

    c1_ok = len(fp_mismatches) == 0
    checks.append(
        {
            "check_id": "Check 1",
            "name": "Master dataset identity",
            "passed": c1_ok,
            "detail": (
                f"All completed stages share fingerprint {master_fp}."
                if c1_ok
                else f"Fingerprint mismatch: {', '.join(fp_mismatches)}."
            ),
        }
    )
    if not c1_ok:
        blocking_failures.append(f"Check 1 failed: {', '.join(fp_mismatches)}.")

    # Check 2: Demand cell ID consistency
    id_mismatches: list[str] = []
    if run.distance_result is not None and set(run.distance_result.origin_ids) != master_ids:
        id_mismatches.append("Distance origins")
    if run.clustering_result is not None and set(run.clustering_result.cell_ids) != master_ids:
        id_mismatches.append("Clustering cell_ids")
    if run.coverage_result is not None:
        cov_ids = set(run.coverage_result.evaluation.cell_results_df["cell_id"].astype(str).tolist())
        if cov_ids != master_ids:
            id_mismatches.append("Coverage cell_ids")
    if run.optimization_result is not None:
        opt_ids = set(run.optimization_result.run_bundle.demand_assignments_df["cell_id"].astype(str).tolist())
        if not opt_ids.issubset(master_ids):
            id_mismatches.append("Optimization cell_ids")
        elif opt_ids != master_ids and not run.config.allow_evaluated_subset:
            id_mismatches.append("Optimization evaluated subset != master cells")

    c2_ok = len(id_mismatches) == 0
    checks.append(
        {
            "check_id": "Check 2",
            "name": "Demand ID consistency",
            "passed": c2_ok,
            "detail": (
                f"Exact {len(master_ids)} grid cell_ids preserved across all stages."
                if c2_ok
                else f"Cell ID mismatch in: {', '.join(id_mismatches)}."
            ),
        }
    )
    if not c2_ok:
        blocking_failures.append(f"Check 2 failed: {', '.join(id_mismatches)}.")

    # Check 3: Distance method & threshold consistency between Coverage and Optimization
    if run.coverage_result is not None and run.optimization_result is not None:
        cov_r = run.coverage_result
        opt_r = run.optimization_result
        c3_ok = (
            cov_r.distance_method == opt_r.distance_method
            and abs(float(cov_r.threshold_km) - float(opt_r.threshold_km)) <= 1e-6
        )
        detail = (
            f"Shared method='{cov_r.distance_method}', R={cov_r.threshold_km} km."
            if c3_ok
            else (
                f"Coverage ({cov_r.distance_method} @ {cov_r.threshold_km} km) != "
                f"Optimization ({opt_r.distance_method} @ {opt_r.threshold_km} km)."
            )
        )
    else:
        c3_ok = True
        detail = "Pending Coverage/Optimization completion."
    checks.append({"check_id": "Check 3", "name": "Distance & threshold consistency", "passed": c3_ok, "detail": detail})
    if not c3_ok:
        blocking_failures.append(f"Check 3 failed: {detail}")

    # Check 4: Baseline coverage consistency between Coverage and Optimization
    if run.coverage_result is not None and run.optimization_result is not None:
        cov_covered = int(run.coverage_result.metrics.covered_cells)
        opt_base = int(run.optimization_result.run_bundle.demand_assignments_df["baseline_covered"].sum())
        c4_ok = cov_covered == opt_base
        detail = (
            f"Baseline covered cells match exactly ({cov_covered})."
            if c4_ok
            else f"Baseline mismatch: Coverage={cov_covered} vs Optimization={opt_base}."
        )
    else:
        c4_ok = True
        detail = "Pending Coverage/Optimization completion."
    checks.append({"check_id": "Check 4", "name": "Baseline coverage consistency", "passed": c4_ok, "detail": detail})
    if not c4_ok:
        blocking_failures.append(f"Check 4 failed: {detail}")

    # Check 5: Demand-weight consistency
    master_w_label = "equal_weights" if master.equal_weights else (master.weight_field or "Unavailable")
    if run.coverage_result is not None and run.optimization_result is not None:
        cov_w_label = "equal_weights" if master.equal_weights else (run.coverage_result.weight_field or "Unavailable")
        opt_w_label = run.optimization_result.weight_field
        c5_ok = (cov_w_label == master_w_label) and (opt_w_label == master_w_label)
        detail = (
            f"Unified demand weight '{master_w_label}' used across Master, Coverage, and MCLP."
            if c5_ok
            else f"Weight mismatch: Master={master_w_label}, Coverage={cov_w_label}, Opt={opt_w_label}."
        )
    else:
        c5_ok = True
        detail = f"Master weight configured as '{master_w_label}'."
    checks.append({"check_id": "Check 5", "name": "Demand-weight consistency", "passed": c5_ok, "detail": detail})
    if not c5_ok:
        blocking_failures.append(f"Check 5 failed: {detail}")

    # Check 6: Candidate ID consistency
    valid_cand_ids = set(master.candidates_gdf["candidate_id"].astype(str).tolist())
    if run.optimization_result is not None:
        sel = list(run.optimization_result.selected_candidate_ids)
        bad_cands = [c for c in sel if c not in valid_cand_ids]
        c6_ok = len(bad_cands) == 0 and len(sel) == len(set(sel))
        detail = (
            f"All {len(sel)} selected candidate ID(s) exist in master dataset ({len(valid_cand_ids)} sites)."
            if c6_ok
            else f"Invalid or duplicate selected candidates: {bad_cands}."
        )
    else:
        c6_ok = True
        detail = f"{len(valid_cand_ids)} valid candidate IDs verified in master dataset."
    checks.append({"check_id": "Check 6", "name": "Candidate ID consistency", "passed": c6_ok, "detail": detail})
    if not c6_ok:
        blocking_failures.append(f"Check 6 failed: {detail}")

    # Check 7: Geometry & CRS consistency
    geom_ok = (
        str(master.grid_demand_gdf.crs) == CRS_GEOGRAPHIC
        and bool(master.grid_demand_gdf.geometry.is_valid.all())
        and "proj_x_m" in master.grid_demand_gdf.columns
        and "proj_y_m" in master.grid_demand_gdf.columns
        and bool(np.all(np.isfinite(master.grid_demand_gdf["proj_x_m"].to_numpy(dtype=float))))
    )
    checks.append(
        {
            "check_id": "Check 7",
            "name": "Geometry & CRS consistency",
            "passed": geom_ok,
            "detail": (
                f"Valid polygons in {CRS_GEOGRAPHIC} with finite projected coords in {master.projected_crs}."
                if geom_ok
                else "Invalid geometry or missing projected coordinates."
            ),
        }
    )
    if not geom_ok:
        blocking_failures.append("Check 7 failed: Invalid geometry or CRS mismatch.")

    # Check 8: Independent optimization validation
    if run.optimization_result is not None:
        opt_val = run.optimization_result.validation_report
        c8_ok = bool(opt_val.passed)
        detail = (
            f"Independent objective & constraint verification passed (diff={opt_val.objective_diff})."
            if c8_ok
            else f"Verification failed: {'; '.join(opt_val.failure_reasons)}"
        )
    else:
        c8_ok = True
        detail = "Optimization not executed yet."
    checks.append({"check_id": "Check 8", "name": "Independent optimization validation", "passed": c8_ok, "detail": detail})
    if not c8_ok:
        blocking_failures.append(f"Check 8 failed: {detail}")

    # Check 9: Stale output detection
    stale_stages = [
        name
        for name, meta in run.stage_meta.items()
        if meta.status == STATUS_STALE
    ]
    c9_ok = len(stale_stages) == 0
    checks.append(
        {
            "check_id": "Check 9",
            "name": "Stale output detection",
            "passed": c9_ok,
            "detail": (
                "No stale stage outputs detected."
                if c9_ok
                else f"Stale downstream stage(s) detected: {', '.join(stale_stages)}."
            ),
        }
    )
    if not c9_ok:
        blocking_failures.append(f"Check 9 failed: Stale stage(s): {', '.join(stale_stages)}.")

    # Advisory warning if any stage completed with warnings (e.g. non-optimal feasible or partial road)
    for name, meta in run.stage_meta.items():
        if meta.status == STATUS_COMPLETED_WITH_WARNINGS and meta.warnings:
            warnings.extend(f"[{name}] {w}" for w in meta.warnings)

    return CrossStageValidationReport(
        passed=(len(blocking_failures) == 0),
        checks=checks,
        blocking_failures=blocking_failures,
        warnings=warnings,
    )
