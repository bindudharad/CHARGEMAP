"""Streamlit AppTest & Overview navigation tests for Milestone 9 Integrated Intelligence Workspace."""

from __future__ import annotations

from pathlib import Path
import shutil

from streamlit.testing.v1 import AppTest

from src.visualization.overview_metrics import collect_overview_payload
from src.workflow import STATUS_COMPLETED, STATUS_COMPLETED_WITH_WARNINGS

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_overview_integrated_route_and_non_hardcoded_placeholder_invariant() -> None:
    payload = collect_overview_payload()
    assert "integrated_analysis" in payload["routes"]
    assert payload["routes"]["integrated_analysis"].endswith("/Integrated_Analysis")
    # Preserve Milestone 7/8 Overview integrity invariants tested in test_overview.py
    assert payload["metrics"]["underserved_cells"] is None
    assert payload["metrics"]["demand_weighted_coverage_pct"] is None


def test_integrated_analysis_streamlit_page_renders_and_executes() -> None:
    at = AppTest.from_file(str(PROJECT_ROOT / "pages" / "08_Integrated_Analysis.py"), default_timeout=60)
    at.run()
    assert not at.exception
    assert len(at.tabs) == 6
    assert any("CHARGEMAP INTEGRATED INTELLIGENCE WORKSPACE" in m.value for m in at.markdown)
    assert at.session_state["wf_active_run"].workflow_run_id == "PENDING-EXECUTION"

    artifact_dir_to_clean: str | None = None
    try:
        # Click "Run Full Workflow" button
        clicked = False
        for btn in at.button:
            if btn.label == "Run Full Workflow":
                btn.click()
                clicked = True
                break
        assert clicked is True

        at.run()
        assert not at.exception
        wf_run = at.session_state["wf_active_run"]
        artifact_dir_to_clean = wf_run.artifact_dir

        assert wf_run.workflow_run_id != "PENDING-EXECUTION"
        assert wf_run.overall_status in (STATUS_COMPLETED, STATUS_COMPLETED_WITH_WARNINGS)
        assert wf_run.cross_validation is not None and wf_run.cross_validation.passed is True
        assert wf_run.optimization_result is not None
        assert len(wf_run.optimization_result.selected_candidate_ids) == 5
        assert len(at.download_button) >= 16
    finally:
        if artifact_dir_to_clean and Path(artifact_dir_to_clean).exists():
            shutil.rmtree(artifact_dir_to_clean, ignore_errors=True)
