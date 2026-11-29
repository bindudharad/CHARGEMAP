"""Reproducible K-Means clustering, K-selection diagnostics, and PCA projection."""

from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Any

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.metrics import silhouette_score

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.clustering.clustering_preprocessing import PreparedClusteringData


@dataclass
class KMeansResult:
    """Structured result from a K-Means clustering run."""

    algorithm: str
    k: int
    labels: np.ndarray
    cluster_sizes: dict[int, int]
    centroids_transformed: np.ndarray
    centroids_original_df: pd.DataFrame
    distances_to_centroid: np.ndarray
    inertia: float
    n_iter: int
    converged: bool
    runtime_sec: float
    parameters: dict[str, Any] = field(default_factory=dict)


def run_kmeans(
    prepared: PreparedClusteringData,
    k: int = 4,
    random_seed: int = 42,
    n_init: int = 20,
    max_iter: int = 300,
    tol: float = 1e-4,
) -> KMeansResult:
    """
    Partition prepared observations into K clusters by minimizing within-cluster squared Euclidean distance.
    """
    X = prepared.X_transformed
    n_samples = int(X.shape[0])
    k_int = int(k)

    if k_int < 2:
        raise AnalysisValidationError(f"K-Means requires K >= 2 (received K = {k_int}).")
    if k_int > n_samples:
        raise AnalysisValidationError(
            f"K ({k_int}) cannot exceed the number of eligible grid cells ({n_samples})."
        )
    if int(n_init) < 1:
        raise AnalysisValidationError(f"n_init must be >= 1 (received {n_init}).")
    if int(max_iter) < 1:
        raise AnalysisValidationError(f"max_iter must be >= 1 (received {max_iter}).")

    n_distinct = int(len(np.unique(np.round(X, 10), axis=0)))
    if n_distinct < k_int:
        raise AnalysisValidationError(
            f"Only {n_distinct} distinct feature vectors exist among {n_samples} cells; "
            f"cannot form K = {k_int} distinct clusters."
        )

    t0 = time.perf_counter()
    model = KMeans(
        n_clusters=k_int,
        init="k-means++",
        n_init=int(n_init),
        max_iter=int(max_iter),
        tol=float(tol),
        random_state=int(random_seed),
    )
    labels = model.fit_predict(X)
    runtime_sec = time.perf_counter() - t0

    centroids_trans = model.cluster_centers_
    dists = np.linalg.norm(X - centroids_trans[labels], axis=1)

    unique_labels = np.unique(labels)
    if len(unique_labels) < k_int:
        raise AnalysisValidationError(
            f"K-Means produced an empty cluster ({len(unique_labels)} non-empty out of {k_int})."
        )

    cluster_sizes = {int(c): int(np.sum(labels == c)) for c in range(k_int)}

    # Build original-scale cluster centroid summary
    gdf = prepared.eligible_gdf.copy()
    gdf["_cluster"] = labels
    orig_rows: list[dict[str, Any]] = []
    for cid in range(k_int):
        sub = gdf[gdf["_cluster"] == cid]
        rec: dict[str, Any] = {
            "cluster_id": cid,
            "size": int(len(sub)),
            "centroid_latitude": round(float(sub["latitude"].mean()), 6),
            "centroid_longitude": round(float(sub["longitude"].mean()), 6),
            "centroid_proj_x_m": round(float(sub["proj_x_m"].mean()), 2),
            "centroid_proj_y_m": round(float(sub["proj_y_m"].mean()), 2),
        }
        for col in prepared.feature_columns:
            if col not in ("proj_x_m", "proj_y_m") and col in sub.columns:
                rec[f"mean_{col}"] = round(float(sub[col].mean()), 2)
        orig_rows.append(rec)

    return KMeansResult(
        algorithm="K-Means",
        k=k_int,
        labels=labels.astype(int),
        cluster_sizes=cluster_sizes,
        centroids_transformed=centroids_trans,
        centroids_original_df=pd.DataFrame(orig_rows),
        distances_to_centroid=dists,
        inertia=float(model.inertia_),
        n_iter=int(model.n_iter_),
        converged=bool(model.n_iter_ < int(max_iter)),
        runtime_sec=float(runtime_sec),
        parameters={
            "k": k_int,
            "random_seed": int(random_seed),
            "n_init": int(n_init),
            "max_iter": int(max_iter),
            "tol": float(tol),
            "init": "k-means++",
        },
    )


def run_kmeans_k_diagnostics(
    prepared: PreparedClusteringData,
    k_min: int = 2,
    k_max: int = 10,
    random_seed: int = 42,
    n_init: int = 10,
) -> pd.DataFrame:
    """
    Evaluate K-Means inertia (Elbow) and Silhouette Score across a range of K values.
    """
    X = prepared.X_transformed
    n_samples = int(X.shape[0])
    n_distinct = int(len(np.unique(np.round(X, 10), axis=0)))
    upper_k = min(int(k_max), n_distinct, n_samples - 1 if n_samples > 2 else n_samples)
    lower_k = max(2, int(k_min))

    if upper_k < lower_k:
        raise AnalysisValidationError(
            f"Not enough distinct observations ({n_distinct}) to evaluate K in [{lower_k}, {k_max}]."
        )

    rows: list[dict[str, Any]] = []
    for k_val in range(lower_k, upper_k + 1):
        res = run_kmeans(prepared, k=k_val, random_seed=random_seed, n_init=n_init, max_iter=300)
        sil: float | None = None
        n_labels = len(np.unique(res.labels))
        if 2 <= n_labels <= n_samples - 1:
            sil = round(float(silhouette_score(X, res.labels, metric="euclidean")), 4)
        rows.append(
            {
                "k": int(k_val),
                "inertia": round(float(res.inertia), 4),
                "silhouette_score": sil,
                "n_iter": int(res.n_iter),
            }
        )
    return pd.DataFrame(rows)


def compute_pca_projection(
    prepared: PreparedClusteringData,
    centroids_transformed: np.ndarray | None = None,
) -> dict[str, Any] | None:
    """
    Compute a 2D PCA visualization projection of the transformed feature space.

    Returns None when fewer than 2 features are present.
    """
    X = prepared.X_transformed
    if X.shape[1] < 2 or X.shape[0] < 3:
        return None
    pca = PCA(n_components=2, random_state=42)
    coords = pca.fit_transform(X)
    cent_2d = pca.transform(centroids_transformed) if centroids_transformed is not None else None
    return {
        "pc1": coords[:, 0],
        "pc2": coords[:, 1],
        "explained_variance_ratio": [float(v) for v in pca.explained_variance_ratio_],
        "total_variance_pct": round(float(np.sum(pca.explained_variance_ratio_) * 100.0), 2),
        "centroids_2d": cent_2d,
    }
