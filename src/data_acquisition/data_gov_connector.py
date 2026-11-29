"""Karnataka Open Government Data (data.gov.in) catalog & API connector (no bypassing)."""

from __future__ import annotations

import os
from typing import Any

import pandas as pd
import requests

from src.data_acquisition.download_manager import read_tabular_or_spatial_upload

DATA_GOV_CATALOG_URL = "https://data.gov.in/backend/dmspublic/v1/resources"


def discover_karnataka_vehicle_resources(limit: int = 12) -> dict[str, Any]:
    """
    Query the public OGD metadata catalog for Karnataka's 'Vehicle Statistics Report for the year 2026'.
    """
    headers = {"User-Agent": "ChargeMap-Research-Audit/1.0"}
    try:
        r = requests.get(
            DATA_GOV_CATALOG_URL,
            params={
                "filters[title]": "Vehicle",
                "filters[catalog_title]": "Vehicle Statistics Report for the year 2026",
                "limit": int(limit),
            },
            headers=headers,
            timeout=15,
        )
        if not r.ok:
            return {"ok": False, "status_code": r.status_code, "resources": [], "note": f"Catalog HTTP {r.status_code}"}
        rows = r.json().get("data", {}).get("rows", [])
        cleaned = []
        for row in rows:
            cleaned.append(
                {
                    "title": (row.get("title") or [""])[0],
                    "catalog_title": (row.get("catalog_title") or [""])[0],
                    "nid": (row.get("nid") or [None])[0],
                    "uuid": (row.get("uuid") or [None])[0],
                    "datafile_url": (row.get("datafile") or [None])[0],
                    "file_format": (row.get("file_format") or [None])[0],
                    "file_size": (row.get("file_size") or [None])[0],
                    "published_date": (row.get("published_date") or [None])[0],
                }
            )
        return {
            "ok": True,
            "status_code": 200,
            "resources": cleaned,
            "direct_download_note": (
                "Direct `www.data.gov.in/files/...` CSV paths return HTTP 403 to non-browser clients; "
                "use an authorized `DATA_GOV_IN_API_KEY` in `.env` or manually download via browser."
            ),
        }
    except requests.RequestException as exc:
        return {"ok": False, "status_code": None, "resources": [], "note": str(exc)}


def parse_karnataka_ogd_vehicle_csv(file_bytes: bytes, filename: str) -> dict[str, Any]:
    """
    Inspect a user-downloaded Karnataka OGD Vehicle Statistics CSV cleanly.

    Explicitly determines whether EV/Fuel breakdown columns exist; refuses to present
    all-vehicle counts as EV-specific counts when EV columns are absent.
    """
    df = read_tabular_or_spatial_upload(file_bytes, filename)
    cols_low = [str(c).strip().lower() for c in df.columns]
    has_fuel_or_ev = any(any(k in c for k in ("fuel", "ev", "electric", "battery")) for c in cols_low)
    return {
        "df": df,
        "row_count": len(df),
        "columns": list(df.columns),
        "supports_ev_filtering": has_fuel_or_ev,
        "classification": "EV_FILTERABLE_STATISTICS" if has_fuel_or_ev else "ALL_VEHICLE_CATEGORIES_ONLY_NOT_EV_SPECIFIC",
        "license": "Government Open Data License - India (GODL)",
        "api_key_configured": bool(os.environ.get("DATA_GOV_IN_API_KEY", "").strip()),
    }
