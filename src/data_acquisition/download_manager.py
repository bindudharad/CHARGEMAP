"""Permitted HTTP downloader, SHA-256 archival, and dependency-light file readers (CSV/XLSX/GeoJSON)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import time
from typing import Any
import zipfile
import xml.etree.ElementTree as ET

import geopandas as gpd
import pandas as pd
import requests


@dataclass(frozen=True)
class DownloadResult:
    """Audit record of a permitted file retrieval or cache hit."""

    ok: bool
    status_code: int | None
    local_path: Path | None
    sha256: str | None
    byte_size: int
    retrieved_at_utc: str
    from_cache: bool
    message: str


def read_xlsx_clean(path_or_bytes: Path | str | bytes, sheet_index: int = 1) -> pd.DataFrame:
    """
    Read a standard OOXML `.xlsx` worksheet cleanly using stdlib zipfile + ElementTree
    (works without external `openpyxl`).
    """
    raw = (
        path_or_bytes
        if isinstance(path_or_bytes, (bytes, bytearray))
        else Path(path_or_bytes).read_bytes()
    )
    zf = zipfile.ZipFile(io.BytesIO(raw))
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

    shared: list[str] = []
    if "xl/sharedStrings.xml" in zf.namelist():
        ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
        for si in ss_root.findall(f"{ns}si"):
            shared.append("".join(t.text or "" for t in si.iter(f"{ns}t")))

    sheet_name = f"xl/worksheets/sheet{int(sheet_index)}.xml"
    if sheet_name not in zf.namelist():
        candidates = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
        if not candidates:
            raise ValueError("No worksheets found inside XLSX archive.")
        sheet_name = candidates[0]

    sheet_root = ET.fromstring(zf.read(sheet_name))
    parsed_rows: list[list[str]] = []
    for row in sheet_root.iter(f"{ns}row"):
        vals: list[str] = []
        for c in row.findall(f"{ns}c"):
            c_type = c.get("t", "")
            v = c.find(f"{ns}v")
            if v is not None and v.text is not None:
                if c_type == "s":
                    vals.append(shared[int(v.text)].replace("\xa0", " ").strip())
                else:
                    vals.append(v.text.strip())
            else:
                vals.append("")
        if any(vals):
            parsed_rows.append(vals)

    if not parsed_rows:
        return pd.DataFrame()
    # Find header row with most non-empty columns among first 5 rows
    hdr_idx = max(range(min(5, len(parsed_rows))), key=lambda idx: sum(bool(x) for x in parsed_rows[idx]))
    headers = [h or f"col_{i}" for i, h in enumerate(parsed_rows[hdr_idx])]
    width = len(headers)
    body = [r[:width] + [""] * max(0, width - len(r)) for r in parsed_rows[hdr_idx + 1 :]]
    return pd.DataFrame(body, columns=headers)


def read_tabular_or_spatial_upload(
    file_bytes: bytes,
    filename: str,
) -> pd.DataFrame | gpd.GeoDataFrame:
    """Parse user-uploaded CSV, XLSX, JSON, GeoJSON, or zipped Shapefile safely with encoding fallbacks."""
    low = filename.strip().lower()
    if low.endswith(".csv"):
        for enc in ("utf-8", "utf-8-sig", "cp1252", "latin1"):
            try:
                return pd.read_csv(io.BytesIO(file_bytes), encoding=enc)
            except UnicodeDecodeError:
                continue
        raise ValueError(f"Could not decode CSV '{filename}' with UTF-8, Windows-1252, or Latin-1.")
    if low.endswith(".xlsx"):
        return read_xlsx_clean(file_bytes)
    if low.endswith(".geojson") or low.endswith(".gpkg") or low.endswith(".zip"):
        return gpd.read_file(io.BytesIO(file_bytes))
    if low.endswith(".json"):
        payload = json.loads(file_bytes.decode("utf-8"))
        if isinstance(payload, list):
            return pd.DataFrame(payload)
        if isinstance(payload, dict) and "records" in payload:
            return pd.DataFrame(payload["records"])
        raise ValueError(f"Unsupported JSON table shape in '{filename}'.")
    raise ValueError(f"Unsupported file format for '{filename}'. Use CSV, XLSX, GeoJSON, GPKG, or ZIP Shapefile.")


def fetch_permitted_file(
    url: str,
    dest_path: Path,
    timeout_sec: float = 35.0,
    max_retries: int = 2,
    overwrite: bool = False,
    min_delay_sec: float = 0.5,
) -> DownloadResult:
    """
    Download an openly permitted public resource, keeping raw storage immutable unless overwrite=True.
    """
    now_utc = datetime.now(timezone.utc).isoformat()
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if dest_path.exists() and not overwrite:
        raw = dest_path.read_bytes()
        return DownloadResult(
            ok=True,
            status_code=200,
            local_path=dest_path,
            sha256=hashlib.sha256(raw).hexdigest(),
            byte_size=len(raw),
            retrieved_at_utc=now_utc,
            from_cache=True,
            message=f"Loaded immutable cached raw resource '{dest_path.name}'.",
        )

    headers = {"User-Agent": "ChargeMap-Research-Audit/1.0"}
    last_err = ""
    last_code: int | None = None
    for attempt in range(max_retries + 1):
        if attempt > 0:
            time.sleep(min_delay_sec * attempt)
        try:
            r = requests.get(url, headers=headers, timeout=float(timeout_sec))
            last_code = int(r.status_code)
            if r.status_code in (401, 403, 404):
                return DownloadResult(
                    ok=False,
                    status_code=last_code,
                    local_path=None,
                    sha256=None,
                    byte_size=0,
                    retrieved_at_utc=now_utc,
                    from_cache=False,
                    message=f"Permitted fetch blocked or missing (HTTP {r.status_code}) at {url}; no bypass attempted.",
                )
            r.raise_for_status()
            dest_path.write_bytes(r.content)
            return DownloadResult(
                ok=True,
                status_code=last_code,
                local_path=dest_path,
                sha256=hashlib.sha256(r.content).hexdigest(),
                byte_size=len(r.content),
                retrieved_at_utc=now_utc,
                from_cache=False,
                message=f"Downloaded {len(r.content):,} bytes cleanly.",
            )
        except requests.RequestException as exc:
            last_err = str(exc)

    return DownloadResult(
        ok=False,
        status_code=last_code,
        local_path=None,
        sha256=None,
        byte_size=0,
        retrieved_at_utc=now_utc,
        from_cache=False,
        message=f"Request failed after {max_retries + 1} attempt(s): {last_err}",
    )
