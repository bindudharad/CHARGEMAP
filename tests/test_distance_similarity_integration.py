"""Integration tests for Distance & Similarity Analysis Studio using real ChargeMap data."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest

from src.analysis.distance_matrix_service import (
    build_distance_matrix,
    extract_nearest_targets_from_matrix,
)
from src.analysis.distance_similarity_service import (
    analyze_distance_pair,
    analyze_similarity_pair,
    build_manual_location_record,
    find_nearest_targets_for_cell,
    generate_distance_matrix_payload,
    generate_similarity_matrix_payload,
    load_analysis_workspace,
)
from src.analysis.similarity_engine import find_analytical_similarity_cases
from src.visualization.distance_similarity_charts import (
    distance_comparison_bar_chart,
    distance_matrix_heatmap,
    pearson_feature_pair_scatter,
    similarity_matrix_heatmap,
    similarity_profile_comparison_chart,
    similarity_vs_distance_scatter,
)
from src.visualization.distance_similarity_map import (
    build_distance_pair_map,
    build_similarity_profile_map,
)
from src.visualization.overview_metrics import collect_overview_payload

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_real_project_distance_and_nearest_station() -> None:
    ws = load_analysis_workspace()
    assert ws.demand_df is not None and len(ws.demand_df) == 315
    assert ws.stations_df is not None and len(ws.stations_df) == 12
    assert ws.candidates_df is not None and len(ws.candidates_df) == 40
    assert len(ws.available_features) == 7

    top_cell = str(ws.demand_df.sort_values("demand_score", ascending=False).iloc[0]["cell_id"])
    nearest = find_nearest_targets_for_cell(ws, top_cell, "Charging Station (SYNTHETIC)", method="haversine")
    assert len(nearest) == 12
    assert nearest["haversine_km"].is_monotonic_increasing
    assert np.all(np.isfinite(nearest[["haversine_km", "euclidean_km", "manhattan_km"]].to_numpy()))

    nearest_stn_id = str(nearest.iloc[0]["target_id"])
    pair = analyze_distance_pair(
        ws,
        origin_category="Demand Grid Cell",
        origin_id=top_cell,
        dest_category="Charging Station (SYNTHETIC)",
        dest_id=nearest_stn_id,
        include_road=True,
        allow_road_network=False,
    )

    comp_df = pair["comparison_df"]
    assert list(comp_df["method"]) == ["Haversine", "Euclidean", "Manhattan", "Road network"]
    for mname in ("Haversine", "Euclidean", "Manhattan"):
        row = comp_df[comp_df["method"] == mname].iloc[0]
        assert row["availability"] == "Available"
        assert np.isfinite(row["distance_km"])
        assert row["distance_km"] >= 0.0

    road_row = comp_df[comp_df["method"] == "Road network"].iloc[0]
    assert road_row["availability"] == "Unavailable"
    assert pd.isna(road_row["distance_km"])
    assert pair["detour_ratio"] is None

    csv_df = pd.read_csv(io.BytesIO(pair["csv_bytes"]))
    for col in ("origin_id", "destination_id", "method", "distance_km", "unit", "status", "data_provenance"):
        assert col in csv_df.columns
    assert len(csv_df) == 4

    # Manual coordinate override also validates cleanly
    man_orig = build_manual_location_record("M1", 13.3401, 77.1006)
    man_dest = build_manual_location_record("M2", 13.3501, 77.1106)
    man_pair = analyze_distance_pair(
        ws,
        origin_category="Manual Coordinates",
        origin_id="M1",
        dest_category="Manual Coordinates",
        dest_id="M2",
        include_road=False,
        origin_override=man_orig,
        dest_override=man_dest,
    )
    assert man_pair["haversine"].distance_km > 1.4

    fig_bar = distance_comparison_bar_chart(comp_df)
    assert len(fig_bar.data) == 1
    fmap = build_distance_pair_map(
        origin=pair["origin"],
        destination=pair["destination"],
        selected_method="Manhattan",
        distance_km=pair["manhattan"].distance_km,
        boundary_gdf=ws.boundary.gdf_wgs84 if ws.boundary else None,
        grid_gdf=ws.grid_gdf,
        roads_gdf=ws.roads_gdf,
        stations_gdf=ws.stations_gdf,
        manhattan_res=pair["manhattan"],
        road_res=pair["road_network"],
    )
    assert fmap is not None


def test_real_project_matrices_and_similarity_workflows() -> None:
    ws = load_analysis_workspace()
    assert ws.demand_df is not None and ws.stations_df is not None and ws.candidates_df is not None

    subset_cells = ws.demand_df.sort_values("demand_score", ascending=False).head(10)
    # Mode A: cells vs stations
    dmat_a = generate_distance_matrix_payload(
        origins_df=subset_cells,
        destinations_df=ws.stations_df,
        origin_id_col="cell_id",
        dest_id_col="station_id",
        method="euclidean",
        unit="km",
    )
    assert dmat_a["matrix_df"].shape == (10, 12)
    assert np.all(np.isfinite(dmat_a["matrix_df"].to_numpy()))

    # Mode B: cells vs candidates
    dmat_b = build_distance_matrix(
        origins_df=subset_cells,
        destinations_df=ws.candidates_df,
        origin_id_col="cell_id",
        dest_id_col="candidate_id",
        method="manhattan",
        unit="km",
    )
    assert dmat_b["matrix_df"].shape == (10, 40)

    nearest_from_mat = extract_nearest_targets_from_matrix(
        dmat_a["matrix_df"], method_label="Euclidean", include_second_nearest=True
    )
    assert len(nearest_from_mat["ranking_df"]) == 10
    assert "second_nearest_id" in nearest_from_mat["ranking_df"].columns

    dmat_csv = pd.read_csv(io.BytesIO(dmat_a["csv_bytes"]))
    assert "cell_id" in dmat_csv.columns
    assert "data_provenance" in dmat_csv.columns
    assert len(dmat_csv) == 10
    assert len(distance_matrix_heatmap(dmat_a["matrix_df"], "Euclidean").data) == 1

    cell_a = str(subset_cells.iloc[0]["cell_id"])
    cell_b = str(subset_cells.iloc[5]["cell_id"])
    sim_pair = analyze_similarity_pair(
        demand_df=ws.demand_df,
        cell_a_id=cell_a,
        cell_b_id=cell_b,
        feature_cols=ws.available_features,
        method="cosine",
        standardize="zscore",
        missing_policy="median_impute",
        top_n=8,
    )
    assert sim_pair["similarity"].valid is True
    assert -1.0 <= (sim_pair["similarity"].score or 0.0) <= 1.0
    assert np.isfinite(sim_pair["geo_distance_km"])
    assert len(sim_pair["ranked_similar_df"]) == 8

    sim_csv = pd.read_csv(io.BytesIO(sim_pair["csv_bytes"]))
    for col in ("cell_a_id", "cell_b_id", "feature", "cell_a_raw", "cell_b_raw", "cosine_score", "pearson_r", "geo_haversine_km", "status", "data_provenance"):
        assert col in sim_csv.columns

    fig_prof = similarity_profile_comparison_chart(sim_pair["feature_comparison_df"], cell_a, cell_b, use_standardized=True)
    assert len(fig_prof.data) == 2
    fig_pear = pearson_feature_pair_scatter(
        sim_pair["feature_comparison_df"],
        cell_a,
        cell_b,
        correlation_r=sim_pair["pearson_result"].score,
        use_standardized=True,
    )
    assert len(fig_pear.data) >= 1
    fig_scat = similarity_vs_distance_scatter(sim_pair["ranked_similar_df"], cell_a, "Cosine")
    assert len(fig_scat.data) >= 1

    sim_map = build_similarity_profile_map(
        reference_id=cell_a,
        comparable_ids=[cell_b],
        demand_df=ws.demand_df,
        boundary_gdf=ws.boundary.gdf_wgs84 if ws.boundary else None,
        grid_gdf=ws.grid_gdf,
    )
    assert sim_map is not None

    cases = find_analytical_similarity_cases(ws.demand_df, ws.available_features)
    assert "distant_similar" in cases
    assert cases["distant_similar"]["geo_distance_km"] >= 3.0

    smat_payload = generate_similarity_matrix_payload(
        subset_df=subset_cells,
        feature_cols=ws.available_features,
        method="pearson",
        standardize="none",
    )
    assert smat_payload["matrix_df"].shape == (10, 10)
    assert np.all(np.isfinite(smat_payload["matrix_df"].to_numpy()))
    smat_csv = pd.read_csv(io.BytesIO(smat_payload["csv_bytes"]))
    assert "cell_id" in smat_csv.columns
    assert "data_provenance" in smat_csv.columns
    assert len(similarity_matrix_heatmap(smat_payload["matrix_df"], "Pearson").data) == 1


def test_overview_routes_and_streamlit_page_renders_cleanly() -> None:
    payload = collect_overview_payload()
    assert payload["module_availability"]["distance_analysis"] is True
    assert payload["module_availability"]["similarity_analysis"] is True
    assert payload["routes"]["distance_similarity"].endswith("/Distance_Similarity_Analysis")

    at = AppTest.from_file(
        str(PROJECT_ROOT / "pages" / "04_Distance_Similarity_Analysis.py"),
        default_timeout=40,
    )
    at.run()
    assert not at.exception
    metric_values = [m.value for m in at.metric]
    assert "315" in metric_values
    assert "12" in metric_values
    assert "40" in metric_values
    assert "EPSG:32643" in metric_values
    assert len(at.tabs) == 5

    # Trigger interactive matrix generation buttons
    at.button(key="btn_gen_dmat").click().run()
    assert not at.exception
    at.button(key="btn_gen_smat").click().run()
    assert not at.exception
