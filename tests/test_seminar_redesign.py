"""Automated AppTest & unit tests for the 4-Section ChargeMap Seminar Redesign & 7-Scene Presentation Mode."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_four_section_navigation_and_reset_demo() -> None:
    at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)
    at.run()
    assert not at.exception
    assert at.session_state["seminar_section"] == "overview"

    # Verify all 4 main navigation buttons exist
    btn_keys = {b.key for b in at.button}
    assert {"nav_sec_overview", "nav_sec_map", "nav_sec_analyze", "nav_sec_optimize"}.issubset(btn_keys)
    assert "seminar_pres_toggle" in btn_keys
    assert "seminar_reset_demo" in btn_keys

    # Start Exploring -> Section 2 (Explore Map)
    at.button(key="overview_start_exploring").click().run()
    assert not at.exception
    assert at.session_state["seminar_section"] == "map"
    assert "study_area" in at.session_state["wf_completed"]

    # Navigate -> Section 3 (Analyze)
    at.button(key="nav_sec_analyze").click().run()
    assert not at.exception
    assert at.session_state["seminar_section"] == "analyze"
    assert "demand" in at.session_state["wf_completed"]

    # Navigate -> Section 4 (Optimize) and run actual MILP solver
    at.button(key="nav_sec_optimize").click().run()
    assert not at.exception
    assert at.session_state["seminar_section"] == "optimize"

    at.button(key="seminar_run_opt_btn").click().run()
    assert not at.exception
    res = at.session_state["seminar_opt_result"]
    assert res is not None
    assert res["is_feasible"] is True
    assert res["is_optimal"] is True
    assert len(res["selected_candidate_ids"]) == 3
    assert res["newly_covered_cells"] > 0
    assert res["feasibility_partition"]["construction_ready_count"] == 0

    # Reset Demo restores overview & clears transient optimization result cleanly
    at.button(key="seminar_reset_demo").click().run()
    assert not at.exception
    assert at.session_state["seminar_section"] == "overview"
    assert at.session_state["seminar_opt_result"] is None


def test_seven_scene_presentation_mode_preserves_workspace_state() -> None:
    at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)
    at.run()
    assert not at.exception

    # Navigate to Analyze in normal workspace first
    at.button(key="nav_sec_analyze").click().run()
    assert at.session_state["seminar_section"] == "analyze"

    # Launch 10-Min Presentation Mode
    at.button(key="seminar_pres_toggle").click().run()
    assert not at.exception
    assert at.session_state["pres_active"] is True
    assert at.session_state["pres_scene_idx"] == 0

    # Step Next -> Scene 2, then Previous -> Scene 1
    at.button(key="pres_next_btn").click().run()
    assert not at.exception
    assert at.session_state["pres_scene_idx"] == 1

    at.button(key="pres_prev_btn").click().run()
    assert not at.exception
    assert at.session_state["pres_scene_idx"] == 0

    # Exit Presentation Mode -> returns cleanly to preserved 'analyze' section!
    at.button(key="pres_exit_btn").click().run()
    assert not at.exception
    assert at.session_state["pres_active"] is False
    assert at.session_state["seminar_section"] == "analyze"
