"""Density-based DBSCAN clustering and k-distance diagnostic service."""

from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Any

import numpy as np
import pandas as pd
from sklearn.cluster import DBSCAN
from sklearn.neighbors import NearestNeighbors

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.clustering.clustering_preprocessing import PreparedClusteringData
from src.analysis.distance_engine import EARTH_RADIUS_MEAN_M

EARTH_RADIUS_MEAN_KM = EARTH_RADIUS_MEAN_M / 1000.0


@dataclass
class DBSCANResult:
    """Structured result from a DBSCAN density-based clustering run."""

    algorithm: str
    labels: np.ndarray
    point_roles: list[str]  # "Core" | "Border" | "Noise"
    core_sample_mask: np.ndarray
    n_clusters: int
    n_noise: int
    n_clustered: int
    noise_pct: float
    cluster_sizes: dict[int, int]
    eps_input: float
    eps_unit: str
    eps_internal: float
    min_samples: int
    metric: str
    runtime_sec: float
    parameters: dict[str, Any] = field(default_factory=dict)


def _resolve_dbscan_matrix_and_eps(
    prepared: PreparedClusteringData,
    eps: float,
    metric: str,
) -> tuple[np.ndarray, float, str, str]:
    """Validate DBSCAN metric & units per clustering mode and return (X, eps_internal, eps_unit, sklearn_metric)."""
    eps_val = float(eps)
    if not np.isfinite(eps_val) or eps_val <= 0.0:
        raise AnalysisValidationError(f"DBSCAN epsilon (eps) must be finite and > 0 (got {eps}).")

    metric_key = metric.strip().lower()
    if prepared.mode == "geographical":
        if metric_key == "euclidean":
            return prepared.X_transformed, eps_val, "metres (EPSG:32643)", "euclidean"
        if metric_key == "haversine":
            # User provides eps in kilometres; convert to angular radians using mean Earth radius
            eps_rad = eps_val / EARTH_RADIUS_MEAN_KM
            return prepared.coords_radians, eps_rad, "km (converted to radians)", "haversine"
        raise AnalysisValidationError(
            f"Unsupported geographical DBSCAN metric '{metric}'. Choose 'euclidean' or 'haversine'."
        )

    if metric_key == "haversine":
        raise AnalysisValidationError(
            "Haversine metric cannot be applied in demand-profile or combined feature space."
        )
    if metric_key not in ("euclidean", "manhattan"):
        raise AnalysisValidationError(
            f"Unsupported DBSCAN metric '{metric}'. Choose 'euclidean' or 'manhattan'."
        )
    return prepared.X_transformed, eps_val, "feature-space units", metric_key


def compute_k_distance_curve(
    prepared: PreparedClusteringData,
    min_samples: int = 5,
    metric: str = "euclidean",
) -> pd.DataFrame:
    """
    Compute sorted k-th nearest-neighbour distances for epsilon diagnostics.
    """
    k_val = int(min_samples)
    if k_val < 2:
        raise AnalysisValidationError(f"min_samples must be >= 2 for k-distance plot (got {k_val}).")

    n_samples = len(prepared.cell_ids)
    if n_samples < 2:
        raise AnalysisValidationError("At least 2 observations are required for k-distance diagnostics.")

    eff_k = min(k_val, n_samples)
    X_mat, _, unit_label, sk_metric = _resolve_dbscan_matrix_and_eps(prepared, eps=1.0, metric=metric)

    nn = NearestNeighbors(n_neighbors=eff_k, metric=sk_metric)
    nn.fit(X_mat)
    dists, _ = nn.kneighbors(X_mat)
    kth_dists = dists[:, eff_k - 1]
    if sk_metric == "haversine":
        kth_dists = kth_dists * EARTH_RADIUS_MEAN_KM
        dist_unit = "km"
    elif prepared.mode == "geographical":
        dist_unit = "metres"
    else:
        dist_unit = unit_label

    sorted_d = np.sort(kth_dists)
    return pd.DataFrame(
        {
            "sorted_point_index": np.arange(1, len(sorted_d) + 1),
            "kth_distance": np.round(sorted_d, 4),
            "unit": dist_unit,
            "k_used": eff_k,
        }
    )


def run_dbscan(
    prepared: PreparedClusteringData,
    eps: float,
    min_samples: int = 5,
    metric: str = "euclidean",
) -> DBSCANResult:
    """
    Execute DBSCAN density-based clustering and classify Core, Border, and Noise points.

    Noise points carry label -1 and are kept strictly separate from valid cluster counts.
    """
    ms_int = int(min_samples)
    if ms_int < 1:
        raise AnalysisValidationError(f"DBSCAN min_samples must be >= 1 (got {min_samples}).")

    n_samples = len(prepared.cell_ids)
    if n_samples < 2:
        raise AnalysisValidationError("At least 2 eligible observations are required for DBSCAN.")

    X_mat, eps_internal, eps_unit, sk_metric = _resolve_dbscan_matrix_and_eps(prepared, eps=eps, metric=metric)

    t0 = time.perf_counter()
    model = DBSCAN(eps=float(eps_internal), min_samples=ms_int, metric=sk_metric)
    labels = model.fit_predict(X_mat).astype(int)
    runtime_sec = time.perf_counter() - t0

    core_mask = np.zeros(n_samples, dtype=bool)
    if len(model.core_sample_indices_) > 0:
        core_mask[model.core_sample_indices_] = True

    point_roles: list[str] = []
    for idx, lbl in enumerate(labels):
        if lbl == -1:
            point_roles.append("Noise")
        elif core_mask[idx]:
            point_roles.append("Core")
        else:
            point_roles.append("Border")

    unique_clusters = sorted([int(c) for c in np.unique(labels) if c != -1])
    n_clusters = len(unique_clusters)
    n_noise = int(np.sum(labels == -1))
    n_clustered = int(n_samples - n_noise)
    noise_pct = round(100.0 * n_noise / n_samples, 2)
    cluster_sizes = {cid: int(np.sum(labels == cid)) for cid in unique_clusters}

    return DBSCANResult(
        algorithm="DBSCAN",
        labels=labels,
        point_roles=point_roles,
        core_sample_mask=core_mask,
        n_clusters=n_clusters,
        n_noise=n_noise,
        n_clustered=n_clustered,
        noise_pct=noise_pct,
        cluster_sizes=cluster_sizes,
        eps_input=float(eps),
        eps_unit=eps_unit,
        eps_internal=float(eps_internal),
        min_samples=ms_int,
        metric=sk_metric,
        runtime_sec=float(runtime_sec),
        parameters={
            "eps": float(eps),
            "eps_unit": eps_unit,
            "min_samples": ms_int,
            "metric": sk_metric,
        },
    )
