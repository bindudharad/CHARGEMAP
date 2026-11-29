"""Genuine PAM (Partitioning Around Medoids) K-Medoids clustering engine."""

from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Any

import numpy as np
import pandas as pd
from scipy.spatial.distance import cdist
from sklearn.metrics import silhouette_score

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.clustering.clustering_preprocessing import PreparedClusteringData

DEFAULT_MAX_MEDOID_SAMPLES = 1500
SUPPORTED_MEDOID_METRICS = ("euclidean", "manhattan")
SUPPORTED_MEDOID_INITS = ("build", "random")


@dataclass
class KMedoidsResult:
    """Structured result from a PAM K-Medoids clustering run."""

    algorithm: str
    k: int
    labels: np.ndarray
    cluster_sizes: dict[int, int]
    medoid_indices: np.ndarray
    medoid_cell_ids: list[str]
    medoids_df: pd.DataFrame
    distances_to_medoid: np.ndarray
    objective_cost: float
    metric: str
    init_method: str
    n_iter: int
    converged: bool
    estimated_matrix_mb: float
    runtime_sec: float
    parameters: dict[str, Any] = field(default_factory=dict)


def estimate_pairwise_matrix_mb(n_samples: int) -> float:
    """Estimate O(n^2) float64 pairwise distance matrix memory in megabytes."""
    return float((n_samples * n_samples * 8) / 1_000_000.0)


def compute_pairwise_distance_matrix(
    X: np.ndarray,
    metric: str = "euclidean",
    max_samples: int = DEFAULT_MAX_MEDOID_SAMPLES,
) -> np.ndarray:
    """
    Compute exact pairwise distance matrix with O(n^2) memory guard and metric validation.
    """
    n_samples = int(X.shape[0])
    if n_samples > max_samples:
        est_mb = estimate_pairwise_matrix_mb(n_samples)
        raise AnalysisValidationError(
            f"Sample count ({n_samples}) exceeds K-Medoids pairwise matrix cap ({max_samples}, "
            f"estimated {est_mb:.1f} MB). Filter or sample the dataset explicitly."
        )
    metric_key = metric.strip().lower()
    if metric_key not in SUPPORTED_MEDOID_METRICS:
        raise AnalysisValidationError(
            f"Unsupported K-Medoids distance metric '{metric}'. Choose from {SUPPORTED_MEDOID_METRICS}."
        )
    scipy_metric = "cityblock" if metric_key == "manhattan" else "euclidean"
    D = cdist(X, X, metric=scipy_metric)
    if not np.all(np.isfinite(D)):
        raise AnalysisValidationError("Pairwise distance matrix contains non-finite values.")
    return D


def _pam_build_init(D: np.ndarray, k: int) -> np.ndarray:
    """Kaufman & Rousseeuw greedy PAM BUILD initialization."""
    n = D.shape[0]
    first = int(np.argmin(np.sum(D, axis=1)))
    medoids = [first]
    nearest_dist = D[:, first].copy()

    while len(medoids) < k:
        best_gain = -1.0
        best_cand = -1
        medoid_set = set(medoids)
        for cand in range(n):
            if cand in medoid_set:
                continue
            # Total reduction in assignment cost if cand becomes a medoid
            gain = float(np.sum(np.maximum(0.0, nearest_dist - D[:, cand])))
            if gain > best_gain:
                best_gain = gain
                best_cand = cand
        if best_cand == -1:
            # Fallback if remaining points are all identical
            for cand in range(n):
                if cand not in medoid_set:
                    best_cand = cand
                    break
        medoids.append(best_cand)
        nearest_dist = np.minimum(nearest_dist, D[:, best_cand])

    return np.asarray(medoids, dtype=int)


def _pam_random_init(D: np.ndarray, k: int, seed: int) -> np.ndarray:
    """Reproducible random initialization preferring distinct points when available."""
    n = D.shape[0]
    rng = np.random.default_rng(int(seed))
    return rng.choice(n, size=k, replace=False).astype(int)


