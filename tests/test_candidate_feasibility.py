"""Unit tests for the real-world candidate-location feasibility framework."""

from __future__ import annotations

import pandas as pd

from src.optimization.candidate_feasibility import (
    EVIDENCE_STATUSES,
    FEASIBILITY_CLASSES,
    apply_verified_feasibility_constraints,
    build_candidate_feasibility_table,
    classify_candidate_feasibility,
    partition_optimization_results_by_feasibility,
)


def test_unknown_evidence_never_becomes_potentially_suitable() -> None:
    assert (
        classify_candidate_feasibility(
            land_status="Unknown",
            electrical_status="Unknown",
            road_status="Modelled proxy",
            nearest_road_m=25.0,
        )
        == "Preliminary geographical screening"
    )
    assert (
        classify_candidate_feasibility(
            land_status="Verified",
            electrical_status="Unknown",
            road_status="Modelled proxy",
            nearest_road_m=15.0,
        )
        == "Preliminary geographical screening"
    )
    assert (
        classify_candidate_feasibility(
            land_status="Verified",
            electrical_status="Verified",
            road_status="Modelled proxy",
            nearest_road_m=15.0,
        )
        == "Potentially suitable based on available evidence"
    )
    assert (
        classify_candidate_feasibility(
            land_status="Verified",
            electrical_status="Verified",
            road_status="Modelled proxy",
            electrical_verified_constraint=True,
            nearest_road_m=15.0,
        )
        == "Constraint identified"
    )


def test_build_candidate_feasibility_table_and_verified_constraint_filtering() -> None:
    df = build_candidate_feasibility_table(save_output=True)
    assert len(df) == 40
    assert set(df["land_suitability_status"]).issubset(set(EVIDENCE_STATUSES))
    assert set(df["electrical_feasibility_status"]).issubset(set(EVIDENCE_STATUSES))
    assert set(df["road_accessibility_status"]).issubset(set(EVIDENCE_STATUSES))
    assert set(df["feasibility_classification"]).issubset(set(FEASIBILITY_CLASSES))
    # None can be construction-ready without verified land & BESCOM evidence
    assert not bool(df["construction_ready"].any())
    assert (df["land_suitability_status"] == "Unknown").all()
    assert (df["electrical_feasibility_status"] == "Unknown").all()
    assert (df["cost_evidence_status"] == "Unavailable").all()

    # Verified constraint exclusion only excludes confirmed constraints
    cands = pd.DataFrame({"candidate_id": df["candidate_id"].tolist()})
    kept_none, excl_none = apply_verified_feasibility_constraints(cands, df)
    assert len(kept_none) == 40
    assert excl_none == []

    df_constrained = df.copy()
    df_constrained.loc[0, "feasibility_classification"] = "Constraint identified"
    kept_one, excl_one = apply_verified_feasibility_constraints(cands, df_constrained)
    assert len(kept_one) == 39
    assert excl_one == [str(df.loc[0, "candidate_id"])]

    summary = partition_optimization_results_by_feasibility(
        selected_candidate_ids=[str(df.loc[1, "candidate_id"]), str(df.loc[2, "candidate_id"])],
        feasibility_df=df_constrained,
    )
    assert summary["documented_constraints_count"] == 1
    assert summary["construction_ready_count"] == 0
    assert "PRELIMINARY MATHEMATICAL OPTIMUM" in summary["mathematical_optimal_preliminary_warning"]
