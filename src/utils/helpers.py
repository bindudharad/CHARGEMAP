"""Shared file-safety and utility helpers for ChargeMap."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile

import geopandas as gpd
import pandas as pd

from src.utils.constants import CRS_GEOGRAPHIC


def atomic_write_bytes(target_path: Path, data: bytes) -> None:
    """Write bytes to a temporary sibling file and atomically replace target_path."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(target_path.parent),
        prefix=f".{target_path.stem}_",
        suffix=".tmp",
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def atomic_write_text(target_path: Path, content: str, encoding: str = "utf-8") -> None:
    """Atomically write UTF-8 text to target_path."""
    atomic_write_bytes(target_path, content.encode(encoding))


def atomic_write_csv(df: pd.DataFrame, target_path: Path) -> None:
    """Atomically write a DataFrame as UTF-8 CSV without index."""
    atomic_write_bytes(target_path, df.to_csv(index=False).encode("utf-8"))


def atomic_write_geojson(gdf: gpd.GeoDataFrame, target_path: Path) -> None:
    """Atomically write a GeoDataFrame as EPSG:4326 GeoJSON."""
    out_gdf = gdf.to_crs(CRS_GEOGRAPHIC) if gdf.crs is not None else gdf
    atomic_write_text(target_path, out_gdf.to_json())
