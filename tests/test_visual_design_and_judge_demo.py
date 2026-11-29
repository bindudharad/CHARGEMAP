"""Tests for the unified Obsidian-Cyan design system, Overview telemetry counters, and Guided Judge Demo."""

from __future__ import annotations

from pathlib import Path

import plotly.graph_objects as go
from streamlit.testing.v1 import AppTest

from src.visualization.design_system import (
    DESIGN_TOKENS,
    JUDGE_DEMO_SCENES,
    SEMANTIC_COLORS,
    apply_chargemap_plotly_theme,
)
from src.visualization.overview_metrics import collect_overview_payload
from src.visualization.overview_renderer import build_overview_html

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_unified_dark_theme_and_design_tokens() -> None:
    cfg_text = (PROJECT_ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
    assert 'base = "dark"' in cfg_text
    assert "#080D12" in cfg_text
    assert "#00D9FF" in cfg_text

    css_text = (PROJECT_ROOT / "assets" / "styles.css").read_text(encoding="utf-8")
    assert "--cm-obsidian: #080D12" in css_text
    assert "prefers-reduced-motion" in css_text

    assert DESIGN_TOKENS["cyan"] == "#00D9FF"
    assert SEMANTIC_COLORS["positive"] == "#00E5B5"

    fig = apply_chargemap_plotly_theme(go.Figure(), title="Test")
    assert fig.layout.title.text == "Test"
    assert fig.layout.font.color == DESIGN_TOKENS["soft_white"]


def test_judge_demo_scenes_map_to_existing_pages() -> None:
    assert len(JUDGE_DEMO_SCENES) == 8
    for scene in JUDGE_DEMO_SCENES:
        assert (PROJECT_ROOT / scene["page"]).exists(), f"Missing target page {scene['page']}"


def test_overview_includes_live_real_metrics_counters_and_judge_demo_overlay() -> None:
    payload = collect_overview_payload()
    m = payload["metrics"]
    assert m["real_municipal_sites"] == 18
    assert m["real_district_sites"] == 66
    assert m["worldpop_2020_total"] > 100_000

    html_doc = build_overview_html(payload=payload, inline_assets=True)
    assert 'id="openJudgeDemoBtn"' in html_doc
    assert 'id="judgeDemoOverlay"' in html_doc
    assert "data-counter-target=" in html_doc
    assert "Open Real-World Data Quality Studio" in html_doc


def test_streamlit_home_judge_demo_interactive_flow() -> None:
    at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=25)
    at.run()
    assert not at.exception

    # Click Start Judge Demo toggle
    demo_btns = [b for b in at.button if b.key == "home_judge_demo_toggle"]
    assert len(demo_btns) == 1
    demo_btns[0].click().run()
    assert not at.exception
    assert at.session_state["judge_demo_active"] is True
    assert at.session_state["judge_demo_idx"] == 0

    # Advance to Scene 2
    next_btns = [b for b in at.button if b.key == "judge_next_0"]
    assert len(next_btns) == 1
    next_btns[0].click().run()
    assert not at.exception
    assert at.session_state["judge_demo_idx"] == 1

    # Exit cleanly
    exit_btns = [b for b in at.button if b.key == "judge_exit_1"]
    assert len(exit_btns) == 1
    exit_btns[0].click().run()
    assert not at.exception
    assert at.session_state["judge_demo_active"] is False
