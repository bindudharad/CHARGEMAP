"""Plotly visualizations for the ChargeMap Integrated Analytical Workspace."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from src.visualization.coverage_charts import EMERALD, _style_chart
from src.visualization.distance_similarity_charts import AMBER, CORAL, CYAN, INK_PRIMARY, TEAL
from src.workflow.workflow_comparison import WorkflowRunComparison
from src.workflow.workflow_config import STAGE_LABELS, STAGE_ORDER
from src.workflow.workflow_models import (
    STATUS_BLOCKED,
    STATUS_COMPLETED,
    STATUS_COMPLETED_WITH_WARNINGS,
    STATUS_FAILED,
    STATUS_STALE,
    IntegratedWorkflowRun,
)


def workflow_stage_runtime_chart(run: IntegratedWorkflowRun) -> go.Figure:
    """Horizontal bar chart of stage execution runtimes colored by completion status."""
    status_colors = {
        STATUS_COMPLETED: EMERALD,
        STATUS_COMPLETED_WITH_WARNINGS: TEAL,
        STATUS_STALE: AMBER,
        STATUS_FAILED: CORAL,
        STATUS_BLOCKED: "#ef4444",
    }
    labels, runtimes, colors, texts, statuses = [], [], [], [], []
    for stage in STAGE_ORDER:
        meta = run.stage_meta.get(stage)
        lbl = STAGE_LABELS.get(stage, stage)
        rt = float(meta.runtime_sec) if (meta and meta.runtime_sec is not None) else 0.0
        st = meta.status if meta else "NOT STARTED"
        labels.append(lbl)
        runtimes.append(rt)
        colors.append(status_colors.get(st, "#64748b"))
        texts.append(f"{rt:.2f}s")
        statuses.append(st)

    fig = go.Figure(
        data=go.Bar(
            y=labels[::-1],
            x=runtimes[::-1],
            orientation="h",
            text=texts[::-1],
            customdata=statuses[::-1],
            hovertemplate="<b>%{y}</b><br>Runtime: %{x:.3f}s<br>Status: %{customdata}<extra></extra>",
            textposition="outside",
            cliponaxis=False,
            textfont={"color": "#cbd5e1", "family": "monospace", "size": 10},
            marker={"color": colors[::-1]},
        )
    )
    max_x = max(runtimes) if runtimes else 1.0
    fig.update_xaxes(title_text="Runtime (seconds)", range=[0, max(max_x * 1.28, 0.5)])
    fig.update_yaxes(title_text="Pipeline Stage")
    fig.update_layout(margin=dict(l=16, r=24, t=46, b=28))
    return _style_chart(fig, f"Stage Runtimes ({run.workflow_run_id[-9:]})", height=340)


def integrated_coverage_improvement_chart(run: IntegratedWorkflowRun) -> go.Figure:
    """Compare baseline existing coverage against verified MCLP optimized coverage."""
    cov = run.coverage_result
    opt = run.optimization_result
    if cov is None:
        return _style_chart(go.Figure(), "Baseline vs. Optimized Coverage", height=350)

    categories = ["Count (%)"]
    base_vals = [cov.metrics.count_coverage_pct or 0.0]
    opt_vals = [
        (opt.recomputed_count_coverage_pct or 0.0)
        if opt is not None and opt.recomputed_count_coverage_pct is not None
        else (cov.metrics.count_coverage_pct or 0.0)
    ]

    if cov.weighted_coverage_available and cov.metrics.demand_weighted_coverage_pct is not None:
        categories.append("Weighted (%)")
        base_vals.append(cov.metrics.demand_weighted_coverage_pct)
        opt_vals.append(
            opt.recomputed_weighted_coverage_pct
            if opt is not None and opt.recomputed_weighted_coverage_pct is not None
            else cov.metrics.demand_weighted_coverage_pct
        )

    fig = go.Figure(
        data=[
            go.Bar(
                name="Existing Baseline",
                x=categories,
                y=base_vals,
                text=[f"{v:.1f}%" for v in base_vals],
                textposition="outside",
                marker_color="#38bdf8",
            ),
            go.Bar(
                name="MCLP Optimized" if opt else "Optimized (Pending)",
                x=categories,
                y=opt_vals,
                text=[f"{v:.1f}%" for v in opt_vals],
                textposition="outside",
                marker_color=EMERALD if opt else "#475569",
            ),
        ]
    )
    fig.update_layout(barmode="group")
    fig.update_yaxes(title_text="Coverage (%)", range=[0, 114])
    return _style_chart(fig, f"Baseline vs. MCLP Optimized (R = {cov.threshold_km:g} km)", height=360)


def scenario_runs_comparison_chart(comp: WorkflowRunComparison) -> go.Figure:
    """Bar chart comparing Existing vs Optimized coverage % across Scenario A and Scenario B."""
    df = comp.comparison_df.set_index("metric")
    metrics_to_plot = ["Existing Coverage (%)", "Optimized Coverage (%)"]
    a_vals = [
        float(df.loc[m, "scenario_a"]) if isinstance(df.loc[m, "scenario_a"], (int, float)) else 0.0
        for m in metrics_to_plot
    ]
    b_vals = [
        float(df.loc[m, "scenario_b"]) if isinstance(df.loc[m, "scenario_b"], (int, float)) else 0.0
        for m in metrics_to_plot
    ]
    fig = go.Figure(
        data=[
            go.Bar(name=f"A: {comp.run_a_id[-9:]}", x=["Existing (%)", "Optimized (%)"], y=a_vals, marker_color=CYAN),
            go.Bar(name=f"B: {comp.run_b_id[-9:]}", x=["Existing (%)", "Optimized (%)"], y=b_vals, marker_color=AMBER),
        ]
    )
    fig.update_layout(barmode="group")
    fig.update_yaxes(title_text="Coverage (%)", range=[0, 112])
    return _style_chart(fig, "Scenario A vs. Scenario B Coverage", height=350)
