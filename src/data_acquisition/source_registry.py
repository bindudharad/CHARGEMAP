"""Central Data Source Register (`DATA_SOURCE_REGISTER.csv`) & governance helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

SOURCE_REGISTER_COLUMNS: tuple[str, ...] = (
    "source_id",
    "source_name",
    "organization",
    "source_category",
    "official_url",
    "direct_resource_url",
    "original_filename",
    "publication_date",
    "observation_period",
    "retrieval_date",
    "geographic_coverage",
    "spatial_resolution",
    "file_format",
    "fields_acquired",
    "license",
    "reuse_restrictions",
    "attribution_requirements",
    "retrieval_method",
    "data_status",
    "quality_status",
    "last_verified_date",
    "notes",
)


def build_source_register_df(records: list[dict[str, Any]]) -> pd.DataFrame:
    """Normalize source registry records to the full governance column schema."""
    normalized: list[dict[str, Any]] = []
    for rec in records:
        row = {col: rec.get(col, "") for col in SOURCE_REGISTER_COLUMNS}
        normalized.append(row)
    return pd.DataFrame(normalized, columns=list(SOURCE_REGISTER_COLUMNS))


def save_source_register_csv(records: list[dict[str, Any]], csv_path: Path | str) -> Path:
    """Persist DATA_SOURCE_REGISTER.csv cleanly under data/metadata/."""
    p = Path(csv_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    df = build_source_register_df(records)
    df.to_csv(p, index=False, encoding="utf-8")
    return p
