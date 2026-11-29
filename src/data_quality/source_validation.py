"""Source authority hierarchy, SHA-256 file integrity, license & PII privacy guards."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Iterable, Sequence

import pandas as pd

SOURCE_TIER_LABELS: dict[str, str] = {
    "A": "Official, geographically specific, directly documented government source",
    "B": "Official aggregate government statistics with limited spatial resolution",
    "C": "Official operator / SNA records or documented operator locator",
    "D": "Open community-mapped geographical information (e.g., OSM ODbL)",
    "E": "Derived or spatially disaggregated/modelled estimates",
    "F": "Synthetic demonstration prototype records",
}

FORBIDDEN_PII_PATTERNS: tuple[str, ...] = (
    r"vehicle_?reg",
    r"reg_?no",
    r"registration_?number",
    r"chassis",
    r"engine_?no",
    r"owner_?name",
    r"customer_?name",
    r"user_?name",
    r"user_?id",
    r"phone",
    r"mobile",
    r"email",
    r"home_?address",
    r"residential_?address",
    r"aadhaar",
    r"pan_?no",
    r"payment_?id",
    r"transaction_?id",
    r"card_?number",
)


def compute_file_sha256(path: Path | str) -> str:
    """Compute SHA-256 hex digest of an immutable raw or processed data file."""
    p = Path(path)
    if not p.exists() or not p.is_file():
        raise FileNotFoundError(f"Cannot hash missing file: {p}")
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def detect_pii_columns(columns: Iterable[str]) -> list[str]:
    """Identify any column names resembling personal identifiers or payment/vehicle plate PII."""
    flagged: list[str] = []
    for col in columns:
        norm = str(col).strip().lower()
        if any(re.search(pat, norm) for pat in FORBIDDEN_PII_PATTERNS):
            flagged.append(str(col))
    return flagged


def validate_no_pii(df: pd.DataFrame, dataset_name: str = "dataset") -> None:
    """Enforce Part 6.3 / Part 23 privacy compliance by rejecting DataFrames carrying PII fields."""
    bad = detect_pii_columns(df.columns)
    if bad:
        raise ValueError(
            f"Privacy compliance violation in '{dataset_name}': disallowed PII column(s) detected: {bad}. "
            "Only non-personal aggregated or facility-level fields may be imported."
        )


def validate_source_tier(tier: str) -> str:
    """Validate internal evidence classification tier A–F."""
    t = str(tier).strip().upper()
    if t not in SOURCE_TIER_LABELS:
        raise ValueError(f"Invalid source confidence tier '{tier}'. Expected one of {list(SOURCE_TIER_LABELS)}.")
    return t


def validate_license_metadata(license_name: str | None, attribution: str | None) -> tuple[bool, str]:
    """Check whether license and attribution metadata are present and clear for display/export."""
    lic = (license_name or "").strip()
    attr = (attribution or "").strip()
    if not lic or lic.lower() in {"unknown", "unspecified", "none"}:
        return False, "License unclear or unspecified; redistribution restricted pending legal check."
    if "odbl" in lic.lower() and "openstreetmap" not in attr.lower():
        return False, "OpenStreetMap ODbL dataset requires explicit '© OpenStreetMap contributors' attribution."
    return True, f"Verified license '{lic}' with attribution."
