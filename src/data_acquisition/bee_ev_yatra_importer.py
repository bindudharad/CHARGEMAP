"""BEE public EV charging register (PDF/XLSX), MHI PIB PRID=2246042, and EV Yatra importers."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from pathlib import Path
import re
from typing import Any
import zlib

import geopandas as gpd
import pandas as pd

from src.data_acquisition.download_manager import read_tabular_or_spatial_upload, read_xlsx_clean
from src.data_quality.duplicate_detection import resolve_station_duplicates
from src.data_quality.geospatial_validation import validate_points_against_study_boundary
from src.data_quality.temporal_validation import assess_temporal_freshness

# Fixed X-axis column edges measured directly inside BEE EV_PCS_Data_29277.pdf content streams
_BEE_COL_EDGES: tuple[float, ...] = (
    0.0, 51.8, 122.0, 228.5, 348.0, 461.8, 808.0, 867.8, 931.5, 1073.5, 1117.2, 1174.5, 1300.0
)
_BEE_COL_NAMES: tuple[str, ...] = (
    "cpo_name",
    "ownership_type",
    "state",
    "district",
    "city",
    "location",
    "latitude_raw",
    "longitude_raw",
    "charger_type",
    "charger_rating",
    "connector_rating",
    "connector_count",
)


def _col_idx(x: float) -> int:
    for i in range(len(_BEE_COL_EDGES) - 1):
        if _BEE_COL_EDGES[i] <= x < _BEE_COL_EDGES[i + 1]:
            return i
    return 5


def parse_bee_ev_pcs_pdf(
    pdf_path: Path | str,
    boundary_gdf: gpd.GeoDataFrame | None = None,
    state_filter: str = "Karnataka",
    observation_date: str = "2025-10-26",
    retrieved_at: str | None = None,
    freshness_days: int = 180,
) -> dict[str, Any]:
    """
    Parse BEE's official `EV_PCS_Data_29277.pdf` register using exact PDF cell rectangle Y-bands.

    Preserves missing fields cleanly (no invented charger outputs or operational statuses).
    Because the BEE snapshot is dated 2025-10-26, freshness assessment explicitly flags operational
    currency as `listed_status_unknown` / STALE reference rather than `verified_operational`.
    """
    p = Path(pdf_path)
    pdf_bytes = p.read_bytes()
    sha256 = hashlib.sha256(pdf_bytes).hexdigest()
    ret_str = retrieved_at or datetime.now(timezone.utc).date().isoformat()
    temporal = assess_temporal_freshness(
        observation_as_of=observation_date,
        retrieved_at=ret_str,
        source_published_date=observation_date,
        freshness_threshold_days=freshness_days,
    )

    streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", pdf_bytes, re.S)
    parsed_rows: list[dict[str, Any]] = []
    state_low = state_filter.strip().lower()

    for st_idx, st in enumerate(streams):
        try:
            dec = zlib.decompress(st).decode("latin1", errors="ignore")
        except Exception:
            continue
        if state_low and state_low not in dec.lower() and "tum" not in dec.lower():
            continue

        bands: list[tuple[float, float]] = []
        for m in re.finditer(r"^\s*\.?50+\s+([-\d.]+)\s+51\.\d+\s+([-\d.]+)\s+re", dec, re.M):
            y_top = float(m.group(1))
            y_bot = y_top + float(m.group(2))
            bands.append((min(y_top, y_bot), max(y_top, y_bot)))
        if not bands:
            continue
        bands.sort(key=lambda b: -b[1])
        row_dicts = [{c: "" for c in _BEE_COL_NAMES} for _ in bands]

        for bt_block in re.findall(r"BT(.*?)ET", dec, re.S):
            tm_m = re.search(r"1\s+0\s+0\s+1\s+([-\d.]+)\s+([-\d.]+)\s+Tm", bt_block)
            if not tm_m:
                continue
            x, y = float(tm_m.group(1)), float(tm_m.group(2))
            b_idx = None
            for bi, (yb, yt) in enumerate(bands):
                if yb - 1.5 <= y <= yt + 1.5:
                    b_idx = bi
                    break
            if b_idx is None:
                continue
            texts = re.findall(r"\(([^()]*)\)", bt_block)
            txt = " ".join(
                t.replace("\\)", ")").replace("\\(", "(").replace("\\\\", "\\") for t in texts
            ).strip()
            if not txt:
                continue
            col = _BEE_COL_NAMES[_col_idx(x)]
            row_dicts[b_idx][col] = (row_dicts[b_idx][col] + " " + txt).strip()

        for rd in row_dicts:
            if not (rd["state"] or rd["district"] or rd["latitude_raw"]):
                continue
            if state_low and state_low not in rd["state"].lower():
                continue
            rd["source_stream_idx"] = st_idx
            parsed_rows.append(rd)

    raw_df = pd.DataFrame(parsed_rows)
    if len(raw_df) == 0:
        return {"raw_df": raw_df, "tumakuru_records_df": pd.DataFrame(), "tumakuru_sites_df": pd.DataFrame()}

    # Build canonical records for Tumakuru (district name == Tumakuru OR inside municipal boundary / Tumakuru locality)
    raw_df["latitude"] = pd.to_numeric(raw_df["latitude_raw"], errors="coerce")
    raw_df["longitude"] = pd.to_numeric(raw_df["longitude_raw"], errors="coerce")
    raw_df["charger_power_kw"] = pd.to_numeric(raw_df["charger_rating"], errors="coerce")
    raw_df["charging_point_count"] = pd.to_numeric(raw_df["connector_count"], errors="coerce").fillna(1).astype(int)

    # Spatial boundary check across all Karnataka rows to also catch BESCOM rows mis-tagged as Bengaluru District!
    spatial_df = validate_points_against_study_boundary(raw_df, boundary_gdf)
    is_tumakuru_text = (
        spatial_df["district"].astype(str).str.contains("tum", case=False, na=False)
        | spatial_df["city"].astype(str).str.contains("tumkur|tumakuru", case=False, na=False)
    )
    tum_mask = is_tumakuru_text | spatial_df["inside_municipal_boundary"]
    tum_sub = spatial_df.loc[tum_mask].copy().reset_index(drop=True)

    # Filter strictly valid coordinates or preserve unlocated explicitly
    canon_rows: list[dict[str, Any]] = []
    for idx, r in tum_sub.iterrows():
        cpo = str(r["cpo_name"]).strip() or "UNKNOWN_CPO"
        loc = str(r["location"]).strip()
        city = str(r["city"]).strip() or "Tumakuru"
        canon_rows.append(
            {
                "station_id": f"BEE_2025_{idx + 1:04d}",
                "canonical_site_id": "",
                "station_name": f"{cpo} — {loc[:65]}" if loc else f"{cpo} ({city})",
                "operator_name": cpo,
                "brand": cpo,
                "address": loc or None,
                "locality": city,
                "district": str(r["district"]).strip() or "Tumakuru",
                "state": "Karnataka",
                "postal_code": None,
                "latitude": r["latitude"] if bool(r["coordinate_valid"]) else None,
                "longitude": r["longitude"] if bool(r["coordinate_valid"]) else None,
                "proj_x_m": r["proj_x_m"],
                "proj_y_m": r["proj_y_m"],
                "inside_municipal_boundary": bool(r["inside_municipal_boundary"]),
                "distance_to_boundary_km": r["distance_to_boundary_km"],
                "coordinate_valid": bool(r["coordinate_valid"]),
                "source_id": "BEE_EV_PCS_2025_10_26",
                "source_record_id": f"BEE_STREAM_{r['source_stream_idx']}_{idx + 1}",
                "source_station_id": None,
                "station_access_type": "public",
                "station_operational_status": "listed_status_unknown",
                "charger_type": str(r["charger_type"]).strip() or None,
                "connector_type": str(r["charger_type"]).strip() or None,
                "charger_power_kw": float(r["charger_power_kw"]) if pd.notna(r["charger_power_kw"]) else None,
                "charger_count": 1,
                "evse_count": None,
                "charging_point_count": int(r["charging_point_count"]),
                "opening_hours": None,
                "booking_url": None,
                "source_updated_at": observation_date,
                "last_verified_at": ret_str,
                "coordinate_accuracy": str(r["coordinate_accuracy"]),
                "verification_method": "Official BEE public register PDF (2025-10-26 snapshot); spatial PiP verified",
                "data_provenance": f"OFFICIAL_GOV_BEE_SNAPSHOT ({observation_date})",
                "license": "Government of India Public Record (BEE India)",
                "quality_status": "VALIDATED_WITH_LIMITATIONS" if temporal.is_stale else "PARTIALLY_VERIFIED",
                "ownership_sector": str(r["ownership_type"]).strip() or None,
            }
        )

    canon_df = pd.DataFrame(canon_rows)
    if len(canon_df) > 0:
        annot_df, sites_df, review_df = resolve_station_duplicates(
            canon_df,
            same_site_distance_m=55.0,
            review_distance_m=150.0,
            canonical_prefix="BEE_SITE",
        )
    else:
        annot_df, sites_df, review_df = canon_df, canon_df, pd.DataFrame()

    return {
        "sha256": sha256,
        "temporal_assessment": temporal,
        "karnataka_connector_rows": len(raw_df),
        "tumakuru_records_df": annot_df,
        "tumakuru_sites_df": sites_df,
        "duplicate_review_df": review_df,
        "municipal_sites_df": sites_df[sites_df["inside_municipal_boundary"]].reset_index(drop=True)
        if len(sites_df) > 0
        else pd.DataFrame(),
        "district_outside_city_sites_df": sites_df[~sites_df["inside_municipal_boundary"]].reset_index(drop=True)
        if len(sites_df) > 0
        else pd.DataFrame(),
    }


def parse_bee_state_nodal_agency_xlsx(xlsx_path: Path | str) -> pd.DataFrame:
    """Parse BEE's State Nodal Agency XLSX listing BESCOM for Karnataka."""
    df = read_xlsx_clean(xlsx_path)
    return df