def _assign_to_medoids(D: np.ndarray, medoids: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """Assign each observation to its closest medoid index in [0..K-1]."""
    D_med = D[:, medoids]
    labels = np.argmin(D_med, axis=1).astype(int)
    min_dists = D_med[np.arange(D.shape[0]), labels]
    total_cost = float(np.sum(min_dists))
    return labels, min_dists, total_cost


def run_kmedoids(
    prepared: PreparedClusteringData,
    k: int = 4,
    metric: str = "euclidean",
    init_method: str = "build",
    random_seed: int = 42,
    max_iter: int = 100,
    max_samples: int = DEFAULT_MAX_MEDOID_SAMPLES,
    precomputed_D: np.ndarray | None = None,
) -> KMedoidsResult:
    """
    Execute genuine PAM (Partitioning Around Medoids) clustering.

    Every cluster representative (medoid) is an actual observed grid cell from the dataset.
    Minimizes J = sum_k sum_{x_i in C_k} d(x_i, m_k).
    """
    X = prepared.X_transformed
    n_samples = int(X.shape[0])
    k_int = int(k)
    init_key = init_method.strip().lower()
    metric_key = metric.strip().lower()

    if k_int < 2:
        raise AnalysisValidationError(f"K-Medoids requires K >= 2 (received K = {k_int}).")
    if k_int > n_samples:
        raise AnalysisValidationError(
            f"K ({k_int}) cannot exceed eligible observations ({n_samples})."
        )
    if init_key not in SUPPORTED_MEDOID_INITS:
        raise AnalysisValidationError(
            f"Unsupported initialization '{init_method}'. Choose from {SUPPORTED_MEDOID_INITS}."
        )
    if int(max_iter) < 1:
        raise AnalysisValidationError(f"max_iter must be >= 1 (received {max_iter}).")

    n_distinct = int(len(np.unique(np.round(X, 10), axis=0)))
    if n_distinct < k_int:
        raise AnalysisValidationError(
            f"Only {n_distinct} distinct feature vectors exist; cannot select {k_int} distinct medoids."
        )

    t0 = time.perf_counter()
    est_mb = estimate_pairwise_matrix_mb(n_samples)
    D = (
        precomputed_D
        if precomputed_D is not None
        else compute_pairwise_distance_matrix(X, metric=metric_key, max_samples=max_samples)
    )

    medoids = _pam_build_init(D, k_int) if init_key == "build" else _pam_random_init(D, k_int, random_seed)
    labels, min_dists, best_cost = _assign_to_medoids(D, medoids)

    converged = False
    n_iter = 0
    for it in range(1, int(max_iter) + 1):
        n_iter = it
        improved = False
        best_swap: tuple[int, int] | None = None
        best_swap_cost = best_cost

        medoid_set = set(map(int, medoids))
        D_med = D[:, medoids]
        # Second-smallest medoid distance per point makes swap evaluation exact & fast
        sorted_med_dists = np.partition(D_med, 1, axis=1)
        second_best = sorted_med_dists[:, 1]

        for m_pos in range(k_int):
            is_assigned_here = labels == m_pos
            other_best = np.where(is_assigned_here, second_best, min_dists)

            # Evaluate every non-medoid candidate h in a vectorized pass
            non_medoids = np.array([idx for idx in range(n_samples) if idx not in medoid_set], dtype=int)
            if len(non_medoids) == 0:
                continue
            cand_costs = np.sum(np.minimum(other_best[:, None], D[:, non_medoids]), axis=0)
            best_local_idx = int(np.argmin(cand_costs))
            cand_cost = float(cand_costs[best_local_idx])
            if cand_cost + 1e-10 < best_swap_cost:
                best_swap_cost = cand_cost
                best_swap = (m_pos, int(non_medoids[best_local_idx]))

        if best_swap is not None:
            m_pos, new_med = best_swap
            medoids[m_pos] = new_med
            labels, min_dists, best_cost = _assign_to_medoids(D, medoids)
            improved = True

        if not improved:
            converged = True
            break

    runtime_sec = time.perf_counter() - t0
    cluster_sizes = {c: int(np.sum(labels == c)) for c in range(k_int)}
    medoid_cell_ids = [prepared.cell_ids[int(m_idx)] for m_idx in medoids]

    gdf = prepared.eligible_gdf
    med_rows: list[dict[str, Any]] = []
    for c_idx, m_idx in enumerate(medoids):
        row = gdf.iloc[int(m_idx)]
        rec: dict[str, Any] = {
            "cluster_id": int(c_idx),
            "medoid_cell_id": str(row["cell_id"]),
            "cluster_size": cluster_sizes[c_idx],
            "latitude": round(float(row["latitude"]), 6),
            "longitude": round(float(row["longitude"]), 6),
            "proj_x_m": round(float(row["proj_x_m"]), 2),
            "proj_y_m": round(float(row["proj_y_m"]), 2),
        }
        for col in prepared.feature_columns:
            if col not in ("proj_x_m", "proj_y_m") and col in gdf.columns:
                rec[col] = round(float(row[col]), 2)
        med_rows.append(rec)

    return KMedoidsResult(
        algorithm="K-Medoids (PAM)",
        k=k_int,
        labels=labels,
        cluster_sizes=cluster_sizes,
        medoid_indices=medoids,
        medoid_cell_ids=medoid_cell_ids,
        medoids_df=pd.DataFrame(med_rows),
        distances_to_medoid=min_dists,
        objective_cost=float(best_cost),
        metric=metric_key,
        init_method=init_key,
        n_iter=int(n_iter),
        converged=bool(converged),
        estimated_matrix_mb=round(est_mb, 3),
        runtime_sec=float(runtime_sec),
        parameters={
            "k": k_int,
            "metric": metric_key,
            "init_method": init_key,
            "random_seed": int(random_seed),
            "max_iter": int(max_iter),
        },
    )


def run_kmedoids_k_diagnostics(
    prepared: PreparedClusteringData,
    k_min: int = 2,
    k_max: int = 8,
    metric: str = "euclidean",
    init_method: str = "build",
    random_seed: int = 42,
) -> pd.DataFrame:
    """Evaluate PAM K-Medoids total objective cost and silhouette across candidate K values."""
    X = prepared.X_transformed
    n_samples = int(X.shape[0])
    n_distinct = int(len(np.unique(np.round(X, 10), axis=0)))
    upper_k = min(int(k_max), n_distinct, n_samples - 1 if n_samples > 2 else n_samples)
    lower_k = max(2, int(k_min))

    if upper_k < lower_k:
        raise AnalysisValidationError("Not enough distinct samples to evaluate K-Medoids diagnostics.")

    D = compute_pairwise_distance_matrix(X, metric=metric)
    sk_metric = "manhattan" if metric.strip().lower() == "manhattan" else "euclidean"
    rows: list[dict[str, Any]] = []
    for k_val in range(lower_k, upper_k + 1):
        res = run_kmedoids(
            prepared,
            k=k_val,
            metric=metric,
            init_method=init_method,
            random_seed=random_seed,
            precomputed_D=D,
        )
        sil: float | None = None
        if 2 <= len(np.unique(res.labels)) <= n_samples - 1:
            sil = round(float(silhouette_score(X, res.labels, metric=sk_metric)), 4)
        rows.append(
            {
                "k": int(k_val),
                "objective_cost": round(float(res.objective_cost), 4),
                "silhouette_score": sil,
                "n_iter": int(res.n_iter),
            }
        )
    return pd.DataFrame(rows)
