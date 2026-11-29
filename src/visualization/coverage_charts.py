"""Dark-cyan Plotly visualizations for ChargeMap Charging Coverage Analysis Studio."""

from __future__ import annotations

from typing import Sequence

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from src.analysis.coverage.candidate_impact_analysis import CandidateImpactResult
from src.analysis.coverage.coverage_engine import (
    STATUS_COVERED,
    STATUS_UNAVAILABLE,
    STATUS_UNCOVERED,
    STATUS_UNREACHABLE,
    CoverageEvaluationResult,
)
from src.analysis.coverage.coverage_metrics import CoverageMetricsReport
from src.analysis.coverage.scenario_comparison import (
    ScenarioComparisonResult,
    SensitivityCurveResult,
)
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
SLATE = "#64748b"


def _style_chart(fig: go.Figure, title: str, height: int = 380) -> go.Figure:
    fig = _apply_dark_cyan_layout(fig, title, height=height)
    fig.update_layout(
        title={"font": {"size": 12.5}},
        margin={"l": 56, "r": 24, "t": 72, "b": 58},
    )
    fig.update_xaxes(automargin=True)
    fig.update_yaxes(automargin=True)
    return fig


def nearest_distance_histogram_chart(
    evaluation: CoverageEvaluationResult,
    title: str = "Nearest-Station Distance Distribution",
) -> go.Figure:
    """Histogram of nearest evaluated station distances with configured threshold marker."""
    df = evaluation.cell_results_df
    valid = df[df["nearest_distance_km"].notna()].copy()
    if len(valid) == 0:
        fig = go.Figure()
        fig.add_annotation(
            text="No evaluated nearest-station distances available.",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font={"color": INK_MUTED, "size": 13},
        )
        return _apply_dark_cyan_layout(fig, title, height=380)

    cov_vals = valid.loc[valid["coverage_status"] == STATUS_COVERED, "nearest_distance_km"]
    unc_vals = valid.loc[valid["coverage_status"] != STATUS_COVERED, "nearest_distance_km"]

    fig = go.Figure()
    if len(cov_vals) > 0:
        fig.add_trace(
            go.Histogram(
                x=cov_vals,
                name=f"Covered (<= {evaluation.threshold_km:g} km)",
                marker_color=CYAN,
                opacity=0.82,
                nbinsx=20,
            )
        )
    if len(unc_vals) > 0:
        fig.add_trace(
            go.Histogram(
                x=unc_vals,
                name=f"Uncovered (> {evaluation.threshold_km:g} km)",
                marker_color=CORAL,
                opacity=0.82,
                nbinsx=20,
            )
        )

    fig.add_vline(
        x=evaluation.threshold_km,
        line_width=2,
        line_dash="dash",
        line_color=AMBER,
        annotation_text=f"Threshold R = {evaluation.threshold_km:g} km",
        annotation_position="top right",
        annotation_font_color=AMBER,
    )
    fig.update_layout(barmode="overlay")
    fig.update_xaxes(title_text=f"Nearest Distance (km · {evaluation.distance_method})")
    fig.update_yaxes(title_text="Grid Cell Count")
    return _style_chart(fig, title, height=380)


def distance_band_bar_chart(
    band_df: pd.DataFrame,
    metric_mode: str = "cells",
    title: str | None = None,
) -> go.Figure:
    """Bar chart of cell count or demand weight across non-overlapping distance bands."""
    if len(band_df) == 0:
        return _style_chart(go.Figure(), title or "Distance Bands", height=360)

    if metric_mode == "weight" and band_df["demand_weight_sum"].notna().any():
        y_col = "demand_weight_sum"
        y_title = "Demand Weight (SYNTHETIC)"
        texts = [
            f"{v:,.0f} ({p:.1f}%)" if pd.notna(v) and pd.notna(p) else "N/A"
            for v, p in zip(band_df[y_col], band_df["pct_of_demand_weight"])
        ]
        default_title = "Demand Weight by Distance Band"
    else:
        y_col = "cell_count"
        y_title = "Grid Cell Count"
        texts = [
            f"{int(v)} ({p:.1f}%)"
            for v, p in zip(band_df[y_col], band_df["pct_of_cells"])
        ]
        default_title = "Grid Cells by Distance Band"

    palette = [CYAN, TEAL, "#38bdf8", AMBER, CORAL, SLATE, "#475569"]
    colors = [palette[i % len(palette)] for i in range(len(band_df))]

    fig = go.Figure(
        data=go.Bar(
            x=band_df["distance_band"],
            y=band_df[y_col].fillna(0),
            text=texts,
            textposition="outside",
            textfont={"color": INK_PRIMARY, "family": "monospace", "size": 10.5},
            marker={"color": colors, "line": {"color": "rgba(255,255,255,0.18)", "width": 1}},
        )
    )
    max_y = float(band_df[y_col].fillna(0).max()) if len(band_df) else 10.0
    fig.update_yaxes(title_text=y_title, range=[0, max(max_y * 1.25, 5.0)])
    fig.update_xaxes(title_text="Distance Band")
    return _style_chart(fig, title or default_title, height=370)


