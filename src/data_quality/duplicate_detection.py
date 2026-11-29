"""Multi-source charging-site duplicate resolution and canonical crosswalk builder."""

from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any

import numpy as np
import pandas as pd


def _norm_operator(name: Any) -> str:
    s = str(name or "").strip().lower()
    for noise in ("private", "govt.", "govt", "ltd", "limited", "ev", "charging"):
        s = s.replace(noise, "")
    return " ".join(s.split())


def resolve_station_duplicates(
    records_df: pd.DataFrame,
    same_site_distance_m: float = 55.0,
    review_distance_m: float = 150.0,
    canonical_prefix: str = "REAL_SITE",
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Reconcile connector rows and multi-source station records into physical charging sites.

    Never deletes original source records: returns:
      1. `annotated_records_df`: original source rows with `canonical_site_id` and `duplicate_status`
      2. `canonical_sites_df`: site-level rollup separating physical sites from connector counts
      3. `review_queue_df`: ambiguous nearby distinct-operator pairs flagged for human review
    """
    if records_df is None or len(records_df) == 0:
        empty = pd.DataFrame()
        return empty, empty, empty

    df = records_df.copy().reset_index(drop=True)
    n = len(df)
    xs = pd.to_numeric(df["proj_x_m"], errors="coerce").to_numpy(dtype=float)
    ys = pd.to_numeric(df["proj_y_m"], errors="coerce").to_numpy(dtype=float)
    ops = [_norm_operator(v) for v in df.get("operator_name", [""] * n)]

    # Greedy deterministic Union-Find clustering for records within same_site_distance_m
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[max(ri, rj)] = min(ri, rj)

    review_rows: list[dict[str, Any]] = []
    for i in range(n):
        if not (np.isfinite(xs[i]) and np.isfinite(ys[i])):
            continue
        for j in range(i + 1, n):
            if not (np.isfinite(xs[j]) and np.isfinite(ys[j])):
                continue
            dist_m = float(np.hypot(xs[i] - xs[j], ys[i] - ys[j]))
            op_sim = SequenceMatcher(None, ops[i], ops[j]).ratio() if (ops[i] or ops[j]) else 0.0
            if dist_m <= same_site_distance_m and (op_sim >= 0.55 or dist_m <= 25.0):
                union(i, j)
            elif dist_m <= review_distance_m:
                review_rows.append(
                    {
                        "record_a_id": str(df.loc[i, "station_id"]),
                        "record_b_id": str(df.loc[j, "station_id"]),
                        "operator_a": str(df.loc[i, "operator_name"]),
                        "operator_b": str(df.loc[j, "operator_name"]),
                        "distance_m": round(dist_m, 1),
                        "operator_similarity": round(op_sim, 3),
                        "review_reason": "Nearby records within review radius; verify whether co-located or distinct premises.",
                    }
                )

    root_to_cid: dict[int, str] = {}
    canonical_ids: list[str] = []
    dup_status: list[str] = []
    seen_roots: set[int] = set()
    seq = 1
    for i in range(n):
        if not (np.isfinite(xs[i]) and np.isfinite(ys[i])):
            cid = f"{canonical_prefix}_UNLOC_{seq:03d}"
            seq += 1
            canonical_ids.append(cid)
            dup_status.append("UNGEOCODED")
            continue
        r = find(i)
        if r not in root_to_cid:
            root_to_cid[r] = f"{canonical_prefix}_{seq:03d}"
            seq += 1
        canonical_ids.append(root_to_cid[r])
        if r in seen_roots:
            dup_status.append("CONSOLIDATED_SAME_SITE_RECORD")
        else:
            seen_roots.add(r)
            dup_status.append("PRIMARY_CANONICAL_RECORD")

    df["canonical_site_id"] = canonical_ids
    df["duplicate_status"] = dup_status

    # Build clean physical site-level table preserving connector & EVSE sums honestly
    site_rows: list[dict[str, Any]] = []
    for cid, grp in df.groupby("canonical_site_id", sort=False):
        first = grp.iloc[0]
        powers = pd.to_numeric(grp["charger_power_kw"], errors="coerce").dropna()
        conn_counts = pd.to_numeric(grp["charging_point_count"], errors="coerce").fillna(1)
        ops_unique = sorted({str(x).strip() for x in grp["operator_name"].dropna() if str(x).strip()})
        srcs_unique = sorted({str(x).strip() for x in grp["source_id"].dropna() if str(x).strip()})
        ch_types = sorted({str(x).strip() for x in grp["charger_type"].dropna() if str(x).strip()})

        site_rows.append(
            {
                "canonical_site_id": cid,
                "station_id": cid,
                "station_name": str(first["station_name"]),
                "operator_name": " / ".join(ops_unique) if ops_unique else str(first["operator_name"]),
                "latitude": round(float(pd.to_numeric(grp["latitude"], errors="coerce").mean()), 6),
                "longitude": round(float(pd.to_numeric(grp["longitude"], errors="coerce").mean()), 6),
                "proj_x_m": round(float(pd.to_numeric(grp["proj_x_m"], errors="coerce").mean()), 2),
                "proj_y_m": round(float(pd.to_numeric(grp["proj_y_m"], errors="coerce").mean()), 2),
                "district": str(first.get("district", "")),
                "locality": str(first.get("locality", "")),
                "address": str(first.get("address", "")),
                "inside_municipal_boundary": bool(grp["inside_municipal_boundary"].any()),
                "source_ids": "|".join(srcs_unique),
                "source_id": srcs_unique[0] if srcs_unique else str(first["source_id"]),
                "source_record_count": int(len(grp)),
                "charging_point_count": int(conn_counts.sum()),
                "charger_type": ", ".join(ch_types) if ch_types else None,
                "charger_power_kw": float(powers.max()) if len(powers) > 0 else np.nan,
                "station_access_type": str(first["station_access_type"]),
                "station_operational_status": str(first["station_operational_status"]),
                "coordinate_accuracy": str(first["coordinate_accuracy"]),
                "source_updated_at": str(first["source_updated_at"]),
                "last_verified_at": str(first["last_verified_at"]),
                "verification_method": str(first["verification_method"]),
                "data_provenance": str(first["data_provenance"]),
                "license": str(first["license"]),
                "quality_status": str(first["quality_status"]),
            }
        )

    sites_df = pd.DataFrame(site_rows)
    review_df = pd.DataFrame(review_rows)
    return df, sites_df, review_df
