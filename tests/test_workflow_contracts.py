"""Tests verifying inter-stage typed data contracts and lineage preservation across all 6 workflow stages."""

from __future__ import annotations

from src.workflow import (
    STAGE_ORDER,
    IntegratedWorkflowConfig,
    run_integrated_workflow,
)


def test_workflow_contracts_propagate_ids_fingerprints_and_assumptions() -> None:
    cfg = IntegratedWorkflowConfig(
        distance_method="euclidean",
        coverage_threshold_km=1.8,
        weight_field="demand_score",
        clustering_algorithm="K-Means",
        clustering_mode="combined",
        clustering_k=4,
        station_budget_p=4,
    )
    run = run_integrated_workflow(cfg)

    assert run.master_data is not None
    master_fp = run.master_data.dataset_fingerprint
    assert all(stage in run.stage_meta for stage in STAGE_ORDER)
    assert all(run.stage_meta[s].validation_passed for s in STAGE_ORDER)
    assert all(run.stage_meta[s].parent_workflow_run_id == run.workflow_run_id for s in STAGE_ORDER)

    # Distance contract
    dist_res = run.distance_result
    assert dist_res is not None
    assert dist_res.master_fingerprint == master_fp
    assert dist_res.distance_method == "euclidean"
    assert dist_res.demand_to_station_matrix.matrix_km.shape == (
        len(run.master_data.grid_demand_gdf),
        len(run.master_data.stations_gdf),
    )
    assert dist_res.demand_to_candidate_matrix.matrix_km.shape == (
        len(run.master_data.grid_demand_gdf),
        len(run.master_data.candidates_gdf),
    )

    # Similarity contract
    sim_res = run.similarity_result
    assert sim_res is not None
    assert sim_res.master_fingerprint == master_fp
    assert sim_res.reference_cell_id in dist_res.origin_ids
    assert len(sim_res.ranked_similar_df) == 10

    # Clustering contract
    clu_res = run.clustering_result
    assert clu_res is not None
    assert clu_res.master_fingerprint == master_fp
    assert clu_res.cell_ids == list(run.master_data.grid_demand_gdf["cell_id"].astype(str))
    assert clu_res.n_clusters == 4
    assert len(clu_res.interpretations) == 4

    # Coverage contract consumes Distance & Clustering run IDs
    cov_res = run.coverage_result
    assert cov_res is not None
    assert cov_res.master_fingerprint == master_fp
    assert cov_res.distance_run_id == dist_res.run_id
    assert cov_res.clustering_run_id == clu_res.run_id
    assert cov_res.distance_method == "euclidean"
    assert cov_res.threshold_km == 1.8
    assert cov_res.cluster_coverage_df is not None

    # Optimization contract consumes Coverage run ID & shared assumptions
    opt_res = run.optimization_result
    assert opt_res is not None
    assert opt_res.master_fingerprint == master_fp
    assert opt_res.coverage_run_id == cov_res.run_id
    assert opt_res.distance_method == "euclidean"
    assert opt_res.threshold_km == 1.8
    assert opt_res.weight_field == "demand_score"
    assert opt_res.validation_passed is True
    assert len(opt_res.selected_candidate_ids) <= 4

    # Traceability & narrative populated
    assert run.traceability_df is not None
    assert len(run.traceability_df) >= opt_res.newly_covered_cells
    assert "SYNTHETIC" in run.recommendation_narrative
    assert run.cross_validation is not None and run.cross_validation.passed is True
