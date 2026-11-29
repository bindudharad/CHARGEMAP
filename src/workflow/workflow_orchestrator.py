"""End-to-end workflow orchestrator connecting all 5 ChargeMap analytical stages."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import logging
import threading
import time
from typing import Any, Callable
import uuid

import numpy as np
import pandas as pd

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.clustering.cluster_interpretation import summarize_and_interpret_clusters
from src.analysis.clustering.clustering_export import build_assignment_dataframe, create_run_metadata
from src.analysis.clustering.clustering_metrics import evaluate_clustering_metrics
from src.analysis.clustering.clustering_preprocessing import prepare_clustering_inputs
from src.analysis.clustering.dbscan_service import run_dbscan
from src.analysis.clustering.kmeans_service import run_kmeans
from src.analysis.clustering.kmedoids_service import run_kmedoids
from src.analysis.coverage.area_coverage_service import compute_geographical_area_coverage
from src.analysis.coverage.coverage_distance_service import (
    COVERAGE_DISTANCE_METHODS,
    LocalRoadGraph,
    compute_coverage_distance_matrix,
)
from src.analysis.coverage.coverage_engine import evaluate_coverage
from src.analysis.coverage.coverage_gap_analysis import analyze_coverage_gaps
from src.analysis.coverage.coverage_metrics import (
    compute_cluster_coverage_summary,
    compute_coverage_metrics,
    compute_distance_band_summary,
    compute_station_assignment_summary,
)
from src.analysis.coverage.coverage_preprocessing import DemandWeightStatus
from src.analysis.distance_matrix_service import extract_nearest_targets_from_matrix
from src.analysis.similarity_matrix_service import (
    build_most_similar_areas_ranking,
    build_similarity_matrix,
)
from src.optimization.coverage_matrix import build_optimization_coverage_inputs
from src.optimization.mclp_model import MCLPConfig, solve_mclp
from src.optimization.optimization_data import prepare_optimization_workspace
from src.optimization.solution_validator import execute_verified_mclp_run
from src.workflow.master_data import build_master_analysis_dataset
from src.workflow.workflow_config import (
    STAGE_DEPENDENCIES,
    STAGE_ORDER,
    IntegratedWorkflowConfig,
    compute_config_fingerprint,
    stage_config_signature,
    validate_workflow_config,
)
from src.workflow.workflow_models import (
    STATUS_BLOCKED,
    STATUS_COMPLETED,
    STATUS_COMPLETED_WITH_WARNINGS,
    STATUS_FAILED,
    STATUS_NOT_STARTED,
    STATUS_RUNNING,
    STATUS_STALE,
    ClusteringResult,
    CoverageResult,
    DistanceAnalysisResult,
    IntegratedWorkflowRun,
    MasterAnalysisDataset,
    OptimizationResult,
    SimilarityAnalysisResult,
    StageExecutionMeta,
)
from src.workflow.workflow_validation import validate_cross_stage_consistency

logger = logging.getLogger(__name__)

_ACTIVE_RUN_LOCK = threading.Lock()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _make_workflow_run_id() -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"CHARGEMAP-RUN-{ts}-{uuid.uuid4().hex[:4].upper()}"


def _make_stage_run_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8].upper()}"


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:14]


def _init_stage_meta(workflow_run_id: str) -> dict[str, StageExecutionMeta]:
    return {
        stage: StageExecutionMeta(stage_name=stage, status=STATUS_NOT_STARTED, parent_workflow_run_id=workflow_run_id)
        for stage in STAGE_ORDER
    }


def _downstream_stages(stage_name: str) -> list[str]:
    visited: list[str] = []
    frontier = [stage_name]
    while frontier:
        cur = frontier.pop(0)
        for cand in STAGE_ORDER:
            if cur in STAGE_DEPENDENCIES.get(cand, ()) and cand not in visited:
                visited.append(cand)
                frontier.append(cand)
    return [s for s in STAGE_ORDER if s in visited]


def mark_downstream_stale(run: IntegratedWorkflowRun, changed_stage: str) -> list[str]:
    """Mark all downstream stages depending on changed_stage as STALE when completed previously."""
    marked: list[str] = []
    for ds in _downstream_stages(changed_stage):
        meta = run.stage_meta.get(ds)
        if meta is not None and meta.status in (STATUS_COMPLETED, STATUS_COMPLETED_WITH_WARNINGS):
            meta.status = STATUS_STALE
            marked.append(ds)
    if marked and run.cross_validation is not None:
        run.cross_validation = validate_cross_stage_consistency(run)
    return marked


def detect_and_mark_stale_stages(
    run: IntegratedWorkflowRun,
    new_config: IntegratedWorkflowConfig,
) -> list[str]:
    """
    Compare new_config against each stage's recorded config_signature and mark any
    changed stage plus all its downstream dependents as STALE.
    """
    stale_set: set[str] = set()
    for stage in STAGE_ORDER:
        meta = run.stage_meta.get(stage)
        if meta is None or meta.status in (STATUS_NOT_STARTED, STATUS_STALE):
            continue
        new_sig = stage_config_signature(new_config, stage)
        if meta.config_signature and meta.config_signature != new_sig:
            stale_set.add(stage)
            stale_set.update(_downstream_stages(stage))

    for stage in STAGE_ORDER:
        if stage in stale_set:
            meta = run.stage_meta[stage]
            if meta.status in (STATUS_COMPLETED, STATUS_COMPLETED_WITH_WARNINGS, STATUS_FAILED):
                meta.status = STATUS_STALE
    if stale_set and run.cross_validation is not None:
        run.cross_validation = validate_cross_stage_consistency(run)
    return [s for s in STAGE_ORDER if s in stale_set]


def _run_stage_data_validation(
    run: IntegratedWorkflowRun,
    master_override: MasterAnalysisDataset | None = None,
) -> None:
    stage = "data_validation"
    meta = run.stage_meta[stage]
    meta.status = STATUS_RUNNING
    meta.start_time_utc = _utc_now()
    meta.errors.clear()
    meta.warnings.clear()
    t0 = time.perf_counter()

    try:
        cfg = run.config
        master = master_override if master_override is not None else build_master_analysis_dataset(
            weight_field=cfg.weight_field,
            equal_weights=cfg.equal_weights,
            projected_crs=cfg.projected_crs,
            grid_size_m=cfg.grid_size_m,
        )
        run.master_data = master
        meta.run_id = master.run_id
        meta.input_fingerprint = compute_config_fingerprint(cfg)
        meta.output_fingerprint = master.dataset_fingerprint
        meta.config_signature = stage_config_signature(cfg, stage)
        notes = master.quality_report.get("validation_notes") or []
        meta.warnings.extend(notes)
        meta.validation_passed = True
        meta.status = STATUS_COMPLETED_WITH_WARNINGS if meta.warnings else STATUS_COMPLETED
    except Exception as exc:
        meta.errors.append(str(exc))
        meta.validation_passed = False
        meta.status = STATUS_FAILED
        raise
    finally:
        meta.finish_time_utc = _utc_now()
        meta.runtime_sec = round(time.perf_counter() - t0, 4)


def _run_stage_distance_similarity(
    run: IntegratedWorkflowRun,
    road_graph: LocalRoadGraph | None = None,
) -> None:
    stage = "distance_similarity"
    meta = run.stage_meta[stage]
    meta.status = STATUS_RUNNING
    meta.start_time_utc = _utc_now()
    meta.errors.clear()
    meta.warnings.clear()
    t0 = time.perf_counter()

    try:
        master = run.master_data
        if master is None:
            raise AnalysisValidationError("Master dataset must be validated before Distance & Similarity.")

        cfg = run.config
        d_mat_stn = compute_coverage_distance_matrix(
            origins_df=master.grid_demand_gdf,
            stations_df=master.stations_gdf,
            method=cfg.distance_method,
            origin_id_col="cell_id",
            station_id_col="station_id",
            projected_crs=master.projected_crs,
            dataset_fingerprint=master.dataset_fingerprint,
            road_graph=road_graph,
            allow_osrm_network=cfg.allow_osrm_network,
        )
        d_mat_cand = compute_coverage_distance_matrix(
            origins_df=master.grid_demand_gdf,
            stations_df=master.candidates_gdf,
            method=cfg.distance_method,
            origin_id_col="cell_id",
            station_id_col="candidate_id",
            projected_crs=master.projected_crs,
            dataset_fingerprint=f"{master.dataset_fingerprint}_CAND",
            road_graph=road_graph,
            allow_osrm_network=cfg.allow_osrm_network,
        )

        stn_labels = dict(
            zip(master.stations_gdf["station_id"].astype(str), master.stations_gdf.get("station_name", master.stations_gdf["station_id"]).astype(str))
        )
        nearest_bundle = extract_nearest_targets_from_matrix(
            d_mat_stn.matrix_km,
            method_label=d_mat_stn.method_label,
            unit="km",
            dest_labels=stn_labels,
            include_second_nearest=True,
        )

        dist_warnings: list[str] = []
        if d_mat_stn.overall_status != "COMPLETE":
            dist_warnings.append(f"Existing-station distance matrix status: {d_mat_stn.status_message}")
        if d_mat_cand.overall_status != "COMPLETE":
            dist_warnings.append(f"Candidate distance matrix status: {d_mat_cand.status_message}")

        dist_run_id = _make_stage_run_id("DIST")
        run.distance_result = DistanceAnalysisResult(
            run_id=dist_run_id,
            master_fingerprint=master.dataset_fingerprint,
            distance_method=cfg.distance_method,
            distance_method_label=COVERAGE_DISTANCE_METHODS[cfg.distance_method],
            unit="km",
            crs_used=d_mat_stn.crs_used,
            origin_ids=master.grid_demand_gdf["cell_id"].astype(str).tolist(),
            station_ids=master.stations_gdf["station_id"].astype(str).tolist(),
            candidate_ids=master.candidates_gdf["candidate_id"].astype(str).tolist(),
            demand_to_station_matrix=d_mat_stn,
            demand_to_candidate_matrix=d_mat_cand,
            nearest_station_df=nearest_bundle["ranking_df"],
            availability_summary={
                "station_matrix_status": d_mat_stn.overall_status,
                "station_available_pairs": d_mat_stn.available_pairs,
                "station_unreachable_pairs": d_mat_stn.unreachable_pairs,
                "station_unavailable_pairs": d_mat_stn.unavailable_pairs,
                "candidate_matrix_status": d_mat_cand.overall_status,
                "candidate_available_pairs": d_mat_cand.available_pairs,
                "candidate_unavailable_pairs": d_mat_cand.unavailable_pairs,
            },
            validation_passed=(d_mat_stn.available_pairs > 0),
            warnings=dist_warnings,
        )

        # Stage 2B: Demand-profile similarity
        sim_feats = (
            list(cfg.similarity_features)
            if cfg.similarity_features
            else master.available_features[: min(5, len(master.available_features))]
        )
        if cfg.similarity_method == "pearson" and len(sim_feats) < 2:
            raise AnalysisValidationError("Pearson similarity requires at least 2 demand features.")

        demand_plain = master.grid_demand_gdf.drop(columns=["geometry"]).copy()
        ref_id = cfg.similarity_reference_cell_id
        if not ref_id or ref_id not in set(demand_plain["cell_id"].astype(str)):
            if "demand_score" in demand_plain.columns:
                ref_id = str(demand_plain.sort_values("demand_score", ascending=False).iloc[0]["cell_id"])
            else:
                ref_id = str(demand_plain.iloc[0]["cell_id"])

        sim_mat_bundle = build_similarity_matrix(
            df=demand_plain,
            feature_cols=sim_feats,
            id_col="cell_id",
            method=cfg.similarity_method,
            scaling_method=cfg.similarity_scaling,
            missing_policy=cfg.missing_policy,
        )
        ranked_sim_bundle = build_most_similar_areas_ranking(
            df=demand_plain,
            reference_id=ref_id,
            feature_cols=sim_feats,
            id_col="cell_id",
            method=cfg.similarity_method,
            scaling_method=cfg.similarity_scaling,
            missing_policy=cfg.missing_policy,
            top_n=cfg.similarity_top_n,
        )
        geo_cell_mat = compute_coverage_distance_matrix(
            origins_df=master.grid_demand_gdf,
            stations_df=master.grid_demand_gdf,
            method="haversine",
            origin_id_col="cell_id",
            station_id_col="cell_id",
            projected_crs=master.projected_crs,
            dataset_fingerprint=f"{master.dataset_fingerprint}_CELLS",
        )

        sim_run_id = _make_stage_run_id("SIM")
        run.similarity_result = SimilarityAnalysisResult(
            run_id=sim_run_id,
            master_fingerprint=master.dataset_fingerprint,
            similarity_method=cfg.similarity_method,
            preprocessing=cfg.similarity_scaling,
            missing_policy=cfg.missing_policy,
            feature_names=sim_feats,
            reference_cell_id=ref_id,
            similarity_matrix_df=sim_mat_bundle["matrix_df"],
            ranked_similar_df=ranked_sim_bundle["ranked_df"],
            geo_distance_matrix_df=geo_cell_mat.matrix_km,
            undefined_pairs=int(sim_mat_bundle["undefined_pairs"]),
            has_negative_correlations=bool(ranked_sim_bundle["has_negative_correlations"]),
            validation_passed=True,
            meta=dict(sim_mat_bundle["meta"]),
        )

        meta.run_id = f"{dist_run_id}|{sim_run_id}"
        meta.input_fingerprint = master.dataset_fingerprint
        meta.output_fingerprint = _hash_text(f"{dist_run_id}|{sim_run_id}|{master.dataset_fingerprint}")
        meta.config_signature = stage_config_signature(cfg, stage)
        meta.warnings.extend(dist_warnings)
        meta.validation_passed = run.distance_result.validation_passed and run.similarity_result.validation_passed
        meta.status = STATUS_COMPLETED_WITH_WARNINGS if meta.warnings else STATUS_COMPLETED
    except Exception as exc:
        meta.errors.append(str(exc))
        meta.validation_passed = False
        meta.status = STATUS_FAILED
        raise
    finally:
        meta.finish_time_utc = _utc_now()
        meta.runtime_sec = round(time.perf_counter() - t0, 4)


def _run_stage_clustering(run: IntegratedWorkflowRun) -> None:
    stage = "clustering"
    meta = run.stage_meta[stage]
    meta.status = STATUS_RUNNING
    meta.start_time_utc = _utc_now()
    meta.errors.clear()
    meta.warnings.clear()
    t0 = time.perf_counter()

    try:
        master = run.master_data
        if master is None:
            raise AnalysisValidationError("Master dataset must be validated before Spatial Clustering.")

        cfg = run.config
        feats = (
            list(cfg.clustering_features)
            if cfg.clustering_features
            else master.available_features[: min(5, len(master.available_features))]
        )
        prep = prepare_clustering_inputs(
            merged_gdf=master.grid_demand_gdf,
            mode=cfg.clustering_mode,
            selected_features=feats if cfg.clustering_mode != "geographical" else None,
            scaling_method="none" if cfg.clustering_mode == "geographical" else cfg.clustering_scaling,
            missing_policy=cfg.missing_policy,
            combined_spatial_weight=cfg.combined_spatial_weight,
            projected_crs=master.projected_crs,
        )

        algo = cfg.clustering_algorithm
        centroids_df = None
        medoids_df = None
        medoid_ids = None
        dist_to_rep = None
        rep_col = None
        point_roles = None

        if algo == "K-Means":
            res = run_kmeans(prep, k=cfg.clustering_k, random_seed=cfg.random_seed)
            labels = res.labels
            params = res.parameters
            centroids_df = res.centroids_original_df
            dist_to_rep = res.distances_to_centroid
            rep_col = "distance_to_centroid"
            eval_rep = evaluate_clustering_metrics(
                prep, labels, algo, "euclidean", False, "Inertia (SSE)", res.inertia
            )
        elif algo == "DBSCAN":
            res = run_dbscan(
                prep, eps=cfg.dbscan_eps, min_samples=cfg.dbscan_min_samples, metric=cfg.dbscan_metric
            )
            labels = res.labels
            params = res.parameters
            point_roles = res.point_roles
            eval_rep = evaluate_clustering_metrics(
                prep, labels, algo, res.metric, True, "Not applicable", None
            )
        else:  # K-Medoids (PAM)
            res = run_kmedoids(
                prep, k=cfg.clustering_k, metric=cfg.kmedoids_metric, random_seed=cfg.random_seed
            )
            labels = res.labels
            params = res.parameters
            medoids_df = res.medoids_df
            medoid_ids = res.medoid_cell_ids
            dist_to_rep = res.distances_to_medoid
            rep_col = "distance_to_medoid"
            eval_rep = evaluate_clustering_metrics(
                prep, labels, algo, res.metric, False, f"Medoid Cost ({res.metric})", res.objective_cost
            )

        summary_bundle = summarize_and_interpret_clusters(
            prep, labels, algo, medoid_cell_ids=medoid_ids
        )
        run_meta_dict = create_run_metadata(
            algorithm=algo,
            prepared=prep,
            parameters=params,
            eval_report=eval_rep,
            dataset_fingerprint=master.dataset_fingerprint,
            projected_crs=master.projected_crs,
            runtime_sec=res.runtime_sec,
            random_seed=cfg.random_seed if algo != "DBSCAN" else None,
        )
        assign_df = build_assignment_dataframe(
            prepared=prep,
            labels=labels,
            run_meta=run_meta_dict,
            distances_to_rep=dist_to_rep,
            rep_distance_col=rep_col,
            point_roles=point_roles,
            medoid_cell_ids=medoid_ids,
        )

        noise_count = int(np.sum(np.asarray(labels) == -1)) if algo == "DBSCAN" else 0
        clu_warnings: list[str] = []
        if prep.scale_warning:
            clu_warnings.append(prep.scale_warning)
        if eval_rep.notes:
            clu_warnings.extend(eval_rep.notes)

        run.clustering_result = ClusteringResult(
            run_id=str(run_meta_dict["run_id"]),
            master_fingerprint=master.dataset_fingerprint,
            algorithm=algo,
            clustering_mode=cfg.clustering_mode,
            cell_ids=list(prep.cell_ids),
            assignments_df=assign_df,
            cluster_summary_df=summary_bundle["summary_df"],
            n_clusters=int(eval_rep.n_clusters),
            noise_count=noise_count,
            feature_columns=list(prep.feature_columns),
            preprocessing_config={
                "scaling": prep.scaling_method,
                "missing_policy": prep.missing_policy,
                "combined_spatial_weight": cfg.combined_spatial_weight if cfg.clustering_mode == "combined" else None,
            },
            parameters=dict(params),
            centroids_df=centroids_df,
            medoids_df=medoids_df,
            evaluation_metrics={
                "silhouette_score": eval_rep.silhouette_score,
                "davies_bouldin_index": eval_rep.davies_bouldin_index,
                "calinski_harabasz_index": eval_rep.calinski_harabasz_index,
                "objective_label": eval_rep.objective_label,
                "objective_value": eval_rep.objective_value,
            },
            interpretations=list(summary_bundle["interpretations"]),
            validation_passed=True,
            warnings=clu_warnings,
        )

        meta.run_id = run.clustering_result.run_id
        meta.input_fingerprint = master.dataset_fingerprint
        meta.output_fingerprint = _hash_text(f"{meta.run_id}|{master.dataset_fingerprint}")
        meta.config_signature = stage_config_signature(cfg, stage)
        meta.warnings.extend(clu_warnings)
        meta.validation_passed = True
        meta.status = STATUS_COMPLETED_WITH_WARNINGS if meta.warnings else STATUS_COMPLETED
    except Exception as exc:
        meta.errors.append(str(exc))
        meta.validation_passed = False
        meta.status = STATUS_FAILED
        raise
    finally:
        meta.finish_time_utc = _utc_now()
        meta.runtime_sec = round(time.perf_counter() - t0, 4)


def _run_stage_coverage(run: IntegratedWorkflowRun) -> None:
    stage = "coverage"
    meta = run.stage_meta[stage]
    meta.status = STATUS_RUNNING
    meta.start_time_utc = _utc_now()
    meta.errors.clear()
    meta.warnings.clear()
    t0 = time.perf_counter()

    try:
        master = run.master_data
        dist_res = run.distance_result
        if master is None or dist_res is None:
            raise AnalysisValidationError("Data Validation and Distance Analysis must complete before Coverage.")

        cfg = run.config
        eval_gdf = master.grid_demand_gdf.copy()
        w_col = master.weight_field
        if master.equal_weights:
            w_col = "_wf_equal_weight"
            eval_gdf[w_col] = 1.0

        stn_labels = dict(
            zip(master.stations_gdf["station_id"].astype(str), master.stations_gdf.get("station_name", master.stations_gdf["station_id"]).astype(str))
        )
        evaluation = evaluate_coverage(
            demand_gdf=eval_gdf,
            stations_df=master.stations_gdf,
            distance_matrix=dist_res.demand_to_station_matrix,
            threshold_km=cfg.coverage_threshold_km,
            weight_field=w_col,
            station_labels=stn_labels,
        )
        metrics = compute_coverage_metrics(evaluation)
        band_df, _ = compute_distance_band_summary(evaluation, cutoffs_km=cfg.distance_band_cutoffs_km)
        stn_assign_df = compute_station_assignment_summary(evaluation, master.stations_gdf)
        gap_res = analyze_coverage_gaps(
            evaluation=evaluation,
            long_distance_multiplier=cfg.long_distance_multiplier,
        )

        area_res = None
        if cfg.compute_area_coverage and master.boundary_gdf is not None:
            area_res = compute_geographical_area_coverage(
                boundary_gdf=master.boundary_gdf,
                stations_df_or_gdf=master.stations_gdf,
                radius_km=cfg.coverage_threshold_km,
                projected_crs=master.projected_crs,
            )

        # Optional cluster-informed coverage when current valid clustering exists
        clu_res = run.clustering_result
        clu_meta = run.stage_meta.get("clustering")
        clu_cov_df = None
        clu_run_id: str | None = None
        if (
            clu_res is not None
            and clu_meta is not None
            and clu_meta.status in (STATUS_COMPLETED, STATUS_COMPLETED_WITH_WARNINGS)
            and clu_res.master_fingerprint == master.dataset_fingerprint
        ):
            clu_run_id = clu_res.run_id
            clu_cov_df = compute_cluster_coverage_summary(
                evaluation,
                {
                    "available": True,
                    "run_id": clu_res.run_id,
                    "algorithm": clu_res.algorithm,
                    "clustering_mode": clu_res.clustering_mode,
                    "labels_df": clu_res.assignments_df[["cell_id", "cluster_id", "cluster_label"]],
                },
            )

        cov_warnings: list[str] = []
        if metrics.is_partial_result:
            cov_warnings.append(
                f"Coverage is partial: {metrics.unavailable_cells} cell(s) have UNAVAILABLE routing."
            )
        if not metrics.weighted_coverage_available:
            cov_warnings.append("Demand-weighted coverage is unavailable; showing count-based coverage only.")

        cov_run_id = _make_stage_run_id("COV")
        run.coverage_result = CoverageResult(
            run_id=cov_run_id,
            master_fingerprint=master.dataset_fingerprint,
            distance_run_id=dist_res.run_id,
            clustering_run_id=clu_run_id,
            distance_method=cfg.distance_method,
            threshold_km=cfg.coverage_threshold_km,
            weight_field=None if master.equal_weights else master.weight_field,
            weighted_coverage_available=metrics.weighted_coverage_available,
            evaluation=evaluation,
            metrics=metrics,
            band_summary_df=band_df,
            station_assignments_df=stn_assign_df,
            gap_analysis=gap_res,
            area_coverage=area_res,
            cluster_coverage_df=clu_cov_df,
            routing_completeness=dist_res.demand_to_station_matrix.overall_status,
            validation_passed=(metrics.count_coverage_pct is not None),
            warnings=cov_warnings,
        )

        meta.run_id = cov_run_id
        meta.input_fingerprint = f"{master.dataset_fingerprint}|{dist_res.run_id}"
        meta.output_fingerprint = _hash_text(f"{cov_run_id}|{metrics.count_coverage_pct}|{metrics.demand_weighted_coverage_pct}")
        meta.config_signature = stage_config_signature(cfg, stage)
        meta.warnings.extend(cov_warnings)
        meta.validation_passed = run.coverage_result.validation_passed
        meta.status = STATUS_COMPLETED_WITH_WARNINGS if meta.warnings else STATUS_COMPLETED
    except Exception as exc:
        meta.errors.append(str(exc))
        meta.validation_passed = False
        meta.status = STATUS_FAILED
        raise
    finally:
        meta.finish_time_utc = _utc_now()
        meta.runtime_sec = round(time.perf_counter() - t0, 4)


def _run_stage_optimization(
    run: IntegratedWorkflowRun,
    road_graph: LocalRoadGraph | None = None,
) -> None:
    stage = "optimization"
    meta = run.stage_meta[stage]
    meta.status = STATUS_RUNNING
    meta.start_time_utc = _utc_now()
    meta.errors.clear()
    meta.warnings.clear()
    t0 = time.perf_counter()

    try:
        master = run.master_data
        cov_res = run.coverage_result
        if master is None or cov_res is None:
            raise AnalysisValidationError("Master Data and Coverage Analysis must complete before Optimization.")

        cfg = run.config
        opt_ws = prepare_optimization_workspace(
            workspace=master.coverage_workspace,
            weight_field=master.weight_field,
            equal_weights=master.equal_weights,
            required_candidate_ids=cfg.required_candidate_ids,
            excluded_candidate_ids=cfg.excluded_candidate_ids,
            exclude_near_existing=cfg.exclude_near_existing,
            near_existing_threshold_m=cfg.near_existing_threshold_m,
        )
        cov_inputs = build_optimization_coverage_inputs(
            opt_ws=opt_ws,
            threshold_km=cov_res.threshold_km,
            distance_method=cov_res.distance_method,
            road_graph=road_graph,
            allow_osrm_network=cfg.allow_osrm_network,
            allow_evaluated_subset=cfg.allow_evaluated_subset,
            use_cache=True,
        )

        # Resolve high-priority uncovered cells from master demand_category or 67th percentile
        hp_ids: tuple[str, ...] = ()
        if cfg.high_priority_target_fraction is not None and "demand_category" in master.grid_demand_gdf.columns:
            hp_ids = tuple(
                master.grid_demand_gdf.loc[
                    master.grid_demand_gdf["demand_category"].astype(str) == "High", "cell_id"
                ].astype(str).tolist()
            )

        mclp_cfg = MCLPConfig(
            max_stations_p=cfg.station_budget_p,
            exact_station_count=cfg.exact_station_count,
            required_candidate_ids=cfg.required_candidate_ids,
            excluded_candidate_ids=cfg.excluded_candidate_ids,
            min_separation_km=cfg.min_separation_km,
            zone_station_limits=cfg.zone_station_limits,
            high_priority_cell_ids=hp_ids,
            high_priority_target_fraction=cfg.high_priority_target_fraction,
            solver_preference=cfg.solver_preference,
            time_limit_sec=cfg.time_limit_sec,
            mip_rel_gap=cfg.mip_rel_gap,
        )

        bundle = execute_verified_mclp_run(
            opt_ws=opt_ws,
            cov_inputs=cov_inputs,
            config=mclp_cfg,
            solve_mclp_fn=solve_mclp,
            include_greedy=True,
        )
        mres = bundle.model_result
        val_rep = bundle.validation_report
        scen = bundle.scenario_comparison

        opt_warnings: list[str] = []
        if mres.is_feasible and not mres.is_optimal:
            opt_warnings.append(
                f"Solver status is '{mres.solver_status}' (feasible, not proven globally optimal)."
            )
        if not val_rep.passed:
            raise AnalysisValidationError(
                "Optimization failed independent verification: " + "; ".join(val_rep.failure_reasons)
            )

        recomp_count_pct = scen.proposed_metrics.count_coverage_pct if scen is not None else None
        recomp_weighted_pct = scen.proposed_metrics.demand_weighted_coverage_pct if scen is not None else None
        cand_mat_fp = _hash_text(cov_inputs.a_matrix_df.to_csv())

        run.optimization_result = OptimizationResult(
            run_id=bundle.run_id,
            master_fingerprint=master.dataset_fingerprint,
            coverage_run_id=cov_res.run_id,
            candidate_matrix_fingerprint=cand_mat_fp,
            model_name="Maximum Coverage Location Problem (MCLP)",
            weight_field="equal_weights" if master.equal_weights else (master.weight_field or "Unavailable"),
            station_budget_p=cfg.station_budget_p,
            exact_station_count=cfg.exact_station_count,
            distance_method=cov_inputs.distance_method,
            threshold_km=cov_inputs.threshold_km,
            active_constraints=list(mres.active_constraints),
            selected_candidate_ids=list(mres.selected_candidate_ids),
            solver_name=mres.solver_name,
            solver_version=mres.solver_version,
            solver_status=mres.solver_status,
            is_optimal=mres.is_optimal,
            is_feasible=mres.is_feasible,
            objective_value=mres.objective_value,
            best_bound=mres.best_bound,
            mip_gap=mres.mip_gap,
            runtime_sec=mres.runtime_sec,
            newly_covered_cells=val_rep.recomputed_newly_covered_cells,
            newly_covered_demand_weight=val_rep.recomputed_newly_covered_weight,
            recomputed_count_coverage_pct=recomp_count_pct,
            recomputed_weighted_coverage_pct=recomp_weighted_pct,
            run_bundle=bundle,
            validation_report=val_rep,
            validation_passed=val_rep.passed,
            warnings=opt_warnings,
        )

        meta.run_id = bundle.run_id
        meta.input_fingerprint = f"{master.dataset_fingerprint}|{cov_res.run_id}|{cand_mat_fp}"
        meta.output_fingerprint = _hash_text(f"{bundle.run_id}|{','.join(mres.selected_candidate_ids)}|{mres.objective_value}")
        meta.config_signature = stage_config_signature(cfg, stage)
        meta.warnings.extend(opt_warnings)
        meta.validation_passed = val_rep.passed
        meta.status = STATUS_COMPLETED_WITH_WARNINGS if meta.warnings else STATUS_COMPLETED
    except Exception as exc:
        meta.errors.append(str(exc))
        meta.validation_passed = False
        meta.status = STATUS_FAILED
        raise
    finally:
        meta.finish_time_utc = _utc_now()
        meta.runtime_sec = round(time.perf_counter() - t0, 4)


def _build_traceability_table(run: IntegratedWorkflowRun) -> pd.DataFrame:
    """
    Build complete lineage table tracing every selected candidate -> newly covered demand cell
    -> demand weight -> original grid cell -> baseline nearest station -> threshold & distance -> MCLP run.
    """
    master = run.master_data
    cov_res = run.coverage_result
    opt_res = run.optimization_result
    if master is None or cov_res is None or opt_res is None:
        return pd.DataFrame()

    cov_lookup = cov_res.evaluation.cell_results_df.set_index("cell_id").to_dict("index")
    cand_mat = run.distance_result.demand_to_candidate_matrix.matrix_km if run.distance_result else None
    assign_df = opt_res.run_bundle.demand_assignments_df
    newly = assign_df[assign_df["newly_covered"]].copy()

    rows: list[dict[str, Any]] = []
    for _, arow in newly.iterrows():
        cid_cell = str(arow["cell_id"])
        cinfo = cov_lookup.get(cid_cell, {})
        covering = [s.strip() for s in str(arow["covering_selected_candidates"]).split(",") if s.strip() and s.strip() != "None"]
        for cand_id in covering:
            cand_dist = (
                round(float(cand_mat.loc[cid_cell, cand_id]), 4)
                if cand_mat is not None and cid_cell in cand_mat.index and cand_id in cand_mat.columns
                else None
            )
            rows.append(
                {
                    "workflow_run_id": run.workflow_run_id,
                    "optimization_run_id": opt_res.run_id,
                    "selected_candidate_id": cand_id,
                    "newly_covered_cell_id": cid_cell,
                    "cell_latitude": cinfo.get("latitude"),
                    "cell_longitude": cinfo.get("longitude"),
                    "demand_weight_field": opt_res.weight_field,
                    "demand_weight": arow["demand_weight_used"],
                    "baseline_nearest_station": cinfo.get("nearest_station_id"),
                    "baseline_nearest_distance_km": cinfo.get("nearest_distance_km"),
                    "candidate_distance_km": cand_dist,
                    "coverage_threshold_km": opt_res.threshold_km,
                    "distance_method": opt_res.distance_method,
                    "data_provenance": "SYNTHETIC_PROTOTYPE + VERIFIED_GIS_GRID",
                }
            )
    return pd.DataFrame(rows)


def _build_recommendation_narrative(run: IntegratedWorkflowRun) -> str:
    """Build a transparent, factual narrative grounded strictly in verified workflow outputs."""
    master = run.master_data
    cov_res = run.coverage_result
    opt_res = run.optimization_result
    if master is None or cov_res is None or opt_res is None:
        return "Recommendation narrative unavailable until Coverage and Optimization stages complete."

    sel_list = ", ".join(opt_res.selected_candidate_ids) if opt_res.selected_candidate_ids else "None"
    base_cov = cov_res.metrics.count_coverage_pct
    base_w = cov_res.metrics.demand_weighted_coverage_pct
    opt_cov = opt_res.recomputed_count_coverage_pct
    opt_w = opt_res.recomputed_weighted_coverage_pct

    w_gain_txt = (
        f"from {base_w:.2f}% to {opt_w:.2f}% (+{opt_w - base_w:.2f} percentage points)"
        if base_w is not None and opt_w is not None
        else f"(count coverage {base_cov:.2f}% to {opt_cov:.2f}%)"
    )

    clu_txt = ""
    if run.clustering_result is not None:
        clu = run.clustering_result
        clu_txt = (
            f" Spatial clustering ({clu.algorithm}, {clu.clustering_mode} mode, run {clu.run_id}) "
            f"identified {clu.n_clusters} cluster(s)"
            + (f" and {clu.noise_count} noise cell(s)." if clu.noise_count > 0 else ".")
        )

    return (
        f"Under distance method '{opt_res.distance_method}' and service threshold R = {opt_res.threshold_km:g} km "
        f"with station budget P = {opt_res.station_budget_p} ({'exact' if opt_res.exact_station_count else 'at-most'}), "
        f"the PuLP MCLP solver ({opt_res.solver_name}, status: {opt_res.solver_status}, run {opt_res.run_id}) "
        f"selected {len(opt_res.selected_candidate_ids)} synthetic candidate site(s): {sel_list}. "
        f"These additions extend coverage to {opt_res.newly_covered_cells} previously uncovered grid cell(s) "
        f"carrying {opt_res.newly_covered_demand_weight:,.2f} synthetic demand weight ({opt_res.weight_field}), "
        f"increasing demand-weighted coverage {w_gain_txt}.{clu_txt} "
        f"All demand, station, and candidate records are SYNTHETIC prototypes and require real-world feasibility vetting."
    )


def _run_stage_reporting(run: IntegratedWorkflowRun) -> None:
    stage = "reporting"
    meta = run.stage_meta[stage]
    meta.status = STATUS_RUNNING
    meta.start_time_utc = _utc_now()
    meta.errors.clear()
    meta.warnings.clear()
    t0 = time.perf_counter()

    try:
        cv = validate_cross_stage_consistency(run)
        run.cross_validation = cv
        if not cv.passed:
            raise AnalysisValidationError(
                "Cross-stage consistency validation failed: " + "; ".join(cv.blocking_failures)
            )
        run.traceability_df = _build_traceability_table(run)
        run.recommendation_narrative = _build_recommendation_narrative(run)
        meta.run_id = _make_stage_run_id("RPT")
        meta.input_fingerprint = run.master_data.dataset_fingerprint if run.master_data else None
        meta.output_fingerprint = _hash_text(f"{run.workflow_run_id}|{meta.run_id}|{run.recommendation_narrative}")
        meta.config_signature = stage_config_signature(run.config, stage)
        meta.warnings.extend(cv.warnings)
        meta.validation_passed = True
        meta.status = STATUS_COMPLETED_WITH_WARNINGS if meta.warnings else STATUS_COMPLETED
    except Exception as exc:
        meta.errors.append(str(exc))
        meta.validation_passed = False
        meta.status = STATUS_FAILED
        raise
    finally:
        meta.finish_time_utc = _utc_now()
        meta.runtime_sec = round(time.perf_counter() - t0, 4)


def _mark_blocked_downstream(run: IntegratedWorkflowRun, failed_stage: str) -> None:
    for ds in _downstream_stages(failed_stage):
        meta = run.stage_meta[ds]
        meta.status = STATUS_BLOCKED
        meta.errors.append(f"Blocked because upstream stage '{failed_stage}' failed.")
        meta.validation_passed = False


def run_selected_stage(
    run: IntegratedWorkflowRun,
    stage_name: str,
    config: IntegratedWorkflowConfig | None = None,
    rerun_downstream: bool = False,
    master_override: MasterAnalysisDataset | None = None,
    road_graph: LocalRoadGraph | None = None,
) -> IntegratedWorkflowRun:
    """
    Execute a single workflow stage (and optionally all downstream dependents) with
    dependency checking, failure recovery, and duplicate-run locking.
    """
    if stage_name not in STAGE_ORDER:
        raise AnalysisValidationError(f"Unknown workflow stage '{stage_name}'.")

    if not _ACTIVE_RUN_LOCK.acquire(blocking=False):
        raise AnalysisValidationError("Another integrated workflow execution is already in progress.")

    try:
        if config is not None:
            cfg_warns = validate_workflow_config(config)
            detect_and_mark_stale_stages(run, config)
            run.config = config
            run.config_fingerprint = compute_config_fingerprint(config)
        else:
            cfg_warns = validate_workflow_config(run.config)

        # Verify upstream dependencies are satisfied
        for dep in STAGE_DEPENDENCIES.get(stage_name, ()):
            dep_status = run.stage_meta[dep].status
            if dep_status not in (STATUS_COMPLETED, STATUS_COMPLETED_WITH_WARNINGS):
                raise AnalysisValidationError(
                    f"Cannot run stage '{stage_name}' because dependency '{dep}' is '{dep_status}'."
                )

        stages_to_run = [stage_name] + (_downstream_stages(stage_name) if rerun_downstream else [])
        if not rerun_downstream:
            mark_downstream_stale(run, stage_name)

        for cur in stages_to_run:
            try:
                if cur == "data_validation":
                    _run_stage_data_validation(run, master_override=master_override)
                elif cur == "distance_similarity":
                    _run_stage_distance_similarity(run, road_graph=road_graph)
                elif cur == "clustering":
                    _run_stage_clustering(run)
                elif cur == "coverage":
                    _run_stage_coverage(run)
                elif cur == "optimization":
                    _run_stage_optimization(run, road_graph=road_graph)
                elif cur == "reporting":
                    _run_stage_reporting(run)
            except Exception:
                _mark_blocked_downstream(run, cur)
                run.overall_status = STATUS_FAILED
                run.cross_validation = validate_cross_stage_consistency(run)
                return run

        if cfg_warns:
            run.stage_meta[stage_name].warnings.extend(cfg_warns)

        run.cross_validation = validate_cross_stage_consistency(run)
        all_done = all(
            run.stage_meta[s].status in (STATUS_COMPLETED, STATUS_COMPLETED_WITH_WARNINGS)
            for s in STAGE_ORDER
        )
        if all_done and run.cross_validation.passed:
            has_w = any(run.stage_meta[s].status == STATUS_COMPLETED_WITH_WARNINGS for s in STAGE_ORDER)
            run.overall_status = STATUS_COMPLETED_WITH_WARNINGS if has_w else STATUS_COMPLETED
        elif any(run.stage_meta[s].status == STATUS_FAILED for s in STAGE_ORDER):
            run.overall_status = STATUS_FAILED
        else:
            run.overall_status = "PARTIAL"
        return run
    finally:
        _ACTIVE_RUN_LOCK.release()


def run_integrated_workflow(
    config: IntegratedWorkflowConfig | None = None,
    master_override: MasterAnalysisDataset | None = None,
    road_graph: LocalRoadGraph | None = None,
    progress_callback: Callable[[str, int, int], None] | None = None,
) -> IntegratedWorkflowRun:
    """
    Execute the complete 6-stage ChargeMap analytical pipeline end-to-end:
      1. Data Validation (MasterAnalysisDataset)
      2. Distance & Similarity Analysis
      3. Spatial Clustering
      4. Charging Coverage Analysis
      5. Optimal Charging Location (MCLP)
      6. Cross-Stage Validation, Traceability & Final Reporting
    """
    cfg = config or IntegratedWorkflowConfig()
    cfg_warns = validate_workflow_config(cfg)
    wf_id = _make_workflow_run_id()

    run = IntegratedWorkflowRun(
        workflow_run_id=wf_id,
        timestamp_utc=_utc_now(),
        config=cfg,
        config_fingerprint=compute_config_fingerprint(cfg),
        overall_status=STATUS_RUNNING,
        stage_meta=_init_stage_meta(wf_id),
    )

    if not _ACTIVE_RUN_LOCK.acquire(blocking=False):
        raise AnalysisValidationError("Another integrated workflow execution is already in progress.")

    try:
        total_steps = len(STAGE_ORDER)
        for idx, cur in enumerate(STAGE_ORDER, start=1):
            if progress_callback is not None:
                progress_callback(cur, idx, total_steps)
            try:
                if cur == "data_validation":
                    _run_stage_data_validation(run, master_override=master_override)
                    if cfg_warns:
                        run.stage_meta[cur].warnings.extend(cfg_warns)
                elif cur == "distance_similarity":
                    _run_stage_distance_similarity(run, road_graph=road_graph)
                elif cur == "clustering":
                    _run_stage_clustering(run)
                elif cur == "coverage":
                    _run_stage_coverage(run)
                elif cur == "optimization":
                    _run_stage_optimization(run, road_graph=road_graph)
                elif cur == "reporting":
                    _run_stage_reporting(run)
            except Exception:
                _mark_blocked_downstream(run, cur)
                run.overall_status = STATUS_FAILED
                run.cross_validation = validate_cross_stage_consistency(run)
                return run

        run.cross_validation = validate_cross_stage_consistency(run)
        has_w = any(run.stage_meta[s].status == STATUS_COMPLETED_WITH_WARNINGS for s in STAGE_ORDER)
        run.overall_status = STATUS_COMPLETED_WITH_WARNINGS if has_w else STATUS_COMPLETED
        return run
    finally:
        _ACTIVE_RUN_LOCK.release()
