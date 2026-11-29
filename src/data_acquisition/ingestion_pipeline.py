"""Source-aware 12-step ingestion workflow for authorised VAHAN / Karnataka OGD EV registration exports.

Preserves immutable raw files, computes SHA-256 checksums, validates schema/types/PII/duplicates,
enforces RTO-level geographic resolution (never distributing aggregate RTO counts onto 315 grid
cells), writes cleaned analytical copies, and generates structured dataset status reports.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from src.data_acquisition.data_gov_connector import parse_karnataka_ogd_vehicle_csv
from src.data_acquisition.vahan_importer import normalize_vahan_export
from src.utils.config import DATA_DIR

DATASET_STATUSES: tuple[str, ...] = (
    "Downloaded",
    "Imported",
    "Validated",
    "Partially valid",
    "Rejected",
    "Awaiting authorised access",
    "Not available",
)


def ingest_authorised_ev_registration_file(
    file_bytes: bytes,
    filename: str,
    source_type: str,
    source_name: str,
    publication_date: str,
    license_name: str,
    data_dir: Path = DATA_DIR,
    count_definition: str = "registration_flow",
) -> dict[str, Any]:
    """
    Execute the 12-step source-aware ingestion workflow for an authorised VAHAN or Karnataka OGD file.

    Returns a structured ingestion receipt with SHA-256 checksum, dataset status, schema & duplicate
    diagnostics, geographic resolution lock (RTO_JURISDICTION), and saved file paths.
    """
    now_iso = datetime.now(timezone.utc).date().isoformat()
    sha256 = hashlib.sha256(file_bytes).hexdigest()
    safe_name = Path(filename).name.replace(" ", "_")

    raw_dir = data_dir / "raw" / "real_world" / "ev_registrations" / "ingested_raw"
    proc_dir = data_dir / "processed" / "real_world" / "ev_registrations"
    raw_dir.mkdir(parents=True, exist_ok=True)
    proc_dir.mkdir(parents=True, exist_ok=True)

    # 1. Preserve immutable raw original (never overwrite an existing different file)
    raw_path = raw_dir / f"{now_iso}_{sha256[:10]}_{safe_name}"
    if not raw_path.exists():
        raw_path.write_bytes(file_bytes)

    receipt: dict[str, Any] = {
        "filename": safe_name,
        "raw_preserved_path": str(raw_path),
        "sha256": sha256,
        "source_type": source_type,
        "source_name": source_name,
        "access_date": now_iso,
        "publication_date": publication_date,
        "license": license_name,
        "geographic_resolution": "RTO_JURISDICTION (NOT disaggregated to 500 m municipal grid cells)",
        "is_observed_charging_demand": False,
        "status": "Rejected",
        "errors": [],
        "warnings": [],
    }

    stype = source_type.strip().upper()
    if stype == "VAHAN":
        try:
            norm = normalize_vahan_export(
                file_bytes=file_bytes,
                filename=safe_name,
                source_published_date=publication_date,
                count_definition=count_definition,
            )
            df: pd.DataFrame = norm["df"]
            dup_cols = [c for c in ("rto_office", "vehicle_category", "fuel_type", "year", "month") if c in df.columns]
            dup_count = int(df.duplicated(subset=dup_cols).sum()) if dup_cols else 0
            missing_counts = {col: int(df[col].isna().sum()) for col in df.columns if df[col].isna().any()}

            cleaned_path = proc_dir / f"vahan_validated_{now_iso}_{sha256[:10]}.csv"
            df.to_csv(cleaned_path, index=False, encoding="utf-8")

            bev_total = int(df.loc[df["ev_type"] == "BEV", "registration_count"].sum())
            hybrid_total = int(df.loc[df["ev_type"] == "HYBRID_NOT_BEV", "registration_count"].sum())
            status = "Partially valid" if dup_count > 0 else "Validated"
            if dup_count > 0:
                receipt["warnings"].append(f"Detected {dup_count} duplicate RTO/category/fuel/period row(s); preserved for audit.")

            receipt.update({
                "status": status,
                "cleaned_analytical_path": str(cleaned_path),
                "row_count": int(len(df)),
                "duplicate_row_count": dup_count,
                "missing_value_columns": missing_counts,
                "bev_registration_total": bev_total,
                "hybrid_registration_total": hybrid_total,
                "rto_offices": sorted({str(x) for x in df["rto_office"].dropna().unique()}),
                "scope_note": norm["scope_note"],
            })
        except Exception as exc:
            receipt["status"] = "Rejected"
            receipt["errors"].append(str(exc))
    elif stype == "KARNATAKA_OGD":
        try:
            parsed = parse_karnataka_ogd_vehicle_csv(file_bytes, safe_name)
            df = parsed["df"]
            dup_count = int(df.duplicated().sum())
            missing_counts = {col: int(df[col].isna().sum()) for col in df.columns if df[col].isna().any()}
            supports_ev = bool(parsed["supports_ev_filtering"])

            cleaned_path = proc_dir / f"karnataka_ogd_{now_iso}_{sha256[:10]}.csv"
            df.to_csv(cleaned_path, index=False, encoding="utf-8")

            if not supports_ev:
                receipt["warnings"].append(
                    "File contains general vehicle statistics WITHOUT EV/fuel-type breakdown; "
                    "cannot be treated as EV-specific registration counts."
                )
            receipt.update({
                "status": "Validated" if supports_ev and dup_count == 0 else "Partially valid",
                "cleaned_analytical_path": str(cleaned_path),
                "row_count": int(len(df)),
                "columns": parsed["columns"],
                "supports_ev_filtering": supports_ev,
                "classification": parsed["classification"],
                "duplicate_row_count": dup_count,
                "missing_value_columns": missing_counts,
            })
        except Exception as exc:
            receipt["status"] = "Rejected"
            receipt["errors"].append(str(exc))
    else:
        receipt["status"] = "Rejected"
        receipt["errors"].append(f"Unsupported source_type '{source_type}'. Expected 'VAHAN' or 'KARNATAKA_OGD'.")

    # 12. Write per-import quality receipt JSON
    report_path = proc_dir / f"ingestion_receipt_{now_iso}_{sha256[:10]}.json"
    report_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    receipt["quality_report_path"] = str(report_path)
    return receipt
