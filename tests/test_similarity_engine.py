"""Unit tests for ChargeMap similarity_engine (Cosine Similarity, Pearson, Standardization)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.analysis.similarity_engine import (
    align_feature_vectors,
    compute_similarity_matrix,
    cosine_similarity,
    pearson_correlation,
    rank_similar_zones,
    standardize_feature_matrix,
)


def test_cosine_identical_and_scaled_vectors() -> None:
    a = [20.0, 40.0, 60.0, 80.0]
    res_same = cosine_similarity(a, a)
    assert res_same.valid is True
    assert res_same.score == pytest.approx(1.0, abs=1e-12)
    assert res_same.percentage == pytest.approx(100.0, abs=1e-6)

    # Different magnitude, identical direction -> cosine similarity still 1.0
    b = [10.0, 20.0, 30.0, 40.0]
    res_scaled = cosine_similarity(a, b)
    assert res_scaled.valid is True
    assert res_scaled.score == pytest.approx(1.0, abs=1e-12)


def test_cosine_orthogonal_and_symmetry() -> None:
    a = [1.0, 0.0, 2.0, 0.0]
    b = [0.0, 3.0, 0.0, 4.0]
    res = cosine_similarity(a, b)
    assert res.valid is True
    assert res.score == pytest.approx(0.0, abs=1e-12)
    assert res.percentage == pytest.approx(0.0, abs=1e-6)

    v1 = [12.0, 45.0, 80.0, 33.0]
    v2 = [55.0, 20.0, 40.0, 75.0]
    assert cosine_similarity(v1, v2).score == pytest.approx(cosine_similarity(v2, v1).score, rel=1e-12)


def test_cosine_zero_vector_handling() -> None:
    res = cosine_similarity([0.0, 0.0, 0.0], [10.0, 20.0, 30.0])
    assert res.valid is False
    assert res.score is None
    assert res.percentage is None
    assert "zero magnitude" in res.interpretation.lower()


def test_missing_values_and_feature_alignment() -> None:
    vec_a = {"ev_demand_proxy": 80.0, "population_proxy": 40.0, "commercial_activity": np.nan}
    vec_b = {"commercial_activity": 90.0, "population_proxy": 20.0, "ev_demand_proxy": 40.0}

    a_arr, b_arr, kept, dropped = align_feature_vectors(vec_a, vec_b)
    assert kept == ("ev_demand_proxy", "population_proxy")
    assert dropped == ("commercial_activity",)
    assert len(a_arr) == 2 and len(b_arr) == 2

    res = cosine_similarity(vec_a, vec_b)
    assert res.valid is True
    assert res.score == pytest.approx(1.0, abs=1e-12)
    assert res.dropped_features == ("commercial_activity",)

    # Unaligned mapping keys without explicit subset raises ValueError
    with pytest.raises(ValueError):
        align_feature_vectors({"a": 1.0, "b": 2.0}, {"a": 1.0, "c": 2.0})

    # Length mismatch for plain lists raises ValueError
    with pytest.raises(ValueError):
        cosine_similarity([1.0, 2.0], [1.0, 2.0, 3.0])


def test_pearson_correlation_properties_and_constant_vectors() -> None:
    # Linear positive correlation despite offset & scale
    a = [10.0, 20.0, 30.0, 40.0]
    b = [100.0, 120.0, 140.0, 160.0]
    res_pos = pearson_correlation(a, b)
    assert res_pos.valid is True
    assert res_pos.score == pytest.approx(1.0, abs=1e-12)
    assert res_pos.percentage is None  # Pearson r is never mislabelled as a percentage

    # Linear negative correlation
    c = [80.0, 60.0, 40.0, 20.0]
    res_neg = pearson_correlation(a, c)
    assert res_neg.valid is True
    assert res_neg.score == pytest.approx(-1.0, abs=1e-12)

    # Constant vector -> undefined (valid=False, score=None)
    const_res = pearson_correlation([50.0, 50.0, 50.0, 50.0], b)
    assert const_res.valid is False
    assert const_res.score is None
    assert "constant" in const_res.interpretation.lower()

    # Insufficient observations (< 2)
    short_res = pearson_correlation([10.0], [20.0])
    assert short_res.valid is False
    assert short_res.score is None


def test_standardization_does_not_mutate_input_and_handles_zero_variance() -> None:
    df = pd.DataFrame(
        {
            "cell_id": ["C1", "C2", "C3"],
            "ev_demand_proxy": [10.0, 50.0, 90.0],
            "population_proxy": [40.0, 40.0, 40.0],  # zero variance
        }
    )
    orig_copy = df.copy()
    z_df, meta = standardize_feature_matrix(df, ["ev_demand_proxy", "population_proxy"], method="zscore")

    pd.testing.assert_frame_equal(df, orig_copy)
    assert "population_proxy" in meta["zero_variance_cols"]
    assert z_df["population_proxy"].tolist() == [0.0, 0.0, 0.0]
    assert z_df["ev_demand_proxy"].mean() == pytest.approx(0.0, abs=1e-12)

    mm_df, _ = standardize_feature_matrix(df, ["ev_demand_proxy", "population_proxy"], method="minmax")
    assert mm_df["ev_demand_proxy"].min() == pytest.approx(0.0)
    assert mm_df["ev_demand_proxy"].max() == pytest.approx(1.0)


def test_similarity_matrix_and_ranking_bounds() -> None:
    df = pd.DataFrame(
        {
            "cell_id": ["Z1", "Z2", "Z3", "Z4"],
            "latitude": [13.34, 13.39, 13.31, 13.35],
            "longitude": [77.10, 77.13, 77.08, 77.11],
            "zone_type": ["Commercial", "Commercial", "Residential", "Industrial"],
            "demand_score": [85.0, 82.0, 35.0, 55.0],
            "demand_category": ["High", "High", "Low", "Medium"],
            "ev_demand_proxy": [90.0, 45.0, 20.0, 50.0],
            "population_proxy": [60.0, 30.0, 85.0, 20.0],
            "commercial_activity": [95.0, 47.5, 10.0, 30.0],
        }
    )
    feats = ["ev_demand_proxy", "population_proxy", "commercial_activity"]

    cos_mat, _ = compute_similarity_matrix(df, "cell_id", feats, method="cosine")
    assert cos_mat.shape == (4, 4)
    assert np.all((cos_mat.to_numpy() >= -1.0 - 1e-12) & (cos_mat.to_numpy() <= 1.0 + 1e-12))
    assert cos_mat.loc["Z1", "Z2"] == pytest.approx(1.0, abs=1e-6)  # Z2 is 0.5 * Z1

    pear_mat, _ = compute_similarity_matrix(df, "cell_id", feats, method="pearson")
    assert np.all((pear_mat.to_numpy() >= -1.0 - 1e-12) & (pear_mat.to_numpy() <= 1.0 + 1e-12))

    ranked, _ = rank_similar_zones(df, "Z1", feats, method="cosine", top_n=3)
    assert len(ranked) == 3
    assert ranked.iloc[0]["cell_id"] == "Z2"
    assert "geo_distance_km" in ranked.columns
