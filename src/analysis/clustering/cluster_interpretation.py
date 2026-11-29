"""Transparent, rule-based geographical and demand-profile cluster interpretation."""

from __future__ import annotations

from typing import Any, Sequence

import numpy as np
import pandas as pd

from src.analysis.clustering.clustering_preprocessing import PreparedClusteringData


def summarize_and_interpret_clusters(
    prepared: PreparedClusteringData,
    labels: np.ndarray,
    algorithm_name: str,
    medoid_cell_ids: list[str] | None = None,
    feature_cols_for_stats: Sequence[str] | None = None,
) -> dict[str, Any]:
    """
    Build original-scale geographical & demand summaries, study-relative tiers, and
    factual rule-based interpretations for every cluster (and DBSCAN noise separately).
    """
    gdf = prepared.eligible_gdf.copy()
    gdf["_cluster"] = np.asarray(labels, dtype=int)
    n_total = len(gdf)

    # Choose original-scale demand indicators available in dataset
    candidate_cols = list(feature_cols_for_stats) if feature_cols_for_stats else [
        c for c in prepared.feature_columns if c not in ("proj_x_m", "proj_y_m")
    ]
    if not candidate_cols:
        candidate_cols = [
            c for c in ("ev_demand_proxy", "population_proxy", "commercial_activity", "road_accessibility")
            if c in gdf.columns
        ]

    # Reference study-area means & relative quantile thresholds (33rd & 67th percentile)
    tier_col = "ev_demand_proxy" if "ev_demand_proxy" in gdf.columns else (
        "demand_score" if "demand_score" in gdf.columns else (candidate_cols[0] if candidate_cols else None)
    )
    study_means = {c: float(gdf[c].mean()) for c in candidate_cols if c in gdf.columns}
    if tier_col and tier_col in gdf.columns:
        q33 = float(np.nanpercentile(gdf[tier_col].to_numpy(dtype=float), 33.33))
        q67 = float(np.nanpercentile(gdf[tier_col].to_numpy(dtype=float), 66.67))
    else:
        q33, q67 = 35.0, 65.0

    cluster_ids_ordered = sorted([int(c) for c in np.unique(gdf["_cluster"]) if c != -1])
    if -1 in np.unique(gdf["_cluster"]):
        cluster_ids_ordered.append(-1)

    summary_rows: list[dict[str, Any]] = []
    interpretations: list[dict[str, str]] = []

    for cid in cluster_ids_ordered:
        sub = gdf[gdf["_cluster"] == cid]
        is_noise = cid == -1
        count = int(len(sub))
        pct = round(100.0 * count / max(n_total, 1), 2)
        c_lat = round(float(sub["latitude"].mean()), 6)
        c_lon = round(float(sub["longitude"].mean()), 6)
        cx_m = float(sub["proj_x_m"].mean())
        cy_m = float(sub["proj_y_m"].mean())
        spread_m = round(
            float(np.sqrt(np.mean((sub["proj_x_m"] - cx_m) ** 2 + (sub["proj_y_m"] - cy_m) ** 2))),
            1,
        )

        medoid_id = (
            medoid_cell_ids[cid]
            if (medoid_cell_ids is not None and not is_noise and 0 <= cid < len(medoid_cell_ids))
            else "N/A"
        )

        # Relative tiering within dataset
        if is_noise:
            tier_label = "Noise / Unclustered"
        elif tier_col and tier_col in sub.columns:
            c_mean_tier = float(sub[tier_col].mean())
            if c_mean_tier >= q67:
                tier_label = "Relatively high demand (SYNTHETIC)"
            elif c_mean_tier >= q33:
                tier_label = "Relatively medium demand (SYNTHETIC)"
            else:
                tier_label = "Relatively low demand (SYNTHETIC)"
        else:
            tier_label = "Unclassified"

        dominant_zone = (
            str(sub["zone_type"].mode().iloc[0])
            if "zone_type" in sub.columns and len(sub["zone_type"].dropna()) > 0
            else "N/A"
        )

        rec: dict[str, Any] = {
            "cluster_id": cid,
            "cluster_label": "Noise (-1)" if is_noise else f"Cluster {cid}",
            "is_noise": is_noise,
            "cell_count": count,
            "pct_of_cells": pct,
            "centroid_latitude": c_lat,
            "centroid_longitude": c_lon,
            "spatial_spread_m": spread_m,
            "medoid_cell_id": medoid_id,
            "dominant_zone_type": dominant_zone,
            "relative_demand_tier": tier_label,
        }

        highlights: list[str] = []
        for col in candidate_cols:
            if col not in sub.columns:
                continue
            vals = sub[col].dropna().to_numpy(dtype=float)
            if len(vals) == 0:
                continue
            m_val = round(float(np.mean(vals)), 2)
            med_val = round(float(np.median(vals)), 2)
            std_val = round(float(np.std(vals, ddof=0)), 2)
            rec[f"mean_{col}"] = m_val
            rec[f"median_{col}"] = med_val
            rec[f"std_{col}"] = std_val
            rec[f"min_{col}"] = round(float(np.min(vals)), 2)
            rec[f"max_{col}"] = round(float(np.max(vals)), 2)
            rec[f"sum_{col}"] = round(float(np.sum(vals)), 2)

            s_mean = study_means.get(col)
            if s_mean is not None and not is_noise:
                if m_val > s_mean + 5.0:
                    highlights.append(f"higher {col} ({m_val:.1f} vs study mean {s_mean:.1f})")
                elif m_val < s_mean - 5.0:
                    highlights.append(f"lower {col} ({m_val:.1f} vs study mean {s_mean:.1f})")

        summary_rows.append(rec)

        if is_noise:
            stmt = (
                f"Noise (-1) contains {count} grid cell(s) ({pct:.1f}% of eligible cells) that did not meet "
                f"{algorithm_name} local density criteria; they are sparse observations rather than a demand cluster."
            )
        else:
            spatial_note = (
                f"tight spatial spread (~{spread_m:,.0f} m RMS radius)"
                if spread_m < 1400.0
                else f"geographically dispersed extent (~{spread_m:,.0f} m RMS radius)"
            )
            hl_txt = ", ".join(highlights[:3]) if highlights else "feature averages close to the study-area mean"
            med_txt = f" Representative medoid cell: {medoid_id}." if medoid_id != "N/A" else ""
            stmt = (
                f"Cluster {cid} contains {count} grid cells ({pct:.1f}%), classified as {tier_label}, "
                f"with {hl_txt} and {spatial_note} (predominant zone: {dominant_zone}).{med_txt}"
            )
        interpretations.append(
            {
                "cluster_label": rec["cluster_label"],
                "relative_tier": tier_label,
                "statement": stmt,
            }
        )

    summary_df = pd.DataFrame(summary_rows)
    return {
        "summary_df": summary_df,
        "interpretations": interpretations,
        "tier_thresholds": {
            "tier_column": tier_col,
            "q33": round(q33, 2),
            "q67": round(q67, 2),
            "note": "Relative quantiles within the current synthetic dataset, not universal EV demand standards.",
        },
        "study_means": {k: round(v, 2) for k, v in study_means.items()},
    }
