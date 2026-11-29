"""Tests for Cross-Stage Consistency Validation Checks 1-9."""

from __future__ import annotations

from dataclasses import replace

from src.workflow import (
    STATUS_STALE,
    IntegratedWorkflowConfig,
    run_integrated_workflow,
    validate_cross_stage_consistency,
)


def test_all_nine_checks_pass_on_consistent_run() -> None:
    run = run_integrated_workflow(IntegratedWorkflowConfig(station_budget_p=4))
    cv = validate_cross_stage_consistency(run)
    assert cv.passed is True
    assert len(cv.checks) == 9
    assert all(c["passed"] for c in cv.checks)
    assert cv.blocking_failures == []


def test_cross_stage_checks_detect_deliberate_mismatches() -> None:
    run = run_integrated_workflow(IntegratedWorkflowConfig(station_budget_p=3))

    # Break Check 1 (master fingerprint)
    run.coverage_result.master_fingerprint = "BAD_FP_0000"
    cv1 = validate_cross_stage_consistency(run)
    assert cv1.passed is False
    assert any("Check 1" in f for f in cv1.blocking_failures)
    run.coverage_result.master_fingerprint = run.master_data.dataset_fingerprint

    # Break Check 3 (distance threshold mismatch between Coverage & Optimization)
    run.optimization_result.threshold_km = 9.99
    cv3 = validate_cross_stage_consistency(run)
    assert cv3.passed is False
    assert any("Check 3" in f for f in cv3.blocking_failures)
    run.optimization_result.threshold_km = run.coverage_result.threshold_km

    # Break Check 5 (weight mismatch)
    orig_w = run.optimization_result.weight_field
    run.optimization_result.weight_field = "mismatched_weight"
    cv5 = validate_cross_stage_consistency(run)
    assert cv5.passed is False
    assert any("Check 5" in f for f in cv5.blocking_failures)
    run.optimization_result.weight_field = orig_w

    # Break Check 6 (unknown candidate ID)
    orig_cands = list(run.optimization_result.selected_candidate_ids)
    run.optimization_result.selected_candidate_ids = ["FAKE_SITE_999"]
    cv6 = validate_cross_stage_consistency(run)
    assert cv6.passed is False
    assert any("Check 6" in f for f in cv6.blocking_failures)
    run.optimization_result.selected_candidate_ids = orig_cands

    # Break Check 9 (stale stage)
    run.stage_meta["reporting"].status = STATUS_STALE
    cv9 = validate_cross_stage_consistency(run)
    assert cv9.passed is False
    assert any("Check 9" in f for f in cv9.blocking_failures)
