"""Side-by-side comparison of K-Means, DBSCAN, and PAM K-Medoids on a shared data snapshot."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import adjusted_rand_score

from src.analysis.clustering.cluster_interpretation import summarize_and_interpret_clusters
from src.analysis.clustering.clustering_metrics import (
    ClusterEvaluationReport,
    build_evaluation_comparison_table,
    evaluate_clustering_metrics,
)
from src.analysis.clustering.clustering_preprocessing import PreparedClusteringData
from src.analysis.clustering.dbscan_service import DBSCANResult, run_dbscan
from src.analysis.clustering.kmeans_service import KMeansResult, run_kmeans
from src.analysis.clustering.kmedoids_service import KMedoidsResult, run_kmedoids


@dataclass
class ComparisonBundle:
    """Unified comparison results across K-Means, DBSCAN, and PAM K-Medoids."""

    kmeans_result: KMeansResult
    dbscan_result: DBSCANResult
    kmedoids_result: KMedoidsResult
    kmeans_eval: ClusterEvaluationReport
    dbscan_eval: ClusterEvaluationReport
    kmedoids_eval: ClusterEvaluationReport
    comparison_table_df: pd.DataFrame
    ari_matrix_df: pd.DataFrame
    kmeans_vs_kmedoids_crosstab: pd.DataFrame
    kmeans_vs_dbscan_crosstab: pd.DataFrame
    interpretations: list[str]
    kmeans_summary: dict[str, Any]
    dbscan_summary: dict[str, Any]
    kmedoids_summary: dict[str, Any]


def run_algorithm_comparison(
    prepared: PreparedClusteringData,
    kmeans_k: int = 4,
    dbscan_eps: float = 1.5,
    dbscan_min_samples: int = 5,
    dbscan_metric: str = "euclidean",
    kmedoids_k: int = 4,
    kmedoids_metric: str = "euclidean",
    kmedoids_init: str = "build",
    random_seed: int = 42,
) -> ComparisonBundle:
    """
    Execute K-Means, DBSCAN, and PAM K-Medoids on the exact same PreparedClusteringData snapshot.
    """
    km_res = run_kmeans(prepared, k=kmeans_k, random_seed=random_seed, n_init=20, max_iter=300)
    db_res = run_dbscan(prepared, eps=dbscan_eps, min_samples=dbscan_min_samples, metric=dbscan_metric)
    kmed_res = run_kmedoids(
        prepared,
        k=kmedoids_k,
        metric=kmedoids_metric,
        init_method=kmedoids_init,
        random_seed=random_seed,
    )

    km_eval = evaluate_clustering_metrics(
        prepared,
        km_res.labels,
        algorithm_name="K-Means",
        distance_metric="euclidean",
        is_dbscan=False,
        objective_label="Inertia (SSE)",
        objective_value=km_res.inertia,
    )
    db_eval = evaluate_clustering_metrics(
        prepared,
        db_res.labels,
        algorithm_name="DBSCAN",
        distance_metric=db_res.metric,
        is_dbscan=True,
        objective_label="Not applicable",
        objective_value=None,
    )
    kmed_eval = evaluate_clustering_metrics(
        prepared,
        kmed_res.labels,
        algorithm_name="K-Medoids (PAM)",
        distance_metric=kmed_res.metric,
        is_dbscan=False,
        objective_label=f"Medoid Cost ({kmed_res.metric})",
        objective_value=kmed_res.objective_cost,
    )

    comp_table = build_evaluation_comparison_table([km_eval, db_eval, kmed_eval])

    # Pairwise Adjusted Rand Index (label-permutation invariant agreement)
    algo_labels = {
        "K-Means": km_res.labels,
        "DBSCAN": db_res.labels,
        "K-Medoids (PAM)": kmed_res.labels,
    }
    names = list(algo_labels.keys())
    ari_mat = np.ones((3, 3), dtype=float)
    for i in range(3):
        for j in range(i + 1, 3):
            ari = float(adjusted_rand_score(algo_labels[names[i]], algo_labels[names[j]]))
            ari_mat[i, j] = round(ari, 4)
            ari_mat[j, i] = round(ari, 4)
    ari_df = pd.DataFrame(ari_mat, index=names, columns=names)

    ct_km_kmed = pd.crosstab(
        pd.Series(km_res.labels, name="K-Means Cluster"),
        pd.Series(kmed_res.labels, name="K-Medoids Cluster"),
    )
    ct_km_db = pd.crosstab(
        pd.Series(km_res.labels, name="K-Means Cluster"),
        pd.Series(db_res.labels, name="DBSCAN Label (-1=Noise)"),
    )

    km_sum = summarize_and_interpret_clusters(prepared, km_res.labels, "K-Means")
    db_sum = summarize_and_interpret_clusters(prepared, db_res.labels, "DBSCAN")
    kmed_sum = summarize_and_interpret_clusters(
        prepared, kmed_res.labels, "K-Medoids (PAM)", medoid_cell_ids=kmed_res.medoid_cell_ids
    )

    # Transparent rule-based comparison narratives grounded in actual results
    db_desc = (
        f"DBSCAN identified {db_res.n_clusters} dense cluster(s) and flagged "
        f"{db_res.n_noise} observation(s) ({db_res.noise_pct:.1f}%) as noise (-1) using "
        f"eps={db_res.eps_input} ({db_res.eps_unit}) and min_samples={db_res.min_samples}."
    )
    interp = [
        (
            f"K-Means partitioned all {len(prepared.cell_ids)} eligible cells into {km_res.k} groups "
            f"(inertia = {km_res.inertia:,.2f}) by minimizing within-cluster squared Euclidean distances to mathematical centroids."
        ),
        db_desc,
        (
            f"K-Medoids (PAM, {kmed_res.metric}) formed {kmed_res.k} clusters (objective = {kmed_res.objective_cost:,.2f}) "
            f"anchored on actual observed grid cells as medoids: {', '.join(kmed_res.medoid_cell_ids)}."
        ),
        (
            f"Partition agreement (Adjusted Rand Index): K-Means vs K-Medoids = {ari_df.loc['K-Means', 'K-Medoids (PAM)']:.3f}; "
            f"K-Means vs DBSCAN = {ari_df.loc['K-Means', 'DBSCAN']:.3f}. "
            "Cluster IDs across algorithms are arbitrary labels and must not be equated directly."
        ),
    ]

    return ComparisonBundle(
        kmeans_result=km_res,
        dbscan_result=db_res,
        kmedoids_result=kmed_res,
        kmeans_eval=km_eval,
        dbscan_eval=db_eval,
        kmedoids_eval=kmed_eval,
        comparison_table_df=comp_table,
        ari_matrix_df=ari_df,
        kmeans_vs_kmedoids_crosstab=ct_km_kmed,
        kmeans_vs_dbscan_crosstab=ct_km_db,
        interpretations=interp,
        kmeans_summary=km_sum,
        dbscan_summary=db_sum,
        kmedoids_summary=kmed_sum,
    )
