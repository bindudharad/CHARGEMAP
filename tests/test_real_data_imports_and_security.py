"""Tests for real-world file importers (PDF, HTML, XLSX, CSV, GeoTIFF), error handling, and security."""

from __future__ import annotations

from pathlib import Path
import re

import pandas as pd
import pytest

from src.data_acquisition.bee_ev_yatra_importer import (
    parse_bee_state_nodal_agency_xlsx,
    parse_mhi_pib_2246042_html,
)
from src.data_acquisition.download_manager import read_tabular_or_spatial_upload
from src.data_quality.source_validation import compute_file_sha256, validate_no_pii

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_RW = PROJECT_ROOT / "data" / "raw" / "real_world"


def test_mhi_pib_html_parser_extracts_karnataka_summary() -> None:
    html_path = RAW_RW / "government_snapshots" / "mhi_pib_2246042_20260327.html"
    assert html_path.exists()
    res = parse_mhi_pib_2246042_html(html_path)
    assert res["sha256"] == compute_file_sha256(html_path)
    ka = res["karnataka_summary"]
    assert ka is not None
    assert ka["omc_total_installed_5yr"] == 2400
    assert ka["omc_total_operational"] == 2039
    assert "Tier-2" in res["tier2_3_disclosure"]


def test_bee_sna_xlsx_parser_confirms_bescom_for_karnataka() -> None:
    xlsx_path = RAW_RW / "government_snapshots" / "bee_state_nodal_agency_ev.xlsx"
    assert xlsx_path.exists()
    df = parse_bee_state_nodal_agency_xlsx(xlsx_path)
    assert len(df) > 10
    flat_text = " ".join(df.astype(str).to_numpy().ravel().tolist()).lower()
    assert "karnataka" in flat_text
    assert "bengaluru electricity supply" in flat_text or "bescom" in flat_text


def test_tabular_upload_reader_handles_csv_and_rejects_bad_format() -> None:
    csv_bytes = b"col_a,col_b\n1,hello\n2,world\n"
    df = read_tabular_or_spatial_upload(csv_bytes, "sample.csv")
    assert list(df.columns) == ["col_a", "col_b"]
    assert len(df) == 2

    with pytest.raises(ValueError, match="Unsupported file format"):
        read_tabular_or_spatial_upload(b"binary", "bad.exe")


def test_security_gitignore_env_and_no_hardcoded_secrets() -> None:
    gitignore = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".env" in gitignore
    assert (PROJECT_ROOT / ".env.example").exists()

    secret_re = re.compile(r"(AIza[0-9A-Za-z\-_]{35}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{30,})")
    for folder in (PROJECT_ROOT / "src" / "data_acquisition", PROJECT_ROOT / "src" / "data_quality"):
        for py_file in folder.glob("*.py"):
            text = py_file.read_text(encoding="utf-8")
            assert not secret_re.search(text), f"Potential hardcoded secret found in {py_file}"


def test_pii_validator_blocks_personal_columns() -> None:
    clean_df = pd.DataFrame([{"rto_code": "KA-06", "fuel_type": "PURE EV", "registration_count": 42}])
    validate_no_pii(clean_df, dataset_name="clean_rto")

    for bad_col in ("owner_name", "chassis_number", "mobile_number", "registration_number"):
        bad_df = pd.DataFrame([{bad_col: "REDACTED", "registration_count": 1}])
        with pytest.raises(ValueError, match="PII"):
            validate_no_pii(bad_df, dataset_name="pii_test")
