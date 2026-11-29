"""Cluster quality and internal validation metrics with strict validity & DBSCAN noise guards."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import (
    calinski_harabasz_score,
    davies_bouldin_score,
    silhouette_samples,
    silhouette_score,
)

from src.analysis.clustering.clustering_preprocessing import PreparedClusteringData


@dataclass
class ClusterEvaluationReport:
    """Internal cluster validity metrics and algorithm-specific objective summary."""

    algorithm: str
    n_clusters: int
    total_samples: int
    evaluated_samples: int
    excluded_noise_count: int
    silhouette_score: float | None
    davies_bouldin_index: float | None
    calinski_harabasz_index: float | None
    per_sample_silhouette: np.ndarray | None
    objective_label: str
    objective_value: float | None
    metrics_valid: bool
    unavailable_reason: str | None = None
    cluster_size_min: int = 0
    cluster_size_max: int = 0
    cluster_size_balance_ratio: float | None = None
    notes: list[str] = field(default_factory=list)


def evaluate_clustering_metrics(
    prepared: PreparedClusteringData,
    labels: np.ndarray,
    algorithm_name: str,
    distance_metric: str = "euclidean",
    is_dbscan: bool = False,
    objective_label: str = "Not applicable",
    objective_value: float | None = None,
) -> ClusterEvaluationReport:
    """
    Compute Silhouette, Davies-Bouldin, and Calinski-Harabasz when mathematically valid.

    For DBSCAN, noise (-1) is excluded from cluster evaluation and explicitly reported.
    Invalid partitions (<= 1 cluster or singleton-only clusters) yield None, never 0.0.
    """
    lbl_arr = np.asarray(labels, dtype=int)
    n_total = int(len(lbl_arr))

    if is_dbscan:
        eval_mask = lbl_arr != -1
        excluded_noise = int(np.sum(~eval_mask))
    else:
        eval_mask = np.ones(n_total, dtype=bool)
        excluded_noise = 0

    eval_labels = lbl_arr[eval_mask]
    n_eval = int(len(eval_labels))
    unique_clusters = sorted([int(c) for c in np.unique(eval_labels) if c != -1])
    n_clusters = len(unique_clusters)

    sizes = [int(np.sum(eval_labels == c)) for c in unique_clusters]
    size_min = min(sizes) if sizes else 0
    size_max = max(sizes) if sizes else 0
    balance = round(float(size_min / size_max), 4) if size_max > 0 else None

    X_eval = (
        prepared.coords_radians[eval_mask]
        if (is_dbscan and distance_metric == "haversine")
        else prepared.X_transformed[eval_mask]
    )

    sil_val: float | None = None
    db_val: float | None = None
    ch_val: float | None = None
    per_sample_sil: np.ndarray | None = None
    reason: str | None = None
    notes: list[str] = []

    if n_clusters < 2:
        reason = (
            f"Internal validity metrics require at least 2 distinct clusters "
            f"(found {n_clusters} cluster(s) across {n_eval} evaluated samples)."
        )
    elif n_clusters >= n_eval:
        reason = (
            f"Internal validity metrics are undefined when every evaluated sample ({n_eval}) "
            f"is in its own singleton cluster ({n_clusters})."
        )
    else:
        sk_metric = "haversine" if (is_dbscan and distance_metric == "haversine") else (
            "manhattan" if distance_metric == "manhattan" else "euclidean"
        )
        try:
            sil_val = round(float(silhouette_score(X_eval, eval_labels, metric=sk_metric)), 4)
            sample_sils = silhouette_samples(X_eval, eval_labels, metric=sk_metric)
            per_sample_sil = np.full(n_total, np.nan, dtype=float)
            per_sample_sil[eval_mask] = sample_sils
        except Exception as exc:
            notes.append(f"Silhouette unavailable: {exc}")

        # Davies-Bouldin and Calinski-Harabasz use Euclidean feature-space dispersion
        X_disp = prepared.X_transformed[eval_mask]
        try:
            db_val = round(float(davies_bouldin_score(X_disp, eval_labels)), 4)
        except Exception as exc:
            notes.append(f"Davies-Bouldin unavailable: {exc}")

        try:
            ch_val = round(float(calinski_harabasz_score(X_disp, eval_labels)), 2)
        except Exception as exc:
            notes.append(f"Calinski-Harabasz unavailable: {exc}")

    if is_dbscan:
        notes.append(
            f"Evaluated on {n_eval} non-noise observations ({excluded_noise} noise points excluded)."
        )

    return ClusterEvaluationReport(
        algorithm=algorithm_name,
        n_clusters=n_clusters,
        total_samples=n_total,
        evaluated_samples=n_eval,
        excluded_noise_count=excluded_noise,
        silhouette_score=sil_val,
        davies_bouldin_index=db_val,
        calinski_harabasz_index=ch_val,
        per_sample_silhouette=per_sample_sil,
        objective_label=objective_label,
        objective_value=round(float(objective_value), 4) if objective_value is not None else None,
        metrics_valid=(sil_val is not None),
        unavailable_reason=reason,
        cluster_size_min=size_min,
        cluster_size_max=size_max,
        cluster_size_balance_ratio=balance,
        notes=notes,
    )


def build_evaluation_comparison_table(reports: list[ClusterEvaluationReport]) -> pd.DataFrame:
    """Format side-by-side metric rows across K-Means, DBSCAN, and K-Medoids."""
    rows: list[dict[str, Any]] = []
    for rep in reports:
        is_dbscan = "DBSCAN" in rep.algorithm.upper()
        rows.append(
            {
                "Algorithm": rep.algorithm,
                "Clusters": rep.n_clusters,
                "Noise Points": str(rep.excluded_noise_count) if is_dbscan else "Not applicable",
                "Min Cluster Size": rep.cluster_size_min,
                "Max Cluster Size": rep.cluster_size_max,
                "Size Balance (Min/Max)": f"{rep.cluster_size_balance_ratio:.3f}" if rep.cluster_size_balance_ratio is not None else "Unavailable",
                "Silhouette Score": f"{rep.silhouette_score:.4f}" if rep.silhouette_score is not None else "Unavailable",
                "Davies-Bouldin Index": f"{rep.davies_bouldin_index:.4f}" if rep.davies_bouldin_index is not None else "Unavailable",
                "Calinski-Harabasz Index": f"{rep.calinski_harabasz_index:.2f}" if rep.calinski_harabasz_index is not None else "Unavailable",
                "Objective Metric": rep.objective_label,
                "Objective Value": f"{rep.objective_value:,.4f}" if rep.objective_value is not None else "Not applicable",
            }
        )
    return pd.DataFrame(rows)
