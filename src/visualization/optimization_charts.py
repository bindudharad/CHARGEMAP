"""Dark-cyan Plotly visualizations for Optimal Charging Location Studio."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from src.optimization.sensitivity_service import BudgetSensitivityResult, ThresholdSensitivityResult
from src.optimization.solution_validator import OptimizationRunBundle
from src.visualization.distance_similarity_charts import (
    AMBER,
    CORAL,
    CYAN,
    INK_MUTED,
    INK_PRIMARY,
    TEAL,
    _apply_dark_cyan_layout,
)

EMERALD = "#34d399"
GOLD = "#fde047"


def baseline_vs_optimized_coverage_chart(bundle: OptimizationRunBundle) -> go.Figure:
    """Grouped bar chart comparing Baseline vs MCLP Optimized coverage percentages & cell counts."""
    comp = bundle.scenario_comparison
    if comp is None:
        fig = go.Figure()
        fig.add_annotation(
            text="No feasible scenario comparison available for this run.",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font={"color": INK_MUTED, "size": 13},
        )
        return _apply_dark_cyan_layout(fig, "Baseline vs. Optimized Coverage", height=360)

    em = comp.existing_metrics
    pm = comp.proposed_metrics

    categories = ["Count Coverage (%)", "Demand-Weighted Coverage (%)", "Uncovered Demand Share (%)"]
    base_vals = [
        float(em.count_coverage_pct or 0.0),
        float(em.demand_weighted_coverage_pct or 0.0),
        float(em.uncovered_demand_pct or 0.0),
    ]
    opt_vals = [
        float(pm.count_coverage_pct or 0.0),
        float(pm.demand_weighted_coverage_pct or 0.0),
        float(pm.uncovered_demand_pct or 0.0),
    ]

    fig = go.Figure(
        data=[
            go.Bar(
                name="Baseline (Existing)",
                x=categories,
                y=base_vals,
                text=[f"{v:.1f}%" for v in base_vals],
                textposition="outside",
                textfont={"color": INK_PRIMARY, "size": 11},
                marker_color="#0284c7",
            ),
            go.Bar(
                name=f"Optimized (+{len(bundle.model_result.selected_candidate_ids)} Selected)",
                x=categories,
                y=opt_vals,
                text=[f"{v:.1f}%" for v in opt_vals],
                textposition="outside",
                textfont={"color": INK_PRIMARY, "size": 11},
                marker_color=EMERALD,
            ),
        ]
    )
    fig.update_layout(barmode="group")
    fig.update_yaxes(title_text="Percentage (%)", range=[0, 114])
    return _apply_dark_cyan_layout(
        fig,
        f"Baseline vs. MCLP Coverage ({bundle.metadata['distance_method']}, R = {bundle.metadata['threshold_km']:g} km)",
        height=390,
    )


def candidate_contribution_chart(bundle: OptimizationRunBundle) -> go.Figure:
    """
    Compare standalone baseline contribution vs marginal removal impact per selected candidate,
    making clear that standalone site impact != unique combination contribution.
    """
    sel_df = bundle.selected_candidates_df
    if sel_df is None or len(sel_df) == 0:
        fig = go.Figure()
        fig.add_annotation(
            text="No candidates selected in this optimization run.",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font={"color": INK_MUTED, "size": 13},
        )
        return _apply_dark_cyan_layout(fig, "Selected Candidate Contribution Breakdown", height=360)

    cids = sel_df["candidate_id"].astype(str).tolist()
    standalone = sel_df["standalone_newly_coverable_weight"].astype(float).tolist()
    removal_loss = sel_df["marginal_removal_loss_weight"].astype(float).tolist()

    fig = go.Figure(
        data=[
            go.Bar(
                name="Standalone New Demand Weight (vs Baseline Alone)",
                x=cids,
                y=standalone,
                text=[f"{v:,.1f}" for v in standalone],
                textposition="outside",
                marker_color=CYAN,
            ),
            go.Bar(
                name="Unique Marginal Removal Impact (Within Optimal Set)",
                x=cids,
                y=removal_loss,
                text=[f"{v:,.1f}" for v in removal_loss],
                textposition="outside",
                marker_color=GOLD,
            ),
        ]
    )
    fig.update_layout(barmode="group")
    max_y = max(standalone + removal_loss + [10.0])
    fig.update_yaxes(title_text="Demand Weight Contribution", range=[0, max_y * 1.24])
    fig.update_xaxes(title_text="Selected Candidate ID (SYNTHETIC)")
    return _apply_dark_cyan_layout(
        fig,
        "Selected Sites: Standalone Benefit vs. Unique Marginal Removal Impact",
        height=390,
    )


def budget_sensitivity_chart(
    budget_res: BudgetSensitivityResult,
    active_p: int | None = None,
) -> go.Figure:
    """Dual-series curve across additional station budget P showing coverage % and marginal step gain."""
    df = budget_res.curve_df.dropna(subset=["optimized_weighted_coverage_pct"]).copy()
    if len(df) == 0:
        fig = go.Figure()
        return _apply_dark_cyan_layout(fig, "Station Budget Sensitivity (P)", height=380)

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(
        go.Scatter(
            x=df["budget_p"],
            y=df["optimized_weighted_coverage_pct"],
            mode="lines+markers+text",
            name="Optimized Demand-Weighted Coverage (%)",
            line={"color": CYAN, "width": 3},
            marker={"size": 9, "color": EMERALD},
            text=[f"{v:.1f}%" for v in df["optimized_weighted_coverage_pct"]],
            textposition="top center",
            textfont={"color": INK_PRIMARY, "size": 10},
        ),
        secondary_y=False,
    )
    fig.add_trace(
        go.Bar(
            x=df["budget_p"],
            y=df["marginal_gain_over_prev_p"],
            name="Marginal Gain Over P-1 (Weight)",
            marker_color="rgba(245, 158, 11, 0.55)",
            width=0.42,
        ),
        secondary_y=True,
    )

    fig.add_hline(
        y=budget_res.baseline_weighted_coverage_pct,
        line_dash="dot",
        line_color=CORAL,
        annotation_text=f"Baseline {budget_res.baseline_weighted_coverage_pct:.1f}%",
        annotation_font={"color": CORAL, "size": 11},
    )
    if active_p is not None and int(df["budget_p"].min()) <= int(active_p) <= int(df["budget_p"].max()):
        fig.add_vline(
            x=int(active_p),
            line_dash="dash",
            line_color=GOLD,
            annotation_text=f"Active P={active_p}",
            annotation_position="bottom right",
            annotation_font={"color": GOLD, "size": 11},
        )

    fig.update_xaxes(title_text="Additional Station Budget P", dtick=1)
    fig.update_yaxes(title_text="Demand-Weighted Coverage (%)", range=[0, 110], secondary_y=False)
    fig.update_yaxes(title_text="Marginal Gain (Weight)", secondary_y=True)
    return _apply_dark_cyan_layout(
        fig,
        f"Budget Sensitivity ({budget_res.distance_method}, R = {budget_res.threshold_km:g} km)",
        height=410,
    )


def threshold_sensitivity_chart(thresh_res: ThresholdSensitivityResult) -> go.Figure:
    """Compare Existing Baseline vs MCLP Optimized coverage across service-distance thresholds R."""
    df = thresh_res.curve_df.dropna(subset=["optimized_weighted_coverage_pct"]).copy()
    if len(df) == 0:
        fig = go.Figure()
        return _apply_dark_cyan_layout(fig, "Coverage Threshold Sensitivity (R)", height=380)

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=df["threshold_km"],
            y=df["existing_weighted_coverage_pct"],
            mode="lines+markers",
            name="Baseline Existing Weighted Coverage (%)",
            line={"color": CORAL, "width": 2.5, "dash": "dash"},
            marker={"size": 8, "color": CORAL},
        )
    )
    fig.add_trace(
        go.Scatter(
            x=df["threshold_km"],
            y=df["optimized_weighted_coverage_pct"],
            mode="lines+markers+text",
            name=f"MCLP Optimized Weighted Coverage (%, P={thresh_res.station_budget_p})",
            line={"color": CYAN, "width": 3},
            marker={"size": 9, "color": EMERALD},
            text=[f"{v:.1f}%" for v in df["optimized_weighted_coverage_pct"]],
            textposition="top center",
            textfont={"color": INK_PRIMARY, "size": 10},
        )
    )
    fig.update_xaxes(title_text="Service-Distance Threshold R (km)", range=[min(df["threshold_km"]) - 0.35, max(df["threshold_km"]) + 0.35])
    fig.update_yaxes(title_text="Demand-Weighted Coverage (%)", range=[0, 112])
    return _apply_dark_cyan_layout(
        fig,
        f"Threshold Sensitivity ({thresh_res.distance_method}, P = {thresh_res.station_budget_p})",
        height=390,
    )


def mclp_vs_greedy_chart(bundle: OptimizationRunBundle) -> go.Figure:
    """Compare exact MCLP objective vs sequential Greedy heuristic objective when available."""
    greedy = bundle.greedy_comparison
    if greedy is None or bundle.model_result.objective_value is None:
        fig = go.Figure()
        return _apply_dark_cyan_layout(fig, "MCLP vs Greedy Heuristic Comparison", height=320)

    mclp_obj = float(bundle.model_result.objective_value)
    gr_obj = float(greedy.objective_newly_covered_weight)
    mclp_cells = bundle.validation_report.recomputed_newly_covered_cells
    gr_cells = greedy.newly_covered_cells_count

    fig = go.Figure(
        data=[
            go.Bar(
                x=["Exact PuLP MCLP", "Greedy Sequential Heuristic"],
                y=[mclp_obj, gr_obj],
                text=[
                    f"{mclp_obj:,.2f} ({mclp_cells} cells)",
                    f"{gr_obj:,.2f} ({gr_cells} cells)",
                ],
                textposition="outside",
                textfont={"color": INK_PRIMARY, "size": 11},
                marker_color=[EMERALD, AMBER],
                width=0.45,
            )
        ]
    )
    top = max(mclp_obj, gr_obj, 10.0)
    fig.update_yaxes(title_text="Newly Covered Demand Weight", range=[0, top * 1.24])
    return _apply_dark_cyan_layout(
        fig,
        "Exact PuLP MCLP vs. Greedy Heuristic",
        height=340,
    )
