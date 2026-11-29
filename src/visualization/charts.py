"""Plotly analytical charts for synthetic EV demand exploration."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from src.utils.constants import COLORS
from src.visualization.design_system import DESIGN_TOKENS, apply_chargemap_plotly_theme

CATEGORY_COLOR_MAP = {
    "Low": DESIGN_TOKENS["grey"],
    "Medium": DESIGN_TOKENS["amber"],
    "High": DESIGN_TOKENS["cyan"],
}


def _apply_light_layout(fig: go.Figure, title: str) -> go.Figure:
    return apply_chargemap_plotly_theme(fig, title=title)


def demand_distribution_histogram(demand_df: pd.DataFrame) -> go.Figure:
    """Histogram of synthetic EV demand scores across grid cells."""
    fig = px.histogram(
        demand_df,
        x="demand_score",
        color="demand_category",
        nbins=20,
        color_discrete_map=CATEGORY_COLOR_MAP,
        category_orders={"demand_category": ["Low", "Medium", "High"]},
        labels={
            "demand_score": "Synthetic Demand Score (0–100)",
            "demand_category": "Category",
        },
    )
    fig.update_layout(bargap=0.08, yaxis_title="Grid Cell Count")
    return _apply_light_layout(fig, "Synthetic EV Demand Score Distribution")


def zone_demand_comparison_chart(demand_df: pd.DataFrame) -> go.Figure:
    """Zone-wise mean and spread comparison of synthetic demand scores."""
    summary = (
        demand_df.groupby("zone_type", as_index=False)
        .agg(mean_score=("demand_score", "mean"), cell_count=("cell_id", "count"))
        .sort_values("mean_score", ascending=True)
    )
    fig = px.bar(
        summary,
        x="mean_score",
        y="zone_type",
        orientation="h",
        text=summary["mean_score"].map(lambda v: f"{v:.1f}"),
        color_discrete_sequence=[COLORS["teal"]],
        labels={"mean_score": "Mean Synthetic Demand Score", "zone_type": "Simulated Zone Type"},
        hover_data=["cell_count"],
    )
    fig.update_traces(textposition="outside")
    fig.update_layout(xaxis_range=[0, 105])
    return _apply_light_layout(fig, "Zone-Wise Mean Synthetic Demand Score")


def demand_category_chart(demand_df: pd.DataFrame) -> go.Figure:
    """Bar chart of Low, Medium, and High synthetic demand cell counts."""
    counts = (
        demand_df["demand_category"]
        .value_counts()
        .reindex(["Low", "Medium", "High"], fill_value=0)
        .reset_index()
    )
    counts.columns = ["demand_category", "count"]
    fig = px.bar(
        counts,
        x="demand_category",
        y="count",
        color="demand_category",
        text="count",
        color_discrete_map=CATEGORY_COLOR_MAP,
        labels={"demand_category": "Demand Category", "count": "Number of Grid Cells"},
    )
    fig.update_traces(textposition="outside")
    fig.update_layout(showlegend=False)
    return _apply_light_layout(fig, "Grid Cells by Synthetic Demand Category")


def demand_ranking_chart(demand_df: pd.DataFrame, top_n: int = 15) -> go.Figure:
    """Horizontal bar chart of top-N highest synthetic demand grid cells."""
    top = demand_df.sort_values("demand_score", ascending=False).head(top_n).iloc[::-1]
    fig = px.bar(
        top,
        x="demand_score",
        y="cell_id",
        color="zone_type",
        orientation="h",
        labels={
            "demand_score": "Synthetic Demand Score",
            "cell_id": "Grid Cell ID",
            "zone_type": "Zone Type",
        },
    )
    fig.update_layout(xaxis_range=[0, 105])
    return _apply_light_layout(fig, f"Top {min(top_n, len(demand_df))} Synthetic Demand Grid Cells")
