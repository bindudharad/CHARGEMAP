"""Dark-cyan Plotly charts and Folium map builders for Distance & Similarity Analysis Studio."""

from __future__ import annotations

from typing import Any

import folium
import geopandas as gpd
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from src.visualization.distance_similarity_map import (  # noqa: F401
    build_distance_pair_map,
    build_similarity_profile_map,
)

DARK_BG = "#060b11"
PANEL_BG = "#0b131d"
GRID_LINE = "rgba(0, 229, 255, 0.12)"
INK_PRIMARY = "#f1f6fa"
INK_MUTED = "#94a3b8"
CYAN = "#00e5ff"
TEAL = "#14b8a6"
AMBER = "#f59e0b"
CORAL = "#ff6b6b"


def _apply_dark_cyan_layout(fig: go.Figure, title: str, height: int = 400) -> go.Figure:
    fig.update_layout(
        title={
            "text": title,
            "x": 0.0,
            "y": 0.96,
            "xanchor": "left",
            "yanchor": "top",
            "font": {"color": INK_PRIMARY, "size": 14, "family": "Inter, sans-serif"},
        },
        paper_bgcolor=DARK_BG,
        plot_bgcolor=PANEL_BG,
        font={"color": INK_PRIMARY, "family": "Inter, sans-serif", "size": 12},
        height=height,
        margin={"l": 64, "r": 24, "t": 88, "b": 64},
        xaxis={
            "gridcolor": GRID_LINE,
            "zerolinecolor": GRID_LINE,
            "tickfont": {"color": INK_MUTED},
            "title_font": {"color": INK_PRIMARY},
            "automargin": True,
        },
        yaxis={
            "gridcolor": GRID_LINE,
            "zerolinecolor": GRID_LINE,
            "tickfont": {"color": INK_MUTED},
            "title_font": {"color": INK_PRIMARY},
            "automargin": True,
        },
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.01,
            "xanchor": "left",
            "x": 0.0,
            "bgcolor": "rgba(6,11,17,0.85)",
            "bordercolor": GRID_LINE,
            "borderwidth": 1,
            "font": {"color": INK_PRIMARY, "size": 11},
        },
    )
    return fig


def distance_comparison_bar_chart(comparison_df: pd.DataFrame) -> go.Figure:
    """Bar chart comparing available distance measures for the selected location pair."""
    avail_df = comparison_df[comparison_df["availability"] == "Available"].copy()
    if len(avail_df) == 0:
        fig = go.Figure()
        return _apply_dark_cyan_layout(fig, "Distance Method Comparison (km)")

    color_map = {
        "Haversine": CYAN,
        "Euclidean": "#38bdf8",
        "Manhattan": TEAL,
        "Road network": AMBER,
    }
    colors = [color_map.get(m, CYAN) for m in avail_df["method"]]

    fig = go.Figure(
        data=[
            go.Bar(
                x=avail_df["method"],
                y=avail_df["distance_km"],
                text=[f"{v:.3f} km" for v in avail_df["distance_km"]],
                textposition="outside",
                textfont={"color": INK_PRIMARY, "family": "monospace"},
                marker={"color": colors, "line": {"color": "rgba(255,255,255,0.2)", "width": 1}},
                customdata=avail_df[["category", "crs_or_source", "distance_m"]].to_numpy(),
                hovertemplate=(
                    "<b>%{x}</b><br>"
                    "Distance: %{y:.4f} km (%{customdata[2]:.1f} m)<br>"
                    "Type: %{customdata[0]}<br>"
                    "CRS / Source: %{customdata[1]}<extra></extra>"
                ),
            )
        ]
    )
    max_y = float(avail_df["distance_km"].max()) if len(avail_df) else 1.0
    fig.update_yaxes(title_text="Distance (km)", range=[0, max(max_y * 1.22, 0.5)])
    fig.update_xaxes(title_text="Distance Measure")
    return _apply_dark_cyan_layout(fig, "Pairwise Distance Method Comparison (km)", height=380)


def distance_matrix_heatmap(
    matrix_df: pd.DataFrame,
    method_label: str,
    unit: str = "km",
) -> go.Figure:
    """Interactive Plotly heatmap for pairwise origin-to-destination distance matrices."""
    z_vals = matrix_df.to_numpy(dtype=float)
    show_text = matrix_df.shape[0] <= 18 and matrix_df.shape[1] <= 18
    text_vals = (
        np.vectorize(lambda v: f"{v:.2f}")(z_vals)
        if show_text
        else None
    )

    fig = go.Figure(
        data=go.Heatmap(
            z=z_vals,
            x=matrix_df.columns.tolist(),
            y=matrix_df.index.tolist(),
            colorscale=[
                [0.0, "#042f2e"],
                [0.25, "#0f766e"],
                [0.55, "#0284c7"],
                [0.80, "#00e5ff"],
                [1.0, "#f59e0b"],
            ],
            text=text_vals,
            texttemplate="%{text}" if show_text else None,
            textfont={"size": 10, "color": "#041016"},
            colorbar={"title": {"text": f"Distance ({unit})", "font": {"color": INK_PRIMARY}}},
            hovertemplate=(
                "Origin: <b>%{y}</b><br>"
                "Destination: <b>%{x}</b><br>"
                f"Distance: %{{z:.4f}} {unit}<extra></extra>"
            ),
        )
    )
    height = min(720, max(400, 180 + 22 * len(matrix_df.index)))
    fig.update_xaxes(title_text="Destination Stations / Sites", tickangle=-35)
    fig.update_yaxes(title_text=None, autorange="reversed")
    return _apply_dark_cyan_layout(
        fig,
        f"Pairwise {method_label} Distance Matrix ({unit})",
        height=height,
    )


