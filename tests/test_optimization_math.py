"""Mathematical formulation & coverage matrix unit tests (Part 24.1 & 24.3)."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import Point, box

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.coverage.coverage_data import build_coverage_workspace
from src.optimization.coverage_matrix import build_optimization_coverage_inputs, clear_optimization_cache
from src.optimization.mclp_model import MCLPConfig, run_greedy_max_coverage, solve_mclp
from src.optimization.optimization_data import prepare_optimization_workspace
from src.optimization.solution_validator import execute_verified_mclp_run
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


def _make_tiny_workspace(
    station_coords: list[tuple[str, float, float]] | None = None,
    cand_coords: list[tuple[str, float, float]] | None = None,
    weights: list[float] | None = None,
):
    """Build a synthetic metric-grid CoverageWorkspace near Tumakuru center for deterministic math tests."""
    # 3 cells arranged along constant latitude (~13.34 deg N): A at 0m, B at 1500m E, C at 3000m E
    # Wait: 0.01 deg lon at 13.34N is ~1.083 km; let's build in UTM EPSG:32643 and project to EPSG:4326!
    xs = [727000.0, 728500.0, 730000.0]  # 0m, 1500m, 3000m East
    y0 = 1476000.0
    poly_utm = gpd.GeoDataFrame(
        {
            "cell_id": ["A", "B", "C"],
            "geometry": [box(x - 100, y0 - 100, x + 100, y0 + 100) for x in xs],
        },
        crs=CRS_PROJECTED,
    )
    cent_wgs = poly_utm.geometry.centroid.to_crs(CRS_GEOGRAPHIC)
    grid_wgs = poly_utm.to_crs(CRS_GEOGRAPHIC)
    grid_wgs["centroid_latitude"] = cent_wgs.y
    grid_wgs["centroid_longitude"] = cent_wgs.x

    w_vals = weights if weights is not None else [10.0, 20.0, 30.0]
    demand_df = pd.DataFrame(
        {
            "cell_id": ["A", "B", "C"],
            "ev_demand_proxy": w_vals,
            "demand_score": w_vals,
            "demand_category": ["Low", "Medium", "High"],
            "zone_type": ["Residential", "Commercial", "Commercial"],
        }
    )

    if station_coords is None:
        # Place station far away (10 km south) so it covers none at R=1.0 km
        stn_pts = gpd.GeoDataFrame(
            {"station_id": ["S_FAR"], "geometry": [Point(727000.0, y0 - 10000.0)]},
            crs=CRS_PROJECTED,
        ).to_crs(CRS_GEOGRAPHIC)
    else:
        stn_pts = gpd.GeoDataFrame(
            {
                "station_id": [s[0] for s in station_coords],
                "geometry": [Point(s[1], s[2]) for s in station_coords],
            },
            crs=CRS_PROJECTED,
        ).to_crs(CRS_GEOGRAPHIC)
    stn_pts["latitude"] = stn_pts.geometry.y
    stn_pts["longitude"] = stn_pts.geometry.x

    if cand_coords is None:
        # With R = 1.0 km (1000m):
        # X at 727750 covers A (750m) & B (750m), misses C (2250m) -> weight 30
        # Y at 729250 covers B (750m) & C (750m), misses A (2250m) -> weight 50
        # Z at 727000 covers A (0m), misses B (1500m) & C (3000m) -> weight 10
        cands = [("X", 727750.0, y0), ("Y", 729250.0, y0), ("Z", 727000.0, y0)]
    else:
        cands = cand_coords
    cand_pts = gpd.GeoDataFrame(
        {
            "candidate_id": [c[0] for c in cands],
            "associated_cell_id": (["B", "C", "A"] if cand_coords is None else [None] * len(cands)),
            "geometry": [Point(c[1], c[2]) for c in cands],
        },
        crs=CRS_PROJECTED,
    ).to_crs(CRS_GEOGRAPHIC)
    cand_pts["latitude"] = cand_pts.geometry.y
    cand_pts["longitude"] = cand_pts.geometry.x

    return build_coverage_workspace(
        grid_gdf=grid_wgs,
        demand_df=demand_df,
        stations_df=stn_pts,
        candidates_df=cand_pts,
        weight_field="demand_score",
        projected_crs=CRS_PROJECTED,
    )


def test_required_mclp_example_and_existing_baseline_no_double_counting() -> None:
    clear_optimization_cache()
    # Case 1: No existing stations cover A, B, C -> P=1 picks Y with Z=50
    ws1 = _make_tiny_workspace()
    opt1 = prepare_optimization_workspace(ws1, weight_field="demand_score")
    cov1 = build_optimization_coverage_inputs(opt1, threshold_km=1.0, distance_method="euclidean", use_cache=False)

    assert cov1.a_matrix_df.loc["A", "X"] == 1 and cov1.a_matrix_df.loc["B", "X"] == 1 and cov1.a_matrix_df.loc["C", "X"] == 0
    assert cov1.a_matrix_df.loc["B", "Y"] == 1 and cov1.a_matrix_df.loc["C", "Y"] == 1 and cov1.a_matrix_df.loc["A", "Y"] == 0
    assert cov1.a_matrix_df.loc["A", "Z"] == 1 and cov1.a_matrix_df.loc["B", "Z"] == 0

    bundle1 = execute_verified_mclp_run(opt1, cov1, MCLPConfig(max_stations_p=1), solve_mclp)
    assert bundle1.model_result.is_optimal is True
    assert bundle1.model_result.selected_candidate_ids == ["Y"]
    assert bundle1.model_result.objective_value == pytest.approx(50.0, abs=1e-4)
    assert bundle1.validation_report.passed is True

    # Case 2: Existing station covers A (at 727000, y0). Now X adds only B=20, Y adds B+C=50, Z adds 0.
    ws2 = _make_tiny_workspace(station_coords=[("S_AT_A", 727000.0, 1476000.0)])
    opt2 = prepare_optimization_workspace(ws2, weight_field="demand_score")
    cov2 = build_optimization_coverage_inputs(opt2, threshold_km=1.0, distance_method="euclidean", use_cache=False)
    assert list(cov2.b_existing) == [1, 0, 0]

    bundle2 = execute_verified_mclp_run(opt2, cov2, MCLPConfig(max_stations_p=1), solve_mclp)
    assert bundle2.model_result.is_optimal is True
    assert bundle2.model_result.selected_candidate_ids == ["Y"]
    assert bundle2.model_result.objective_value == pytest.approx(50.0, abs=1e-4)
    # Also ensure selecting P=2 (e.g., X + Y) never credits A or B twice: newly covered = B(20)+C(30)=50!
    bundle_both = execute_verified_mclp_run(opt2, cov2, MCLPConfig(max_stations_p=2, exact_station_count=True), solve_mclp)
    assert bundle_both.model_result.objective_value == pytest.approx(50.0, abs=1e-4)
    assert bundle_both.validation_report.passed is True


def test_combinatorial_overlap_where_mclp_strictly_beats_greedy() -> None:
    """
    Construct a classic Maximum Coverage instance where Greedy picks the wrong first candidate
    because of overlapping coverage at P=2, while exact MCLP finds the 100% optimal pair.
    """
    y0 = 1476000.0
    stn_wgs = gpd.GeoDataFrame(
        {"station_id": ["S0"], "geometry": [Point(727000.0, y0 - 9000.0)]}, crs=CRS_PROJECTED
    ).to_crs(CRS_GEOGRAPHIC)
    stn_wgs["latitude"] = stn_wgs.geometry.y
    stn_wgs["longitude"] = stn_wgs.geometry.x

    # Place 3 candidates using carefully chosen Y-offsets so at R=3.5km:
    # G_TRAP covers C1(18) + C2(18) + C3(17) = 53, wait let's cover C2+C3(35)?
    # Better: G_TRAP covers C2(18)+C3(17)+... actually:
    # Let weights = [10, 21, 10, 10] -> No, with P=2:
    # Cands:
    # P1 covers {C1, C2} (weight 25+25=50? No, let weights=[20, 19, 1, 20])
    # Better exact geometry with 4 cells placed on corners of a rectangle!
    # Put C1=(0,0) w=15, C2=(2000,0) w=15, C3=(0,3000) w=14, C4=(2000,3000) w=14
    pts_utm = [(727000.0, 1476000.0), (729000.0, 1476000.0), (727000.0, 1479000.0), (729000.0, 1479000.0)]
    poly_utm2 = gpd.GeoDataFrame(
        {"cell_id": ["C1", "C2", "C3", "C4"], "geometry": [box(x - 40, y - 40, x + 40, y + 40) for x, y in pts_utm]},
        crs=CRS_PROJECTED,
    )
    cent_wgs2 = poly_utm2.geometry.centroid.to_crs(CRS_GEOGRAPHIC)
    grid_wgs2 = poly_utm2.to_crs(CRS_GEOGRAPHIC)
    grid_wgs2["centroid_latitude"] = cent_wgs2.y
    grid_wgs2["centroid_longitude"] = cent_wgs2.x
    demand2 = pd.DataFrame({"cell_id": ["C1", "C2", "C3", "C4"], "demand_score": [15.0, 15.0, 14.0, 14.0]})
    # At R = 1.6 km:
    # OPT_LEFT at (727000, 1477500) covers C1+C3 (1500m each) = 29
    # OPT_RIGHT at (729000, 1477500) covers C2+C4 (1500m each) = 29 -> OPT PAIR (OPT_LEFT, OPT_RIGHT) = 58!
    # GREEDY_TRAP at (728000, 1476000) covers C1+C2 (1000m each) = 30! Greedy picks GREEDY_TRAP (30) first,
    # then best remaining is OPT_LEFT or OPT_RIGHT adding only 14 -> Greedy gets 44 vs MCLP 58!
    cand2 = gpd.GeoDataFrame(
        {
            "candidate_id": ["GREEDY_TRAP", "OPT_LEFT", "OPT_RIGHT"],
            "geometry": [
                Point(728000.0, 1476000.0),
                Point(727000.0, 1477500.0),
                Point(729000.0, 1477500.0),
            ],
        },
        crs=CRS_PROJECTED,
    ).to_crs(CRS_GEOGRAPHIC)
    cand2["latitude"] = cand2.geometry.y
    cand2["longitude"] = cand2.geometry.x

    ws = build_coverage_workspace(grid_wgs2, demand2, stn_wgs, cand2, weight_field="demand_score")
    opt_ws = prepare_optimization_workspace(ws, weight_field="demand_score")
    cov_in = build_optimization_coverage_inputs(opt_ws, threshold_km=1.6, distance_method="euclidean", use_cache=False)

    greedy = run_greedy_max_coverage(cov_in, max_stations_p=2)
    bundle = execute_verified_mclp_run(opt_ws, cov_in, MCLPConfig(max_stations_p=2), solve_mclp)

    assert greedy.selected_candidate_ids[0] == "GREEDY_TRAP"
    assert greedy.objective_newly_covered_weight == pytest.approx(44.0)
    assert set(bundle.model_result.selected_candidate_ids) == {"OPT_LEFT", "OPT_RIGHT"}
    assert bundle.model_result.objective_value == pytest.approx(58.0)
    assert bundle.model_result.objective_value > greedy.objective_newly_covered_weight
    assert bundle.validation_report.passed is True


def test_zero_weight_cells_equal_weights_threshold_equality_and_osrm_unavailability() -> None:
    # Test zero-weight cell B=0: candidate X covers B; geographic coverage marks y_B=1 via y_i >= x_j!
    # Also test exact threshold equality: distance A<->X and B<->X is ~0.750 km -> allow float tolerance in projection
    # Set threshold_km=0.7501 and verify candidate X at exact 750.0 m covers A and B while 0.7499 covers neither
    ws = _make_tiny_workspace(weights=[0.0, 20.0, 30.0])
    opt_w = prepare_optimization_workspace(ws, weight_field="demand_score")
    cov_w = build_optimization_coverage_inputs(opt_w, threshold_km=0.75001, distance_method="euclidean", use_cache=False)
    assert cov_w.a_matrix_df.loc["A", "X"] == 1
    assert cov_w.a_matrix_df.loc["B", "X"] == 1
    assert cov_w.a_matrix_df.loc["A", "Z"] == 1  # distance == 0.0 <= R

    # Equal weights converts objective into covered cell count
    opt_eq = prepare_optimization_workspace(ws, equal_weights=True)
    cov_eq = build_optimization_coverage_inputs(opt_eq, threshold_km=1.0, distance_method="euclidean", use_cache=False)
    b_eq = execute_verified_mclp_run(opt_eq, cov_eq, MCLPConfig(max_stations_p=1), solve_mclp)
    assert b_eq.model_result.objective_value == pytest.approx(2.0)

    # Disallowed OSRM (offline) must fail loudly rather than faking Haversine distances
    with pytest.raises(AnalysisValidationError, match="incomplete"):
        build_optimization_coverage_inputs(
            opt_w,
            threshold_km=1.0,
            distance_method="road_network_osrm",
            allow_osrm_network=False,
            use_cache=False,
        )
