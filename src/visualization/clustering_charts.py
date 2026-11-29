"""Dark-cyan Plotly visualizations for ChargeMap Spatial Clustering Studio."""

from __future__ import annotations

from typing import Any, Sequence

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from src.analysis.clustering.dbscan_service import DBSCANResult
from src.analysis.feature_preprocessing import FEATURE_LABELS
from src.visualization.clustering_map import NOISE_COLOR, get_cluster_color
from src.visualization.distance_similarity_charts import (
    AMBER,
    CORAL,
    CYAN,
    INK_MUTED,
    INK_PRIMARY,
    TEAL,
    _apply_dark_cyan_layout,
)


def cluster_distribution_chart(summary_df: pd.DataFrame, algorithm_name: str) -> go.Figure:
    """Bar chart of grid cell count and percentage across clusters (noise separate)."""
    colors = [get_cluster_color(int(cid)) for cid in summary_df["cluster_id"]]
    fig = go.Figure(
        data=go.Bar(
            x=summary_df["cluster_label"],
            y=summary_df["cell_count"],
            text=[f"{int(n)} ({p:.1f}%)" for n, p in zip(summary_df["cell_count"], summary_df["pct_of_cells"])],
            textposition="outside",
            textfont={"color": INK_PRIMARY, "family": "monospace", "size": 11},
            marker={"color": colors, "line": {"color": "rgba(255,255,255,0.22)", "width": 1}},
            hovertemplate="<b>%{x}</b><br>Cells: %{y}<br>Share: %{text}<extra></extra>",
        )
    )
    max_y = int(summary_df["cell_count"].max()) if len(summary_df) else 10
    fig.update_yaxes(title_text="Grid Cell Count", range=[0, max(max_y * 1.25, 5)])
    fig.update_xaxes(title_text="Cluster Assignment")
    return _apply_dark_cyan_layout(fig, f"{algorithm_name} — Cluster Size Distribution", height=380)


def cluster_spatial_scatter(
    assignments_df: pd.DataFrame,
    algorithm_name: str,
    centroids_df: pd.DataFrame | None = None,
    medoids_df: pd.DataFrame | None = None,
) -> go.Figure:
    """Scatter plot in verified projected UTM coordinates (proj_x_m vs proj_y_m)."""
    fig = go.Figure()
    for cid in sorted([int(c) for c in assignments_df["cluster_id"].unique()]):
        sub = assignments_df[assignments_df["cluster_id"] == cid]
        lbl = "Noise (-1)" if cid == -1 else f"Cluster {cid}"
        fig.add_trace(
            go.Scatter(
                x=sub["proj_x_m"],
                y=sub["proj_y_m"],
                mode="markers",
                name=lbl,
                marker={
                    "size": 7 if cid == -1 else 8.5,
                    "color": get_cluster_color(cid),
                    "symbol": "x" if cid == -1 else "circle",
                    "line": {"width": 1, "color": "#030712"},
                },
                text=sub["cell_id"],
                hovertemplate=f"<b>%{{text}}</b> ({lbl})<br>Easting: %{{x:,.1f}} m<br>Northing: %{{y:,.1f}} m<extra></extra>",
            )
        )

    if centroids_df is not None and len(centroids_df) > 0:
        fig.add_trace(
            go.Scatter(
                x=centroids_df["centroid_proj_x_m"],
                y=centroids_df["centroid_proj_y_m"],
                mode="markers",
                name="Mathematical Centroids",
                marker={"size": 13, "symbol": "diamond", "color": "#ffffff", "line": {"width": 2, "color": CYAN}},
                text=[f"Centroid C{int(c)}" for c in centroids_df["cluster_id"]],
                hovertemplate="<b>%{text}</b><br>Easting: %{x:,.1f} m<br>Northing: %{y:,.1f} m<extra></extra>",
            )
        )

    if medoids_df is not None and len(medoids_df) > 0:
        fig.add_trace(
            go.Scatter(
                x=medoids_df["proj_x_m"],
                y=medoids_df["proj_y_m"],
                mode="markers",
                name="Observed Medoids",
                marker={"size": 14, "symbol": "circle-open", "color": "#ffffff", "line": {"width": 3, "color": "#ffffff"}},
                text=[f"Medoid {mid} (C{int(c)})" for mid, c in zip(medoids_df["medoid_cell_id"], medoids_df["cluster_id"])],
                hovertemplate="<b>%{text}</b><br>Easting: %{x:,.1f} m<br>Northing: %{y:,.1f} m<extra></extra>",
            )
        )

    fig.update_xaxes(title_text="Projected Easting (m, EPSG:32643)")
    fig.update_yaxes(title_text="Projected Northing (m, EPSG:32643)")
    return _apply_dark_cyan_layout(fig, f"{algorithm_name} — Projected UTM Coordinate Space", height=430)


