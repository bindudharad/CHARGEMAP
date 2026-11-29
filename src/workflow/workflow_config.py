"""Validated configuration and stage-level fingerprinting for the Integrated Workflow."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
import math
from typing import Any

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.coverage.coverage_distance_service import COVERAGE_DISTANCE_METHODS
from src.analysis.coverage.coverage_metrics import DEFAULT_DISTANCE_BAND_CUTOFFS_KM
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED, DEFAULT_GRID_SIZE_M, PILOT_AREA_NAME

STAGE_ORDER: tuple[str, ...] = (
    "data_validation",
    "distance_similarity",
    "clustering",
    "coverage",
    "optimization",
    "reporting",
)

STAGE_LABELS: dict[str, str] = {
    "data_validation": "1 · Data Validation",
    "distance_similarity": "2 · Distance & Similarity",
    "clustering": "3 · Spatial Clustering",
    "coverage": "4 · Coverage Analysis",
    "optimization": "5 · Location Optimization",
    "reporting": "6 · Final Results & Report",
}

STAGE_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "data_validation": (),
    "distance_similarity": ("data_validation",),
    "clustering": ("data_validation",),
    "coverage": ("data_validation", "distance_similarity"),
    "optimization": ("data_validation", "distance_similarity", "coverage"),
    "reporting": ("data_validation", "distance_similarity", "clustering", "coverage", "optimization"),
}


@dataclass(frozen=True)
class IntegratedWorkflowConfig:
    """Complete immutable configuration for a reproducible ChargeMap workflow run."""

    # Study-area & demand settings
    pilot_region: str = PILOT_AREA_NAME
    grid_size_m: int = DEFAULT_GRID_SIZE_M
    geographic_crs: str = CRS_GEOGRAPHIC
    projected_crs: str = CRS_PROJECTED
    weight_field: str | None = "demand_score"
    equal_weights: bool = False
    missing_policy: str = "exclude"

    # Distance & shared coverage threshold settings
    distance_method: str = "haversine"
    allow_osrm_network: bool = False
    coverage_threshold_km: float = 2.0

    # Similarity settings
    similarity_method: str = "cosine"
    similarity_features: tuple[str, ...] = ()
    similarity_scaling: str = "none"
    similarity_reference_cell_id: str | None = None
    similarity_top_n: int = 10

    # Clustering settings
    clustering_algorithm: str = "K-Means"
    clustering_mode: str = "demand_profile"
    clustering_features: tuple[str, ...] = ()
    clustering_scaling: str = "standard"
    clustering_k: int = 4
    dbscan_eps: float = 1.35
    dbscan_min_samples: int = 5
    dbscan_metric: str = "euclidean"
    kmedoids_metric: str = "euclidean"
    combined_spatial_weight: float = 0.35
    random_seed: int = 42

    # Coverage settings
    long_distance_multiplier: float = 1.5
    distance_band_cutoffs_km: tuple[float, ...] = DEFAULT_DISTANCE_BAND_CUTOFFS_KM
    compute_area_coverage: bool = True

    # Optimization (MCLP) settings
    station_budget_p: int = 5
    exact_station_count: bool = False
    exclude_near_existing: bool = False
    near_existing_threshold_m: float = 150.0
    required_candidate_ids: tuple[str, ...] = ()
    excluded_candidate_ids: tuple[str, ...] = ()
    min_separation_km: float | None = None
    zone_station_limits: dict[str, int] | None = None
    high_priority_target_fraction: float | None = None
    solver_preference: str = "auto"
    time_limit_sec: float = 30.0
    mip_rel_gap: float = 0.0
    allow_evaluated_subset: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_workflow_config(config: IntegratedWorkflowConfig) -> list[str]:
    """Validate IntegratedWorkflowConfig before execution; return advisory warnings."""
    warnings: list[str] = []

    if config.distance_method not in COVERAGE_DISTANCE_METHODS:
        raise AnalysisValidationError(
            f"Unsupported distance_method '{config.distance_method}'. "
            f"Choose from {list(COVERAGE_DISTANCE_METHODS.keys())}."
        )
    if not math.isfinite(config.coverage_threshold_km) or config.coverage_threshold_km <= 0.0:
        raise AnalysisValidationError(
            f"coverage_threshold_km must be finite and > 0, got {config.coverage_threshold_km}."
        )
    if config.similarity_method not in ("cosine", "pearson"):
        raise AnalysisValidationError("similarity_method must be 'cosine' or 'pearson'.")
    if config.similarity_scaling not in ("none", "minmax", "zscore"):
        raise AnalysisValidationError("similarity_scaling must be 'none', 'minmax', or 'zscore'.")
    if config.clustering_algorithm not in ("K-Means", "DBSCAN", "K-Medoids (PAM)"):
        raise AnalysisValidationError(
            "clustering_algorithm must be 'K-Means', 'DBSCAN', or 'K-Medoids (PAM)'."
        )
    if config.clustering_mode not in ("geographical", "demand_profile", "combined"):
        raise AnalysisValidationError(
            "clustering_mode must be 'geographical', 'demand_profile', or 'combined'."
        )
    if config.clustering_k < 2:
        raise AnalysisValidationError("clustering_k must be >= 2.")
    if config.dbscan_eps <= 0 or config.dbscan_min_samples < 2:
        raise AnalysisValidationError("DBSCAN requires eps > 0 and min_samples >= 2.")
    if config.long_distance_multiplier <= 1.0:
        raise AnalysisValidationError("long_distance_multiplier must be > 1.0.")
    if config.station_budget_p < 0:
        raise AnalysisValidationError("station_budget_p must be >= 0.")
    if config.min_separation_km is not None and config.min_separation_km <= 0.0:
        raise AnalysisValidationError("min_separation_km must be > 0 when enabled.")
    if config.high_priority_target_fraction is not None and not (0.0 <= config.high_priority_target_fraction <= 1.0):
        raise AnalysisValidationError("high_priority_target_fraction must lie within [0, 1].")

    overlap = set(config.required_candidate_ids) & set(config.excluded_candidate_ids)
    if overlap:
        raise AnalysisValidationError(f"Candidates cannot be both required and excluded: {sorted(overlap)}")

    if config.distance_method == "road_network_osrm" and not config.allow_osrm_network:
        warnings.append(
            "OSRM road routing is selected with allow_osrm_network=False; routing pairs will be marked UNAVAILABLE."
        )
    return warnings


def compute_config_fingerprint(config: IntegratedWorkflowConfig) -> str:
    """Compute a deterministic short SHA-256 fingerprint for the full workflow config."""
    payload = json.dumps(config.to_dict(), sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:14]


def stage_config_signature(config: IntegratedWorkflowConfig, stage_name: str) -> str:
    """Compute a stage-specific parameter signature so unrelated parameter edits avoid stale churn."""
    d = config.to_dict()
    if stage_name == "data_validation":
        sub = {
            "grid_size_m": d["grid_size_m"],
            "projected_crs": d["projected_crs"],
            "weight_field": d["weight_field"],
            "equal_weights": d["equal_weights"],
        }
    elif stage_name == "distance_similarity":
        sub = {
            "distance_method": d["distance_method"],
            "allow_osrm_network": d["allow_osrm_network"],
            "similarity_method": d["similarity_method"],
            "similarity_features": d["similarity_features"],
            "similarity_scaling": d["similarity_scaling"],
            "similarity_reference_cell_id": d["similarity_reference_cell_id"],
            "similarity_top_n": d["similarity_top_n"],
            "missing_policy": d["missing_policy"],
        }
    elif stage_name == "clustering":
        sub = {
            "clustering_algorithm": d["clustering_algorithm"],
            "clustering_mode": d["clustering_mode"],
            "clustering_features": d["clustering_features"],
            "clustering_scaling": d["clustering_scaling"],
            "clustering_k": d["clustering_k"],
            "dbscan_eps": d["dbscan_eps"],
            "dbscan_min_samples": d["dbscan_min_samples"],
            "dbscan_metric": d["dbscan_metric"],
            "kmedoids_metric": d["kmedoids_metric"],
            "combined_spatial_weight": d["combined_spatial_weight"],
            "random_seed": d["random_seed"],
            "missing_policy": d["missing_policy"],
        }
    elif stage_name == "coverage":
        sub = {
            "distance_method": d["distance_method"],
            "allow_osrm_network": d["allow_osrm_network"],
            "coverage_threshold_km": d["coverage_threshold_km"],
            "weight_field": d["weight_field"],
            "equal_weights": d["equal_weights"],
            "long_distance_multiplier": d["long_distance_multiplier"],
            "distance_band_cutoffs_km": d["distance_band_cutoffs_km"],
            "compute_area_coverage": d["compute_area_coverage"],
        }
    elif stage_name == "optimization":
        sub = {
            "distance_method": d["distance_method"],
            "allow_osrm_network": d["allow_osrm_network"],
            "coverage_threshold_km": d["coverage_threshold_km"],
            "weight_field": d["weight_field"],
            "equal_weights": d["equal_weights"],
            "station_budget_p": d["station_budget_p"],
            "exact_station_count": d["exact_station_count"],
            "exclude_near_existing": d["exclude_near_existing"],
            "near_existing_threshold_m": d["near_existing_threshold_m"],
            "required_candidate_ids": d["required_candidate_ids"],
            "excluded_candidate_ids": d["excluded_candidate_ids"],
            "min_separation_km": d["min_separation_km"],
            "zone_station_limits": d["zone_station_limits"],
            "high_priority_target_fraction": d["high_priority_target_fraction"],
            "solver_preference": d["solver_preference"],
            "time_limit_sec": d["time_limit_sec"],
            "mip_rel_gap": d["mip_rel_gap"],
            "allow_evaluated_subset": d["allow_evaluated_subset"],
        }
    else:
        sub = d
    return hashlib.sha256(json.dumps(sub, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:14]