SHORT_FEATURE_LABELS: dict[str, str] = {
    "EV Demand Proxy": "EV Proxy",
    "Population Proxy": "Population",
    "Commercial Activity": "Commercial",
    "Employment Activity": "Employment",
    "Institutional Activity": "Institutional",
    "Transport Activity": "Transport",
    "Road Accessibility": "Road Access",
}


def similarity_profile_comparison_chart(
    feature_comparison_df: pd.DataFrame,
    cell_a_id: str,
    cell_b_id: str,
    use_standardized: bool = False,
) -> go.Figure:
    """Grouped bar chart comparing demand-profile feature vectors of two cells."""
    col_a = "cell_a_analysis_val" if use_standardized else "cell_a_raw"
    col_b = "cell_b_analysis_val" if use_standardized else "cell_b_raw"
    y_title = "Standardized Value" if use_standardized else "Indicator Score (0–100)"
    x_labels = [
        SHORT_FEATURE_LABELS.get(str(lbl), str(lbl))
        for lbl in feature_comparison_df["feature_label"]
    ]

    fig = go.Figure(
        data=[
            go.Bar(
                name=f"Ref: {cell_a_id}",
                x=x_labels,
                y=feature_comparison_df[col_a],
                marker_color=CYAN,
                hovertemplate="%{x}<br>" + cell_a_id + ": %{y:.3f}<extra></extra>",
            ),
            go.Bar(
                name=f"Comp: {cell_b_id}",
                x=x_labels,
                y=feature_comparison_df[col_b],
                marker_color=TEAL,
                hovertemplate="%{x}<br>" + cell_b_id + ": %{y:.3f}<extra></extra>",
            ),
        ]
    )
    fig.update_layout(barmode="group")
    fig.update_xaxes(title_text="Demand Profile Feature", tickangle=-25, automargin=True)
    fig.update_yaxes(title_text=y_title, automargin=True)
    mode_tag = "Scaled" if use_standardized else "Raw"
    fig = _apply_dark_cyan_layout(
        fig,
        f"Profile Comparison ({mode_tag})",
        height=450,
    )
    fig.update_layout(margin={"l": 68, "r": 20, "t": 102, "b": 88})
    return fig


def similarity_matrix_heatmap(
    sim_matrix_df: pd.DataFrame,
    method_label: str,
    preprocessing_label: str = "Raw",
    feature_count: int | None = None,
) -> go.Figure:
    """Interactive Plotly heatmap for pairwise demand-profile similarity matrices."""
    z_vals = sim_matrix_df.to_numpy(dtype=float)
    finite_vals = z_vals[np.isfinite(z_vals)]
    obs_min = float(np.min(finite_vals)) if finite_vals.size > 0 else 0.0
    is_pearson = "pearson" in method_label.lower()
    use_diverging = is_pearson or obs_min < 0.0
    zmin = -1.0 if use_diverging else max(0.0, round(obs_min - 0.02, 2))
    zmax = 1.0
    show_text = sim_matrix_df.shape[0] <= 10
    text_vals = (
        np.vectorize(lambda v: "N/A" if np.isnan(v) else f"{v:.2f}")(z_vals)
        if show_text
        else None
    )

    colorscale = (
        [
            [0.0, "#ff6b6b"],
            [0.5, "#0f172a"],
            [0.75, "#0d9488"],
            [1.0, "#00e5ff"],
        ]
        if use_diverging
        else [
            [0.0, "#0b131d"],
            [0.45, "#0f766e"],
            [0.80, "#00b4d8"],
            [1.0, "#00e5ff"],
        ]
    )

    feat_info = f"{feature_count} features" if feature_count is not None else "selected features"
    heatmap_kwargs: dict[str, Any] = {
        "z": z_vals,
        "x": sim_matrix_df.columns.tolist(),
        "y": sim_matrix_df.index.tolist(),
        "zmin": zmin,
        "zmax": zmax,
        "colorscale": colorscale,
        "text": text_vals,
        "texttemplate": "%{text}" if show_text else None,
        "textfont": {"size": 10, "color": INK_PRIMARY},
        "colorbar": {"title": {"text": method_label, "font": {"color": INK_PRIMARY}}},
        "hovertemplate": (
            "Zone A: <b>%{y}</b><br>"
            "Zone B: <b>%{x}</b><br>"
            f"Method: {method_label} ({preprocessing_label}, {feat_info})<br>"
            "Coefficient: %{z:.4f}<extra></extra>"
        ),
    }
    if use_diverging:
        heatmap_kwargs["zmid"] = 0.0

    fig = go.Figure(data=go.Heatmap(**heatmap_kwargs))
    height = min(720, max(440, 190 + 24 * len(sim_matrix_df.index)))
    fig.update_xaxes(title_text="Demand Grid Cells", tickangle=-35)
    fig.update_yaxes(title_text=None, autorange="reversed")
    return _apply_dark_cyan_layout(
        fig,
        f"Pairwise Demand-Profile {method_label} Matrix",
        height=height,
    )


