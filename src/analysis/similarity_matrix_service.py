"""Similarity matrix and ranked most-similar demand areas service."""

from __future__ import annotations

from typing import Any, Sequence

import numpy as np
import pandas as pd

from src.analysis.analysis_validation import validate_required_columns
from src.analysis.similarity_engine import compute_similarity_matrix, rank_similar_zones


def build_similarity_matrix(
    df: pd.DataFrame,
    feature_cols: Sequence[str],
    id_col: str = "cell_id",
    method: str = "cosine",
    scaling_method: str = "none",
    missing_policy: str = "exclude",
    provenance: str = "SYNTHETIC_PROTOTYPE",
) -> dict[str, Any]:
    """
    Generate a pairwise demand-profile similarity matrix with explicit undefined handling.
    """
    validate_required_columns(df, "Demand", [id_col, *feature_cols])

    sim_mat, meta = compute_similarity_matrix(
        df=df,
        id_col=id_col,
        feature_cols=feature_cols,
        method=method,
        standardize=scaling_method,
        missing_policy=missing_policy,
    )

    arr = sim_mat.to_numpy(dtype=float)
    n = arr.shape[0]
    off_diag_mask = ~np.eye(n, dtype=bool)
    off_diag = arr[off_diag_mask]
    valid_off = off_diag[np.isfinite(off_diag)]
    undefined_pairs = int(np.sum(~np.isfinite(arr)))

    vals_df = sim_mat.round(4).astype(object).where(sim_mat.notna(), "UNAVAILABLE").reset_index(drop=True)
    meta_df = pd.DataFrame(
        {
            id_col: sim_mat.index.to_list(),
            "similarity_method": method,
            "preprocessing": scaling_method,
            "features_used": "|".join(feature_cols),
            "data_provenance": provenance,
        }
    )
    export_df = pd.concat([meta_df, vals_df], axis=1)

    return {
        "matrix_df": sim_mat,
        "export_df": export_df,
        "csv_bytes": export_df.to_csv(index=False).encode("utf-8"),
        "meta": meta,
        "valid_off_diag_count": int(valid_off.size),
        "undefined_pairs": undefined_pairs,
        "min_off_diag": float(np.min(valid_off)) if valid_off.size > 0 else None,
        "mean_off_diag": float(np.mean(valid_off)) if valid_off.size > 0 else None,
        "max_off_diag": float(np.max(valid_off)) if valid_off.size > 0 else None,
    }


def build_most_similar_areas_ranking(
    df: pd.DataFrame,
    reference_id: str,
    feature_cols: Sequence[str],
    id_col: str = "cell_id",
    method: str = "cosine",
    scaling_method: str = "none",
    missing_policy: str = "exclude",
    top_n: int = 15,
    include_negative: bool = True,
    provenance: str = "SYNTHETIC_PROTOTYPE",
) -> dict[str, Any]:
    """
    Rank all other demand cells by profile similarity to reference_id.

    Explicitly separates demand-profile similarity from geographical Haversine distance
    and notes whether negative correlations exist.
    """
    validate_required_columns(df, "Demand", [id_col, *feature_cols])

    ranked_all, meta = rank_similar_zones(
        df=df,
        reference_id=reference_id,
        feature_cols=feature_cols,
        id_col=id_col,
        method=method,
        standardize=scaling_method,
        missing_policy=missing_policy,
        top_n=0,  # Get all first so we can inspect negative correlations cleanly
        include_geo_distance=True,
    )

    has_negative = bool(
        len(ranked_all) > 0
        and ranked_all["similarity_score"].dropna().lt(0.0).any()
    )

    filtered = ranked_all.copy()
    if not include_negative and len(filtered) > 0:
        filtered = filtered[
            filtered["similarity_score"].isna() | (filtered["similarity_score"] >= 0.0)
        ].reset_index(drop=True)
        filtered["rank"] = range(1, len(filtered) + 1)

    if top_n > 0:
        filtered = filtered.head(int(top_n)).copy()

    # Attach selected feature columns for inspection
    if len(filtered) > 0:
        feat_lookup = df.set_index(df[id_col].astype(str))[list(feature_cols)]
        for col in feature_cols:
            filtered[col] = filtered[id_col].map(lambda cid, c=col: round(float(feat_lookup.loc[str(cid), c]), 2))

    export_df = filtered.copy()
    export_df.insert(1, "reference_cell_id", str(reference_id))
    export_df["preprocessing"] = scaling_method
    export_df["features_used"] = "|".join(feature_cols)
    export_df["status"] = export_df["valid"].map(lambda v: "AVAILABLE" if v else "UNAVAILABLE")
    export_df["data_provenance"] = provenance
    export_df["similarity_score"] = export_df["similarity_score"].apply(
        lambda v: "UNAVAILABLE" if pd.isna(v) else v
    )

    return {
        "ranked_df": filtered,
        "export_df": export_df,
        "csv_bytes": export_df.to_csv(index=False).encode("utf-8"),
        "has_negative_correlations": has_negative,
        "meta": meta,
    }
