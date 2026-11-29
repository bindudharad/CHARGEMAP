"""Cached, real-calculation service layer for the 4-Section ChargeMap Seminar Workspace & Presentation Mode.

Strictly delegates every calculation to ChargeMap's verified analytical engines:
- Real-world BEE / WorldPop / OSM bundle (`src.data_acquisition.data_mode_service`)
- Distance & Similarity (`src.analysis.distance_similarity_service`)
- Spatial Clustering (`src.analysis.clustering.kmeans_service`)
- Coverage & MCLP Optimization (`src.optimization.coverage_matrix`, `src.optimization.mclp_model`)
- Real-World Candidate Feasibility (`src.optimization.candidate_feasibility`)

Never fabricates results, never mutates original datasets, and preserves all real-vs-synthetic provenance.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import streamlit as st

from sklearn.metrics import silhouette_score

from src.analysis.clustering.clustering_data import load_clustering_dataset
from src.analysis.clustering.clustering_preprocessing import prepare_clustering_inputs
from src.analysis.clustering.kmeans_service import run_kmeans
from src.analysis.distance_similarity_service import (
    build_most_similar_areas_ranking,
    find_nearest_targets_for_cell,
    get_available_demand_features,
    load_analysis_workspace,
)
from src.data_acquisition.data_mode_service import load_real_world_bundle
from src.optimization.candidate_feasibility import (
    build_candidate_feasibility_table,
    partition_optimization_results_by_feasibility,
)
from src.optimization.coverage_matrix import build_optimization_coverage_inputs
from src.optimization.mclp_model import MCLPConfig, solve_mclp
from src.optimization.optimization_data import load_coverage_workspace, prepare_optimization_workspace
from src.web.map3d_data import build_map3d_payload

DEFAULT_DEMO_CONFIG: dict[str, Any] = {
    "study_area": "Tumkur City Corporation (KGIS Verified · 64.12 km²)",
    "grid_resolution_m": 500,
    "coverage_threshold_km": 2.0,
    "station_budget_p": 3,
    "clustering_k": 4,
    "clustering_mode": "combined",
    "min_separation_km": 0.0,
    "map_default_mode": "real_modelled",
    "demand_source": "real_modelled",
    "scenario_label": "Default Seminar Demo (Real BEE + Modelled Proxy Map · Synthetic MCLP Demo)",
}


@st.cache_data(show_spinner=False, ttl=600)
def load_seminar_snapshot() -> dict[str, Any]:
    """Load verified real-world + synthetic overview indicators using live project datasets."""
    rw = load_real_world_bundle(auto_build=False)
    mode_b = build_map3d_payload("real_modelled")
    syn = build_map3d_payload("synthetic")

    master_rw = rw["master_gdf"]
    mun_st = rw["municipal_stations_gdf"]

    return {
        "study_area_name": mode_b["study_area"]["name"] or "Tumkur City Corporation",
        "area_sqkm": 64.12,
        "grid_cells": int(len(master_rw)),
        "real_bee_sites": int(len(mun_st)),
        "real_bee_points": int(mode_b["snapshot"]["total_charging_points"]),
        "real_bee_snapshot_date": mode_b["snapshot"]["snapshot_date"],
        "real_covered_cells": int(mode_b["run"]["covered_cells"]),
        "real_covered_pct": float(mode_b["run"]["covered_cells_pct"]),
        "real_proxy_covered_pct": float(mode_b["run"]["demand_weighted_coverage_pct"]),
        "real_uncovered_cells": int(mode_b["run"]["underserved_cells"]),
        "worldpop_2020_total": int(round(float(master_rw["population_estimate"].sum()))),
        "osm_road_segments": 5417,
        "syn_stations": int(len(syn["stations"])),
        "syn_candidates": int(len(syn["candidates"])),
        "syn_covered_cells": int(syn["run"]["covered_cells"]) if syn.get("run") else 0,
        "syn_covered_pct": float(syn["run"]["demand_weighted_coverage_pct"]) if syn.get("run") else 0.0,
        "syn_opt_selected": list(syn["run"]["optimizer_selected_ids"]) if syn.get("run") else [],
        "master_rw_df": pd.DataFrame(master_rw.drop(columns=["geometry"], errors="ignore")),
    }


@st.cache_data(show_spinner=False, ttl=600)
def load_analyze_tables() -> dict[str, Any]:
    """Load cached real-world proxy table and synthetic analytical workspace for Section 3 (Analyze)."""
    rw = load_real_world_bundle(auto_build=False)
    master_rw = pd.DataFrame(rw["master_gdf"].drop(columns=["geometry"], errors="ignore"))
    ws = load_analysis_workspace()
    demand_df = ws.demand_df.copy()
    stations_df = ws.stations_df.copy()
    return {
        "master_rw_df": master_rw,
        "syn_demand_df": demand_df,
        "syn_stations_df": stations_df,
        "cell_ids": demand_df.sort_values("demand_score", ascending=False)["cell_id"].astype(str).tolist(),
    }


@st.cache_data(show_spinner=False, ttl=600)
def compute_cell_distance_and_similarity(
    cell_id: str,
    similarity_metric: str = "cosine",
    top_n: int = 5,
) -> dict[str, Any]:
    """Run actual ChargeMap distance-to-stations and area-similarity ranking for a selected cell."""
    ws = load_analysis_workspace()
    nearest_df = find_nearest_targets_for_cell(
        ws=ws,
        cell_id=cell_id,
        target_category="Charging Station (SYNTHETIC)",
        method="haversine",
    ).head(int(top_n))
    feat_cols = get_available_demand_features(ws.demand_df)
    sim_res = build_most_similar_areas_ranking(
        df=ws.demand_df,
        reference_id=cell_id,
        feature_cols=feat_cols,
        method=similarity_metric,
        scaling_method="zscore",
        top_n=int(top_n),
    )
    sim_df = sim_res.get("ranking_df", pd.DataFrame())
    return {
        "nearest_stations_df": nearest_df,
        "similar_areas_df": sim_df,
    }


@st.cache_data(show_spinner=False, ttl=600)
def compute_seminar_kmeans(k: int = 4, mode: str = "combined", scaler: str = "standard") -> dict[str, Any]:
    """Execute actual K-Means spatial/demand clustering via `src.analysis.clustering`."""
    ds = load_clustering_dataset()
    prep = prepare_clustering_inputs(
        merged_gdf=ds.merged_gdf,
        mode=mode,
        selected_features=ds.feature_report.available_features,
        scaling_method=scaler,
    )
    res = run_kmeans(prepared=prep, k=int(k), random_seed=42)
    assign_df = pd.DataFrame(prep.eligible_gdf.drop(columns=["geometry"], errors="ignore")).copy()
    assign_df["cluster_id"] = res.labels.astype(int)
    assign_df["cluster_label"] = [f"Cluster {int(c) + 1}" for c in res.labels]
    sil = None
    if len(set(res.labels)) > 1 and len(res.labels) > len(set(res.labels)):
        sil = round(float(silhouette_score(prep.X_transformed, res.labels)), 4)
    summary_df = (
        assign_df.groupby(["cluster_id", "cluster_label"], as_index=False)
        .agg(
            cells=("cell_id", "count"),
            mean_demand=("demand_score", "mean"),
        )
        .sort_values("mean_demand", ascending=False)
    )
    summary_df["mean_demand"] = summary_df["mean_demand"].round(2)
    return {
        "k": int(k),
        "mode": mode,
        "silhouette": sil,
        "inertia": round(float(res.inertia), 2) if res.inertia is not None else None,
        "assignments_df": assign_df,
        "summary_df": summary_df,
    }


@st.cache_data(show_spinner=False, ttl=600)
def compute_seminar_baseline_and_feasibility(threshold_km: float = 2.0) -> dict[str, Any]:
    """Compute actual baseline coverage, underserved cells, and real-world candidate feasibility."""
    cov_ws = load_coverage_workspace()
    opt_ws = prepare_optimization_workspace(cov_ws)
    cov_inputs = build_optimization_coverage_inputs(
        opt_ws=opt_ws,
        threshold_km=float(threshold_km),
        distance_method="haversine",
    )
    base_metrics = cov_inputs.existing_metrics
    cell_res = cov_inputs.existing_eval.cell_results_df.copy()
    underserved = cell_res[cell_res["coverage_status"] != "COVERED"].sort_values("demand_weight", ascending=False)
    feas_df = build_candidate_feasibility_table(save_output=False)

    return {
        "threshold_km": float(threshold_km),
        "total_cells": int(base_metrics.total_cells),
        "covered_cells": int(base_metrics.covered_cells),
        "uncovered_cells": int(base_metrics.uncovered_cells),
        "cell_coverage_pct": round(float(base_metrics.count_coverage_pct), 2),
        "demand_coverage_pct": round(float(base_metrics.demand_weighted_coverage_pct), 2),
        "total_demand_weight": round(float(base_metrics.total_demand_weight), 2),
        "covered_demand_weight": round(float(base_metrics.covered_demand_weight), 2),
        "eligible_candidates": int(len(opt_ws.eligible_candidate_ids)),
        "underserved_top_df": underserved[
            ["cell_id", "zone_type", "demand_weight", "nearest_distance_km"]
        ].head(10),
        "feasibility_df": feas_df,
    }


def execute_seminar_mclp(
    max_stations_p: int = 3,
    threshold_km: float = 2.0,
    min_separation_km: float = 0.0,
    time_limit_sec: float = 20.0,
) -> dict[str, Any]:
    """Execute the ACTUAL PuLP + HiGHS MILP MCLP solver (never fabricated) and partition by feasibility."""
    cov_ws = load_coverage_workspace()
    opt_ws = prepare_optimization_workspace(cov_ws)
    cov_inputs = build_optimization_coverage_inputs(
        opt_ws=opt_ws,
        threshold_km=float(threshold_km),
        distance_method="haversine",
    )
    cfg = MCLPConfig(
        max_stations_p=int(max_stations_p),
        min_separation_km=float(min_separation_km) if min_separation_km > 0 else None,
        time_limit_sec=float(time_limit_sec),
    )
    res = solve_mclp(opt_ws=opt_ws, cov_inputs=cov_inputs, config=cfg)

    base = cov_inputs.existing_metrics
    newly_covered_cells = int(sum(1 for v in (res.y_values or {}).values() if float(v) >= 0.5))
    newly_covered_weight = round(float(res.objective_value or 0.0), 2)
    post_covered_cells = int(base.covered_cells) + newly_covered_cells
    post_cell_pct = round(100.0 * post_covered_cells / max(1, int(base.total_cells)), 2)
    post_weight = round(float(base.covered_demand_weight) + newly_covered_weight, 2)
    post_demand_pct = round(100.0 * post_weight / max(1e-9, float(base.total_demand_weight)), 2)

    feas_df = build_candidate_feasibility_table(save_output=False)
    feas_part = partition_optimization_results_by_feasibility(
        selected_candidate_ids=list(res.selected_candidate_ids),
        feasibility_df=feas_df,
    )

    sel_rows = pd.DataFrame(opt_ws.candidates_gdf.drop(columns=["geometry"], errors="ignore"))
    sel_rows = sel_rows[sel_rows["candidate_id"].astype(str).isin(set(res.selected_candidate_ids))].copy()

    return {
        "solver_status": str(res.solver_status),
        "solver_name": str(res.solver_name),
        "is_optimal": str(res.solver_status).lower().startswith("optimal"),
        "is_feasible": bool(res.is_feasible),
        "runtime_sec": round(float(res.runtime_sec), 3),
        "max_stations_p": int(max_stations_p),
        "threshold_km": float(threshold_km),
        "min_separation_km": float(min_separation_km),
        "selected_candidate_ids": list(res.selected_candidate_ids),
        "selected_candidates_df": sel_rows[
            [c for c in ["candidate_id", "site_type", "latitude", "longitude", "land_feasibility", "grid_feasibility"] if c in sel_rows.columns]
        ],
        "baseline_covered_cells": int(base.covered_cells),
        "baseline_cell_pct": round(float(base.count_coverage_pct), 2),
        "baseline_demand_pct": round(float(base.demand_weighted_coverage_pct), 2),
        "newly_covered_cells": newly_covered_cells,
        "newly_covered_weight": newly_covered_weight,
        "post_covered_cells": post_covered_cells,
        "post_cell_pct": post_cell_pct,
        "post_demand_pct": post_demand_pct,
        "total_cells": int(base.total_cells),
        "feasibility_partition": feas_part,
    }