def covered_vs_uncovered_comparison_chart(metrics: CoverageMetricsReport) -> go.Figure:
    """Grouped bar chart comparing Count-Based vs Demand-Weighted Coverage %."""
    categories = ["Count Coverage"]
    covered_vals = [metrics.count_coverage_pct if metrics.count_coverage_pct is not None else 0.0]
    uncovered_vals = [
        round(100.0 - metrics.count_coverage_pct, 2)
        if metrics.count_coverage_pct is not None
        else 0.0
    ]

    if metrics.weighted_coverage_available and metrics.demand_weighted_coverage_pct is not None:
        categories.append("Weighted (SYNTHETIC)")
        covered_vals.append(metrics.demand_weighted_coverage_pct)
        uncovered_vals.append(
            metrics.uncovered_demand_pct
            if metrics.uncovered_demand_pct is not None
            else round(100.0 - metrics.demand_weighted_coverage_pct, 2)
        )

    fig = go.Figure(
        data=[
            go.Bar(
                name="Covered",
                x=categories,
                y=covered_vals,
                text=[f"{v:.2f}%" for v in covered_vals],
                textposition="inside",
                marker_color=TEAL,
            ),
            go.Bar(
                name="Uncovered",
                x=categories,
                y=uncovered_vals,
                text=[f"{v:.2f}%" for v in uncovered_vals],
                textposition="inside",
                marker_color=CORAL,
            ),
        ]
    )
    fig.update_layout(barmode="stack")
    fig.update_yaxes(title_text="Share (%)", range=[0, 108])
    return _style_chart(fig, "Covered vs. Uncovered Share (%)", height=360)


def station_assignment_bar_chart(station_summary_df: pd.DataFrame) -> go.Figure:
    """Bar chart of nearest-station spatial demand associations (SYNTHETIC)."""
    if len(station_summary_df) == 0:
        return _style_chart(go.Figure(), "Nearest-Station Demand Association", height=370)

    df = station_summary_df.sort_values("assigned_cells", ascending=True)
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            y=df["station_id"],
            x=df["assigned_cells_within_threshold"],
            name="Assigned Cells <= R",
            orientation="h",
            marker_color=CYAN,
        )
    )
    beyond = (df["assigned_cells"] - df["assigned_cells_within_threshold"]).clip(lower=0)
    fig.add_trace(
        go.Bar(
            y=df["station_id"],
            x=beyond,
            name="Assigned Cells > R",
            orientation="h",
            marker_color=CORAL,
        )
    )
    fig.update_layout(barmode="stack")
    fig.update_xaxes(title_text="Assigned Cells (Spatial Association)")
    fig.update_yaxes(title_text="Synthetic Station ID")
    return _style_chart(
        fig,
        "Nearest-Station Spatial Assignment (SYNTHETIC)",
        height=max(360, 30 * len(df) + 120),
    )