def kmeans_elbow_chart(diag_df: pd.DataFrame, active_k: int) -> go.Figure:
    """Inertia (SSE) vs K Elbow diagnostic plot."""
    fig = go.Figure(
        data=go.Scatter(
            x=diag_df["k"],
            y=diag_df["inertia"],
            mode="lines+markers",
            line={"color": CYAN, "width": 2.5},
            marker={"size": [13 if int(k) == int(active_k) else 8 for k in diag_df["k"]], "color": AMBER},
            hovertemplate="K = %{x}<br>Inertia = %{y:,.2f}<extra></extra>",
        )
    )
    fig.update_xaxes(title_text="Number of Clusters (K)", dtick=1)
    fig.update_yaxes(title_text="Within-Cluster Inertia (SSE)")
    return _apply_dark_cyan_layout(fig, "K-Means Elbow Method (Heuristic Inertia vs. K)", height=360)


def kmeans_silhouette_chart(diag_df: pd.DataFrame, active_k: int) -> go.Figure:
    """Mean Silhouette Score comparison across candidate K values."""
    valid = diag_df[diag_df["silhouette_score"].notna()]
    colors = [AMBER if int(k) == int(active_k) else TEAL for k in valid["k"]]
    fig = go.Figure(
        data=go.Bar(
            x=valid["k"],
            y=valid["silhouette_score"],
            text=[f"{v:.3f}" for v in valid["silhouette_score"]],
            textposition="outside",
            textfont={"color": INK_PRIMARY, "family": "monospace"},
            marker={"color": colors},
            hovertemplate="K = %{x}<br>Mean Silhouette = %{y:.4f}<extra></extra>",
        )
    )
    fig.update_xaxes(title_text="Number of Clusters (K)", dtick=1)
    fig.update_yaxes(title_text="Mean Silhouette Score", range=[-0.1, 1.05])
    return _apply_dark_cyan_layout(fig, "Silhouette Score Across Candidate K Values", height=360)


def dbscan_k_distance_chart(kdist_df: pd.DataFrame, active_eps: float) -> go.Figure:
    """Sorted k-th nearest-neighbour distance curve for DBSCAN epsilon selection."""
    unit = str(kdist_df["unit"].iloc[0]) if len(kdist_df) else "units"
    k_used = int(kdist_df["k_used"].iloc[0]) if len(kdist_df) else 5
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=kdist_df["sorted_point_index"],
            y=kdist_df["kth_distance"],
            mode="lines",
            line={"color": CYAN, "width": 2.4},
            name=f"{k_used}-NN Distance",
            hovertemplate=f"Point Rank: %{{x}}<br>Distance: %{{y:.4f}} {unit}<extra></extra>",
        )
    )
    fig.add_hline(
        y=float(active_eps),
        line_dash="dash",
        line_color=AMBER,
        annotation_text=f"Selected eps = {active_eps} {unit}",
        annotation_font_color=AMBER,
    )
    fig.update_xaxes(title_text="Observations Sorted by Distance")
    fig.update_yaxes(title_text=f"{k_used}-NN Distance ({unit})")
    return _apply_dark_cyan_layout(fig, f"DBSCAN {k_used}-Distance Diagnostic Curve", height=370)


def dbscan_noise_breakdown_chart(db_res: DBSCANResult) -> go.Figure:
    """Breakdown of Core, Border, and Noise (-1) observations in DBSCAN."""
    counts = pd.Series(db_res.point_roles).value_counts().reindex(["Core", "Border", "Noise"], fill_value=0)
    fig = go.Figure(
        data=go.Bar(
            x=counts.index.tolist(),
            y=counts.values.tolist(),
            text=counts.values.tolist(),
            textposition="outside",
            textfont={"color": INK_PRIMARY, "family": "monospace"},
            marker={"color": [CYAN, TEAL, CORAL]},
        )
    )
    fig.update_xaxes(title_text="DBSCAN Point Classification")
    fig.update_yaxes(title_text="Grid Cell Count", range=[0, max(int(counts.max()) * 1.25, 5)])
    return _apply_dark_cyan_layout(fig, "DBSCAN Core vs. Border vs. Noise Breakdown", height=370)