def parse_mhi_pib_2246042_html(html_path: Path | str) -> dict[str, Any]:
    """
    Parse official MHI PIB Press Release 2246042 (27 March 2026) state-wise OMC EVPCS snapshot.

    Preserves exact MHI disclaimer: Tier-2/Tier-3 city EVPCS data is not centrally maintained
    by MHI, and figures represent OMC installations only (state-level context only).
    """
    p = Path(html_path)
    raw = p.read_bytes()
    sha256 = hashlib.sha256(raw).hexdigest()
    html_txt = raw.decode("utf-8", errors="ignore")

    tables = re.findall(r"<table[^>]*>(.*?)</table>", html_txt, re.I | re.S)
    parsed_rows: list[dict[str, Any]] = []
    for tbl in tables:
        trs = re.findall(r"<tr[^>]*>(.*?)</tr>", tbl, re.I | re.S)
        for tr in trs:
            cells = [
                re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c)).replace("&nbsp;", "").replace("&amp;", "&").strip()
                for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.I | re.S)
            ]
            if len(cells) >= 9 and cells[0] and cells[0] not in ("State", "Installed"):
                try:
                    inst_tot = int(cells[8].replace(",", ""))
                    op_tot = int(cells[9].replace(",", "")) if len(cells) > 9 and cells[9].replace(",", "").isdigit() else None
                except Exception:
                    continue
                parsed_rows.append(
                    {
                        "state": cells[0],
                        "fy_2020_21": int(cells[1].replace(",", "")) if cells[1].replace(",", "").isdigit() else 0,
                        "fy_2021_22": int(cells[2].replace(",", "")) if cells[2].replace(",", "").isdigit() else 0,
                        "fy_2022_23": int(cells[3].replace(",", "")) if cells[3].replace(",", "").isdigit() else 0,
                        "fy_2023_24": int(cells[4].replace(",", "")) if cells[4].replace(",", "").isdigit() else 0,
                        "fy_2024_25": int(cells[5].replace(",", "")) if cells[5].replace(",", "").isdigit() else 0,
                        "fy_2025_26_upto_2026_03_01": int(cells[6].replace(",", "")) if cells[6].replace(",", "").isdigit() else 0,
                        "omc_total_installed_5yr": inst_tot,
                        "omc_total_operational": op_tot,
                        "scope": "State-level OMC EVPCS only (NOT all CPOs; NOT city-level Tumakuru inventory)",
                    }
                )
        if parsed_rows:
            break

    df = pd.DataFrame(parsed_rows)
    ka_row = df[df["state"].str.lower() == "karnataka"].to_dict("records")
    return {
        "sha256": sha256,
        "published_date": "2026-03-27",
        "observation_as_of": "2026-03-01",
        "state_table_df": df,
        "karnataka_summary": ka_row[0] if ka_row else None,
        "tier2_3_disclosure": (
            "Ministry of Heavy Industries explicitly states that EV Public Charging Station data "
            "for Tier-2 and Tier-3 cities (such as Tumakuru) is not centrally maintained by MHI."
        ),
    }


def import_manual_station_export(
    file_bytes: bytes,
    filename: str,
    source_name: str,
    boundary_gdf: gpd.GeoDataFrame | None = None,
) -> pd.DataFrame:
    """Import user-supplied official EV Yatra / BESCOM EV Mitra / CPO station exports cleanly."""
    df = read_tabular_or_spatial_upload(file_bytes, filename)
    col_map = {c.lower().strip(): c for c in df.columns}
    lat_c = next((col_map[k] for k in ("latitude", "lat", "y") if k in col_map), None)
    lon_c = next((col_map[k] for k in ("longitude", "lon", "lng", "long", "x") if k in col_map), None)
    if not lat_c or not lon_c:
        raise ValueError("Uploaded station export must contain latitude and longitude columns.")
    out = df.copy()
    out["latitude"] = pd.to_numeric(out[lat_c], errors="coerce")
    out["longitude"] = pd.to_numeric(out[lon_c], errors="coerce")
    out["source_id"] = source_name
    out["station_operational_status"] = out.get("station_operational_status", "listed_status_unknown")
    out["station_access_type"] = out.get("station_access_type", "public")
    return validate_points_against_study_boundary(out, boundary_gdf)