def scenario_comparison_bar_chart(comparison: ScenarioComparisonResult) -> go.Figure:
    """Bar chart comparing Existing vs Proposed count & demand-weighted coverage (%)."""
    ex = comparison.existing_metrics
    pr = comparison.proposed_metrics
    labels = ["Count (%)"]
    ex_vals = [ex.count_coverage_pct or 0.0]
    pr_vals = [pr.count_coverage_pct or 0.0]

    if ex.weighted_coverage_available and pr.weighted_coverage_available:
        labels.append("Weighted (%)")
        ex_vals.append(ex.demand_weighted_coverage_pct or 0.0)
        pr_vals.append(pr.demand_weighted_coverage_pct or 0.0)

    fig = go.Figure(
        data=[
            go.Bar(
                name=f"Existing ({ex.metadata['station_count']})",
                x=labels,
                y=ex_vals,
                text=[f"{v:.1f}%" for v in ex_vals],
                textposition="outside",
                marker_color="#38bdf8",
            ),
            go.Bar(
                name=f"Proposed ({pr.metadata['station_count']})",
                x=labels,
                y=pr_vals,
                text=[f"{v:.1f}%" for v in pr_vals],
                textposition="outside",
                marker_color=EMERALD,
            ),
        ]
    )
    fig.update_layout(barmode="group")
    fig.update_yaxes(title_text="Coverage (%)", range=[0, 114])
    return _style_chart(
        fig,
        f"Existing vs. Proposed (R = {comparison.existing_eval.threshold_km:g} km)",
        height=370,
    )


def candidate_impact_ranking_chart(
    impact: CandidateImpactResult,
    top_n: int = 15,
) -> go.Figure:
    """Horizontal bar chart of top candidate sites by individual marginal impact."""
    df = impact.impact_df.head(top_n).copy()
    if len(df) == 0:
        return _style_chart(go.Figure(), "Candidate Marginal Impact", height=380)

    df = df.iloc[::-1]
    use_weight = df["additional_covered_weight"].notna().any()
    x_col = "additional_covered_weight" if use_weight else "newly_covered_cells"
    x_title = "Marginal Weight" if use_weight else "Newly Covered Cells"

    fig = go.Figure(
        data=go.Bar(
            y=df["candidate_id"],
            x=df[x_col],
            orientation="h",
            text=[
                f"+{int(c)} cells"
                for c in df["newly_covered_cells"]
            ],
            textposition="inside",
            insidetextanchor="end",
            textfont={"color": "#030712", "family": "monospace", "size": 10},
            marker={"color": AMBER, "line": {"color": "rgba(255,255,255,0.2)", "width": 1}},
        )
    )
    max_x = float(df[x_col].max()) if len(df) else 10.0
    fig.update_xaxes(title_text=x_title, range=[0, max(max_x * 1.12, 1.0)])
    fig.update_yaxes(title_text="Candidate ID")
    return _style_chart(
        fig,
        f"Top {len(df)} Candidates (Marginal)",
        height=max(390, 26 * len(df) + 120),
    )


def sensitivity_curve_chart(
    sensitivity: SensitivityCurveResult,
    metric_col: str = "count_coverage_pct",
    title: str | None = None,
) -> go.Figure:
    """Line chart of coverage C(R) vs distance threshold R for existing & optional proposed."""
    df = sensitivity.curve_df
    if len(df) == 0 or metric_col not in df.columns or df[metric_col].isna().all():
        fig = go.Figure()
        fig.add_annotation(
            text="Selected sensitivity metric is unavailable.",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font={"color": INK_MUTED},
        )
        return _style_chart(fig, title or "Coverage Sensitivity Curve", height=370)

    fig = go.Figure()
    color_map = {
        "Existing Stations (SYNTHETIC)": CYAN,
        "Proposed Union (SYNTHETIC)": EMERALD,
    }
    for scen_name, grp in df.groupby("scenario"):
        grp_s = grp.sort_values("threshold_km")
        fig.add_trace(
            go.Scatter(
                x=grp_s["threshold_km"],
                y=grp_s[metric_col],
                mode="lines+markers",
                name=str(scen_name),
                line={"color": color_map.get(str(scen_name), AMBER), "width": 3},
                marker={"size": 8},
                text=[f"{v:.2f}%" if pd.notna(v) else "N/A" for v in grp_s[metric_col]],
                hovertemplate="R = %{x} km<br>Coverage = %{y:.2f}%<extra></extra>",
            )
        )

    is_weighted = metric_col == "demand_weighted_coverage_pct"
    y_lbl = "Weighted Coverage (%)" if is_weighted else "Count Coverage (%)"
    default_title = (
        "Demand-Weighted Coverage vs. R"
        if is_weighted
        else "Count-Based Coverage vs. R"
    )
    fig.update_xaxes(title_text="Threshold R (km)")
    fig.update_yaxes(title_text=y_lbl, range=[0, 105])
    return _style_chart(fig, title or default_title, height=370)
