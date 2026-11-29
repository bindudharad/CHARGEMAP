"""Tests for workflow orchestration, stale dependency tracking, failure blocking, and artifact persistence."""

from __future__ import annotations

import json
import threading
import time

import pytest

from src.analysis.analysis_validation import AnalysisValidationError
from src.workflow import (
    STATUS_BLOCKED,
    STATUS_COMPLETED,
    STATUS_COMPLETED_WITH_WARNINGS,
    STATUS_FAILED,
    STATUS_STALE,
    IntegratedWorkflowConfig,
    detect_and_mark_stale_stages,
    list_saved_workflow_runs,
    load_workflow_manifest,
    mark_downstream_stale,
    run_integrated_workflow,
    run_selected_stage,
    save_workflow_run_artifacts,
)
from src.workflow.workflow_orchestrator import _ACTIVE_RUN_LOCK


def test_stale_detection_and_selective_stage_rerun() -> None:
    cfg = IntegratedWorkflowConfig(station_budget_p=3, coverage_threshold_km=2.0, clustering_k=4)
    run = run_integrated_workflow(cfg)
    assert run.cross_validation is not None and run.cross_validation.passed

    # Changing optimization budget P only invalidates optimization + reporting
    cfg_p5 = IntegratedWorkflowConfig(station_budget_p=5, coverage_threshold_km=2.0, clustering_k=4)
    stale = detect_and_mark_stale_stages(run, cfg_p5)
    assert stale == ["optimization", "reporting"]
    assert run.stage_meta["distance_similarity"].status in (STATUS_COMPLETED, STATUS_COMPLETED_WITH_WARNINGS)
    assert run.stage_meta["coverage"].status in (STATUS_COMPLETED, STATUS_COMPLETED_WITH_WARNINGS)
    assert run.stage_meta["optimization"].status == STATUS_STALE
    assert run.stage_meta["reporting"].status == STATUS_STALE
    assert run.cross_validation is not None and run.cross_validation.passed is False

    # Re-run optimization + reporting downstream without recomputing distance/clustering/coverage
    prev_cov_id = run.coverage_result.run_id
    run = run_selected_stage(run, "optimization", config=cfg_p5, rerun_downstream=True)
    assert run.coverage_result.run_id == prev_cov_id
    assert run.optimization_result.station_budget_p == 5
    assert run.stage_meta["reporting"].status in (STATUS_COMPLETED, STATUS_COMPLETED_WITH_WARNINGS)
    assert run.cross_validation is not None and run.cross_validation.passed is True

    # Manual downstream stale propagation from coverage
    marked = mark_downstream_stale(run, "coverage")
    assert marked == ["optimization", "reporting"]


def test_failure_propagation_marks_failed_and_blocked_and_allows_recovery() -> None:
    bad_cfg = IntegratedWorkflowConfig(
        station_budget_p=3,
        required_candidate_ids=("NON_EXISTENT_CANDIDATE",),
    )
    run = run_integrated_workflow(bad_cfg)
    assert run.overall_status == STATUS_FAILED
    assert run.stage_meta["optimization"].status == STATUS_FAILED
    assert run.stage_meta["reporting"].status == STATUS_BLOCKED
    assert run.stage_meta["coverage"].status in (STATUS_COMPLETED, STATUS_COMPLETED_WITH_WARNINGS)

    # Recover by repairing config and rerunning optimization + downstream reporting
    fixed_cfg = IntegratedWorkflowConfig(station_budget_p=3)
    run = run_selected_stage(run, "optimization", config=fixed_cfg, rerun_downstream=True)
    assert run.stage_meta["optimization"].status in (STATUS_COMPLETED, STATUS_COMPLETED_WITH_WARNINGS)
    assert run.stage_meta["reporting"].status in (STATUS_COMPLETED, STATUS_COMPLETED_WITH_WARNINGS)
    assert run.cross_validation is not None and run.cross_validation.passed is True


def test_duplicate_run_lock_prevents_concurrent_execution() -> None:
    assert _ACTIVE_RUN_LOCK.acquire(blocking=False)
    try:
        with pytest.raises(AnalysisValidationError, match="already in progress"):
            run_integrated_workflow(IntegratedWorkflowConfig(station_budget_p=2))
    finally:
        _ACTIVE_RUN_LOCK.release()


def test_atomic_artifact_persistence_and_history_listing(tmp_path) -> None:
    run = run_integrated_workflow(IntegratedWorkflowConfig(station_budget_p=3))
    run_dir = save_workflow_run_artifacts(run, runs_root=tmp_path)

    assert run_dir.exists()
    assert (run_dir / "inputs" / "01_master_analytical_dataset.csv").exists()
    assert (run_dir / "inputs" / "12_workflow_configuration.json").exists()
    assert (run_dir / "reports" / "14_final_analytical_report.pdf").exists()
    assert (run_dir / "reports" / "15_final_analytical_report.md").exists()
    assert (run_dir / "reports" / "16_final_analytical_report.html").exists()
    assert (run_dir / "exports" / "11_master_gis_results.geojson").exists()
    assert (run_dir / "logs" / "workflow_manifest.json").exists()

    history = list_saved_workflow_runs(runs_root=tmp_path)
    assert len(history) == 1
    assert history[0]["workflow_run_id"] == run.workflow_run_id

    manifest = load_workflow_manifest(run.workflow_run_id, runs_root=tmp_path)
    assert manifest["workflow_run_id"] == run.workflow_run_id
    assert manifest["cross_stage_validation"]["passed"] is True
    assert manifest["dataset_fingerprint"] == run.master_data.dataset_fingerprint
