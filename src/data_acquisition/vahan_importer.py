"""Permitted VAHAN public report manual CSV/XLSX importer & validation (no CAPTCHA bypass)."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from pathlib import Path
from typing import Any

import pandas as pd

from src.data_acquisition.download_manager import read_tabular_or_spatial_upload
from src.data_quality.schema_validation import validate_ev_registration_schema
from src.data_quality.source_validation import validate_no_pii


VAHAN_TEMPLATE_COLUMNS: tuple[str, ...] = (
    "state",
    "district",
    "rto_office",
    "rto_code",
    "vehicle_category",
    "fuel_type",
    "year",
    "month",
    "period_type",
    "registration_count",
    "count_definition",
    "registration_status_filter",
    "observation_as_of",
)


def write_vahan_import_template(dest_path: Path | str) -> Path:
    """Create a documented blank CSV template matching VAHAN public dashboard export filters."""
    p = Path(dest_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(columns=list(VAHAN_TEMPLATE_COLUMNS)).to_csv(p, index=False, encoding="utf-8")
    return p


def classify_ev_type_honestly(fuel_raw: Any) -> str:
    """Classify fuel strings into BEV vs HYBRID vs NON_EV strictly without calling hybrids BEVs."""
    s = str(fuel_raw or "").strip().upper()
    if "HYBRID" in s or "PHEV" in s or "HEV" in s or "MILD" in s or "STRONG" in s:
        return "HYBRID_NOT_BEV"
    if s in ("PURE EV", "ELECTRIC(BOV)", "ELECTRIC", "BOV", "EV", "BATTERY ELECTRIC"):
        return "BEV"
    if "ELECTRIC" in s or "BOV" in s:
        return "BEV"
    return "OTHER_OR_UNSPECIFIED"


def normalize_vahan_export(
    file_bytes: bytes,
    filename: str,
    source_published_date: str = "User-exported VAHAN snapshot",
    count_definition: str = "registration_flow",
    default_rto_scope_note: str = "RTO jurisdiction covers entire Tumakuru RTO administrative division, NOT exclusively municipal city limits.",
) -> dict[str, Any]:
    """
    Validate and normalize an officially exported VAHAN CSV/XLSX file into `ev_registration_observations`.

    Strictly checks for PII, separates BEV from Hybrids, distinguishes registration_flow from
    active_vehicle_stock, and preserves RTO-level spatial scope.
    """
    sha256 = hashlib.sha256(file_bytes).hexdigest()
    raw_df = read_tabular_or_spatial_upload(file_bytes, filename)
    validate_no_pii(raw_df, filename)

    col_map = {str(c).strip().lower(): c for c in raw_df.columns}

    def _pick(*candidates: str) -> str | None:
        return next((col_map[k] for k in candidates if k in col_map), None)

    cnt_col = _pick("registration_count", "count", "total", "registrations", "vehicles")
    fuel_col = _pick("fuel_type", "fuel", "fuel_desc")
    cat_col = _pick("vehicle_category", "category", "vehicle_class", "vch_catg")
    year_col = _pick("year", "regn_year")
    if not cnt_col or not year_col:
        raise ValueError(
            "VAHAN import requires at least 'year' and a numeric 'registration_count' / 'count' column."
        )

    month_col = _pick("month", "regn_month")
    state_col = _pick("state")
    dist_col = _pick("district")
    rto_col = _pick("rto_office", "rto", "office")
    rto_code_col = _pick("rto_code", "office_code")
    obs_col = _pick("observation_as_of", "as_of_date")
    cdef_col = _pick("count_definition")

    now_utc = datetime.now(timezone.utc).date().isoformat()
    norm_rows: list[dict[str, Any]] = []
    for idx, row in raw_df.iterrows():
        fuel_val = str(row[fuel_col]).strip() if fuel_col else "UNSPECIFIED"
        ev_cls = classify_ev_type_honestly(fuel_val)
        cdef_val = str(row[cdef_col]).strip() if cdef_col else count_definition
        cnt_val = pd.to_numeric(row[cnt_col], errors="coerce")
        if pd.isna(cnt_val) or cnt_val < 0:
            raise ValueError(f"Invalid registration count on row {idx}: {row[cnt_col]}")

        rto_val = str(row[rto_col]).strip() if rto_col else "Tumkur RTO (KA-06)"
        norm_rows.append(
            {
                "record_id": f"VAHAN_{sha256[:8]}_{idx + 1:05d}",
                "source_id": "VAHAN_MORTH_OFFICIAL_EXPORT",
                "source_record_id": f"row_{idx + 1}",
                "reporting_authority": "Ministry of Road Transport & Highways (VAHAN)",
                "state": str(row[state_col]).strip() if state_col else "Karnataka",
                "district": str(row[dist_col]).strip() if dist_col else None,
                "rto_office": rto_val,
                "rto_code": str(row[rto_code_col]).strip() if rto_code_col else None,
                "administrative_level": "RTO_JURISDICTION",
                "vehicle_category": str(row[cat_col]).strip() if cat_col else "All Categories",
                "fuel_type": fuel_val,
                "ev_type": ev_cls,
                "year": int(pd.to_numeric(row[year_col])),
                "month": int(pd.to_numeric(row[month_col])) if month_col and pd.notna(row[month_col]) else None,
                "period_type": "monthly" if (month_col and pd.notna(row[month_col])) else "annual",
                "registration_count": int(cnt_val),
                "count_definition": cdef_val,
                "registration_status_filter": str(row.get("registration_status_filter", "Official Export")).strip(),
                "source_published_date": source_published_date,
                "observation_as_of": str(row[obs_col]).strip() if obs_col else now_utc,
                "retrieved_at": now_utc,
                "license": "Government of India VAHAN Public Portal Terms",
                "provenance": "OFFICIAL_EV_ADOPTION_STATISTICS",
                "quality_status": "VALIDATED_WITH_LIMITATIONS",
                "scope_limitation_note": default_rto_scope_note,
            }
        )

    out_df = pd.DataFrame(norm_rows)
    rep = validate_ev_registration_schema(out_df)
    if not rep.passed:
        raise ValueError(f"VAHAN schema check failed: {rep.errors}")
    return {
        "sha256": sha256,
        "df": out_df,
        "schema_report": rep,
        "scope_note": default_rto_scope_note,
    }