def similarity_vs_distance_scatter(
    ranked_df: pd.DataFrame,
    reference_id: str,
    method_label: str,
) -> go.Figure:
    """
    Plot demand-profile similarity against geographical Haversine distance.

    Demonstrates visually that high profile similarity does not imply geographic proximity.
    """
    plot_df = ranked_df[ranked_df["valid"] & ranked_df["similarity_score"].notna()].copy()
    if len(plot_df) == 0:
        fig = go.Figure()
        return _apply_dark_cyan_layout(fig, "Profile Similarity vs. Geographic Separation")

    fig = px.scatter(
        plot_df,
        x="geo_distance_km",
        y="similarity_score",
        color="zone_type",
        hover_name="cell_id",
        hover_data={
            "demand_score": True,
            "geo_distance_km": ":.3f",
            "similarity_score": ":.4f",
            "zone_type": True,
        },
        color_discrete_sequence=[CYAN, TEAL, AMBER, "#a78bfa", "#38bdf8", CORAL],
        labels={
            "geo_distance_km": "Geographical Haversine Distance from Reference (km)",
            "similarity_score": f"{method_label} Score",
            "zone_type": "Zone Type",
        },
    )
    fig.update_traces(marker={"size": 9, "line": {"width": 1, "color": "#030712"}})
    return _apply_dark_cyan_layout(
        fig,
        f"Profile {method_label} vs. Geographic Distance from {reference_id}",
        height=400,
    )


def pearson_feature_pair_scatter(
    feature_comparison_df: pd.DataFrame,
    cell_a_id: str,
    cell_b_id: str,
    correlation_r: float | None,
    use_standardized: bool = False,
) -> go.Figure:
    """
    Scatter plot of paired demand-profile feature values between two cells.

    Each point represents one selected demand indicator (not a geographical observation).
    """
    col_a = "cell_a_analysis_val" if use_standardized else "cell_a_raw"
    col_b = "cell_b_analysis_val" if use_standardized else "cell_b_raw"

    x_vals = pd.to_numeric(feature_comparison_df[col_a], errors="coerce").to_numpy(dtype=float)
    y_vals = pd.to_numeric(feature_comparison_df[col_b], errors="coerce").to_numpy(dtype=float)
    valid_mask = np.isfinite(x_vals) & np.isfinite(y_vals)

    fig = go.Figure()
    if np.any(valid_mask):
        xv = x_vals[valid_mask]
        yv = y_vals[valid_mask]
        labels = feature_comparison_df["feature_label"].iloc[valid_mask].tolist()

        fig.add_trace(
            go.Scatter(
                x=xv,
                y=yv,
                mode="markers",
                text=labels,
                marker={"size": 11, "color": CYAN, "line": {"width": 1.5, "color": "#ffffff"}},
                name="Feature Pairs",
                hovertemplate=(
                    "<b>%{text}</b><br>"
                    f"{cell_a_id}: %{{x:.3f}}<br>"
                    f"{cell_b_id}: %{{y:.3f}}<extra></extra>"
                ),
            )
        )

        # Add linear trend reference line when x has variation
        if len(xv) >= 2 and np.std(xv) > 0:
            slope, intercept = np.polyfit(xv, yv, 1)
            xs_line = np.linspace(float(np.min(xv)), float(np.max(xv)), 20)
            fig.add_trace(
                go.Scatter(
                    x=xs_line,
                    y=slope * xs_line + intercept,
                    mode="lines",
                    line={"color": AMBER, "dash": "dash", "width": 2},
                    name="Linear Fit",
                )
            )

    r_txt = f"r = {correlation_r:.4f}" if correlation_r is not None else "r = N/A"
    fig.update_xaxes(title_text=f"{cell_a_id} Values")
    fig.update_yaxes(title_text=f"{cell_b_id} Values")
    fig = _apply_dark_cyan_layout(
        fig,
        f"Feature-Pair Scatter ({r_txt})",
        height=450,
    )
    fig.update_layout(margin={"l": 68, "r": 20, "t": 102, "b": 64})
    return fig