def kmedoids_objective_chart(diag_df: pd.DataFrame, active_k: int) -> go.Figure:
    """PAM K-Medoids total medoid distance objective vs K."""
    fig = go.Figure(
        data=go.Scatter(
            x=diag_df["k"],
            y=diag_df["objective_cost"],
            mode="lines+markers",
            line={"color": TEAL, "width": 2.5},
            marker={"size": [13 if int(k) == int(active_k) else 8 for k in diag_df["k"]], "color": AMBER},
            hovertemplate="K = %{x}<br>Medoid Objective = %{y:,.2f}<extra></extra>",
        )
    )
    fig.update_xaxes(title_text="Number of Clusters (K)", dtick=1)
    fig.update_yaxes(title_text="Total Distance to Medoids (J)")
    return _apply_dark_cyan_layout(fig, "K-Medoids Objective Cost Across Candidate K", height=360)


def cluster_profile_heatmap(
    summary_df: pd.DataFrame,
    feature_cols: Sequence[str],
    algorithm_name: str,
) -> go.Figure:
    """Heatmap of original-scale mean demand indicator values per cluster."""
    valid_rows = summary_df[summary_df["cluster_id"] != -1].copy()
    if len(valid_rows) == 0:
        fig = go.Figure()
        return _apply_dark_cyan_layout(fig, "Cluster Demand Profile Heatmap (No Non-Noise Clusters)")

    mean_cols = [f"mean_{c}" for c in feature_cols if f"mean_{c}" in valid_rows.columns]
    if not mean_cols:
        fig = go.Figure()
        return _apply_dark_cyan_layout(fig, "Cluster Demand Profile Heatmap")

    z = valid_rows[mean_cols].to_numpy(dtype=float)
    x_labels = [FEATURE_LABELS.get(c.replace("mean_", ""), c.replace("mean_", "")) for c in mean_cols]
    y_labels = valid_rows["cluster_label"].tolist()
    text_vals = np.vectorize(lambda v: f"{v:.1f}")(z)

    fig = go.Figure(
        data=go.Heatmap(
            z=z,
            x=x_labels,
            y=y_labels,
            colorscale=[
                [0.0, "#0b131d"],
                [0.35, "#0f766e"],
                [0.70, "#0284c7"],
                [1.0, "#00e5ff"],
            ],
            text=text_vals,
            texttemplate="%{text}",
            textfont={"size": 11, "color": INK_PRIMARY},
            colorbar={"title": {"text": "Mean (0–100)", "font": {"color": INK_PRIMARY}}},
            hovertemplate="<b>%{y}</b><br>%{x}: %{z:.2f}<extra></extra>",
        )
    )
    fig.update_xaxes(title_text="Original-Scale Demand Indicators", tickangle=-22)
    fig.update_yaxes(title_text=None, autorange="reversed")
    return _apply_dark_cyan_layout(fig, f"{algorithm_name} — Cluster Mean Profile (Original 0–100 Scale)", height=390)


