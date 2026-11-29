"""Typed data contracts and status models shared across all ChargeMap analytical stages."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import geopandas as gpd
import pandas as pd

from src.analysis.coverage.area_coverage_service import AreaCoverageResult
from src.analysis.coverage.coverage_data import CoverageWorkspace
from src.analysis.coverage.coverage_distance_service import CoverageDistanceMatrix
from src.analysis.coverage.coverage_engine import CoverageEvaluationResult
from src.analysis.coverage.coverage_gap_analysis import GapAnalysisResult
from src.analysis.coverage.coverage_metrics import CoverageMetricsReport
from src.analysis.coverage.coverage_preprocessing import DemandWeightStatus
from src.analysis.feature_preprocessing import FeatureDiscoveryReport
from src.optimization.solution_validator import OptimizationRunBundle, SolutionValidationReport
from src.workflow.workflow_config import IntegratedWorkflowConfig

STATUS_NOT_STARTED = "NOT STARTED"
STATUS_RUNNING = "RUNNING"
STATUS_COMPLETED = "COMPLETED"
STATUS_COMPLETED_WITH_WARNINGS = "COMPLETED WITH WARNINGS"
STATUS_FAILED = "FAILED"
STATUS_BLOCKED = "BLOCKED"
STATUS_STALE = "STALE"
STATUS_CANCELLED = "CANCELLED"


@dataclass
class StageExecutionMeta:
    """Execution audit metadata and lineage for one workflow stage."""

    stage_name: str
    status: str = STATUS_NOT_STARTED
    run_id: str | None = None
    parent_workflow_run_id: str | None = None
    input_fingerprint: str | None = None
    output_fingerprint: str | None = None
    config_signature: str | None = None
    start_time_utc: str | None = None
    finish_time_utc: str | None = None
    runtime_sec: float | None = None
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    validation_passed: bool = False


@dataclass
class MasterAnalysisDataset:
    """Canonical immutable master dataset shared by Distance, Similarity, Clustering, Coverage, and MCLP."""

    run_id: str
    dataset_fingerprint: str
    study_area_name: str
    boundary_status: str
    study_area_sqkm: float | None
    grid_size_m: int
    geographic_crs: str
    projected_crs: str
    grid_demand_gdf: gpd.GeoDataFrame
    stations_gdf: gpd.GeoDataFrame
    candidates_gdf: gpd.GeoDataFrame
    boundary_gdf: gpd.GeoDataFrame | None
    roads_gdf: gpd.GeoDataFrame | None
    feature_report: FeatureDiscoveryReport
    available_features: list[str]
    available_weight_fields: list[str]
    weight_field: str | None
    equal_weights: bool
    weight_status: DemandWeightStatus
    weight_definition: dict[str, Any]
    provenance_table: list[dict[str, str]]
    quality_report: dict[str, Any]
    coverage_workspace: CoverageWorkspace
    scenario_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class DistanceAnalysisResult:
    """Typed output contract for Stage 2A — Geographical Distance Analysis."""

    run_id: str
    master_fingerprint: str
    distance_method: str
    distance_method_label: str
    unit: str
    crs_used: str
    origin_ids: list[str]
    station_ids: list[str]
    candidate_ids: list[str]
    demand_to_station_matrix: CoverageDistanceMatrix
    demand_to_candidate_matrix: CoverageDistanceMatrix
    nearest_station_df: pd.DataFrame
    availability_summary: dict[str, Any]
    validation_passed: bool
    warnings: list[str] = field(default_factory=list)


@dataclass
class SimilarityAnalysisResult:
    """Typed output contract for Stage 2B — Demand-Profile Similarity Analysis."""

    run_id: str
    master_fingerprint: str
    similarity_method: str
    preprocessing: str
    missing_policy: str
    feature_names: list[str]
    reference_cell_id: str
    similarity_matrix_df: pd.DataFrame | None
    ranked_similar_df: pd.DataFrame
    geo_distance_matrix_df: pd.DataFrame | None
    undefined_pairs: int
    has_negative_correlations: bool
    validation_passed: bool
    meta: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


@dataclass
class ClusteringResult:
    """Typed output contract for Stage 3 — Spatial & Demand Clustering."""

    run_id: str
    master_fingerprint: str
    algorithm: str
    clustering_mode: str
    cell_ids: list[str]
    assignments_df: pd.DataFrame
    cluster_summary_df: pd.DataFrame
    n_clusters: int
    noise_count: int
    feature_columns: list[str]
    preprocessing_config: dict[str, Any]
    parameters: dict[str, Any]
    centroids_df: pd.DataFrame | None
    medoids_df: pd.DataFrame | None
    evaluation_metrics: dict[str, Any]
    interpretations: list[dict[str, str]]
    validation_passed: bool
    warnings: list[str] = field(default_factory=list)


@dataclass
class CoverageResult:
    """Typed output contract for Stage 4 — Charging Coverage Analysis."""

    run_id: str
    master_fingerprint: str
    distance_run_id: str
    clustering_run_id: str | None
    distance_method: str
    threshold_km: float
    weight_field: str | None
    weighted_coverage_available: bool
    evaluation: CoverageEvaluationResult
    metrics: CoverageMetricsReport
    band_summary_df: pd.DataFrame
    station_assignments_df: pd.DataFrame
    gap_analysis: GapAnalysisResult
    area_coverage: AreaCoverageResult | None
    cluster_coverage_df: pd.DataFrame | None
    routing_completeness: str
    validation_passed: bool
    warnings: list[str] = field(default_factory=list)


@dataclass
class OptimizationResult:
    """Typed output contract for Stage 5 — Optimal Charging Location (MCLP)."""

    run_id: str
    master_fingerprint: str
    coverage_run_id: str
    candidate_matrix_fingerprint: str
    model_name: str
    weight_field: str
    station_budget_p: int
    exact_station_count: bool
    distance_method: str
    threshold_km: float
    active_constraints: list[str]
    selected_candidate_ids: list[str]
    solver_name: str
    solver_version: str
    solver_status: str
    is_optimal: bool
    is_feasible: bool
    objective_value: float | None
    best_bound: float | None
    mip_gap: float | None
    runtime_sec: float
    newly_covered_cells: int
    newly_covered_demand_weight: float
    recomputed_count_coverage_pct: float | None
    recomputed_weighted_coverage_pct: float | None
    run_bundle: OptimizationRunBundle
    validation_report: SolutionValidationReport
    validation_passed: bool
    warnings: list[str] = field(default_factory=list)


@dataclass
class CrossStageValidationReport:
    """Cross-module consistency checks 1–9 across the integrated workflow."""

    passed: bool
    checks: list[dict[str, Any]]
    blocking_failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class IntegratedWorkflowRun:
    """Complete reproducible end-to-end ChargeMap analytical workflow run."""

    workflow_run_id: str
    timestamp_utc: str
    config: IntegratedWorkflowConfig
    config_fingerprint: str
    overall_status: str
    master_data: MasterAnalysisDataset | None = None
    distance_result: DistanceAnalysisResult | None = None
    similarity_result: SimilarityAnalysisResult | None = None
    clustering_result: ClusteringResult | None = None
    coverage_result: CoverageResult | None = None
    optimization_result: OptimizationResult | None = None
    cross_validation: CrossStageValidationReport | None = None
    stage_meta: dict[str, StageExecutionMeta] = field(default_factory=dict)
    recommendation_narrative: str = ""
    traceability_df: pd.DataFrame | None = None
    artifact_dir: str | None = None