def pca_projection_scatter(
    pca_bundle: dict[str, Any],
    labels: np.ndarray,
    cell_ids: list[str],
    algorithm_name: str,
) -> go.Figure:
    """2D PCA visualization projection of high-dimensional demand clusters."""
    pc1 = pca_bundle["pc1"]
    pc2 = pca_bundle["pc2"]
    ev = pca_bundle["explained_variance_ratio"]
    fig = go.Figure()
    for cid in sorted([int(c) for c in np.unique(labels)]):
        mask = labels == cid
        lbl = "Noise (-1)" if cid == -1 else f"Cluster {cid}"
        fig.add_trace(
            go.Scatter(
                x=pc1[mask],
                y=pc2[mask],
                mode="markers",
                name=lbl,
                marker={"size": 8, "color": get_cluster_color(cid), "line": {"width": 1, "color": "#030712"}},
                text=[cell_ids[i] for i in np.where(mask)[0]],
                hovertemplate=f"<b>%{{text}}</b> ({lbl})<br>PC1: %{{x:.2f}}<br>PC2: %{{y:.2f}}<extra></extra>",
            )
        )
    if pca_bundle.get("centroids_2d") is not None:
        c2d = pca_bundle["centroids_2d"]
        fig.add_trace(
            go.Scatter(
                x=c2d[:, 0],
                y=c2d[:, 1],
                mode="markers",
                name="Projected Centroids",
                marker={"size": 13, "symbol": "diamond", "color": "#ffffff", "line": {"width": 2, "color": CYAN}},
            )
        )
    fig.update_xaxes(title_text=f"Principal Component 1 ({ev[0]*100:.1f}% var)")
    fig.update_yaxes(title_text=f"Principal Component 2 ({ev[1]*100:.1f}% var)")
    return _apply_dark_cyan_layout(
        fig,
        f"{algorithm_name} — 2D PCA Visualization Projection ({pca_bundle['total_variance_pct']:.1f}% Variance)",
        height=420,
    )


def cross_algorithm_overlap_heatmap(crosstab_df: pd.DataFrame, title: str) -> go.Figure:
    """Contingency overlap matrix heatmap comparing arbitrary cluster labels across two algorithms."""
    z = crosstab_df.to_numpy(dtype=int)
    fig = go.Figure(
        data=go.Heatmap(
            z=z,
            x=[f"Col {c}" for c in crosstab_df.columns],
            y=[f"Row {r}" for r in crosstab_df.index],
            colorscale=[[0.0, "#0b131d"], [0.5, "#0f766e"], [1.0, "#00e5ff"]],
            text=z.astype(str),
            texttemplate="%{text}",
            textfont={"size": 11, "color": INK_PRIMARY},
            colorbar={"title": {"text": "Cell Count", "font": {"color": INK_PRIMARY}}},
            hovertemplate="%{y} vs %{x}<br>Shared Cells: %{z}<extra></extra>",
        )
    )
    fig.update_xaxes(title_text=str(crosstab_df.columns.name or "Algorithm B"))
    fig.update_yaxes(title_text=str(crosstab_df.index.name or "Algorithm A"), autorange="reversed")
    return _apply_dark_cyan_layout(fig, title, height=360)


def educational_medoid_vs_centroid_chart() -> go.Figure:
    """
    Illustrative synthetic 2D toy example showing why K-Means centroids shift between points
    while K-Medoids representatives remain on actual observed data points.
    """
    pts_x = [2.0, 2.5, 3.0, 2.2, 8.5]  # 8.5 is an illustrative outlier
    pts_y = [2.0, 2.8, 2.2, 3.1, 7.5]
    centroid_x, centroid_y = float(np.mean(pts_x)), float(np.mean(pts_y))
    medoid_x, medoid_y = 2.5, 2.8

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=pts_x[:-1],
            y=pts_y[:-1],
            mode="markers",
            name="Illustrative Core Points",
            marker={"size": 10, "color": CYAN},
        )
    )
    fig.add_trace(
        go.Scatter(
            x=[pts_x[-1]],
            y=[pts_y[-1]],
            mode="markers",
            name="Illustrative Outlier",
            marker={"size": 11, "color": CORAL, "symbol": "x"},
        )
    )
    fig.add_trace(
        go.Scatter(
            x=[centroid_x],
            y=[centroid_y],
            mode="markers",
            name="K-Means Centroid (Not an Observed Point)",
            marker={"size": 14, "symbol": "diamond", "color": AMBER, "line": {"width": 2, "color": "#ffffff"}},
        )
    )
    fig.add_trace(
        go.Scatter(
            x=[medoid_x],
            y=[medoid_y],
            mode="markers",
            name="K-Medoids Medoid (Actual Observed Point)",
            marker={"size": 16, "symbol": "circle-open", "color": "#ffffff", "line": {"width": 3, "color": TEAL}},
        )
    )
    fig.update_xaxes(title_text="Illustrative X (Educational Only)")
    fig.update_yaxes(title_text="Illustrative Y (Educational Only)")
    return _apply_dark_cyan_layout(
        fig,
        "Illustrative Educational Example (Not Tumakuru Data): Centroid vs. Medoid",
        height=370,
    )
