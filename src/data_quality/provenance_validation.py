"""Dataset manifest, mode purity guards, version diffing, and changelog helpers."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

import pandas as pd

MODE_VERIFIED_REAL = "VERIFIED_REAL_DATA"
MODE_REAL_PLUS_PROXIES = "REAL_DATA_PLUS_MODELLED_PROXIES"
MODE_SYNTHETIC_DEMO = "SYNTHETIC_DEMONSTRATION"
MODE_COMPARATIVE = "COMPARATIVE_EVALUATION"

ALL_DATA_MODES: tuple[str, ...] = (
    MODE_VERIFIED_REAL,
    MODE_REAL_PLUS_PROXIES,
    MODE_SYNTHETIC_DEMO,
    MODE_COMPARATIVE,
)

MODE_LABELS: dict[str, str] = {
    MODE_VERIFIED_REAL: "Verified Real Data Only",
    MODE_REAL_PLUS_PROXIES: "Real Data + Modelled Demand Proxies",
    MODE_SYNTHETIC_DEMO: "Synthetic Demonstration Data",
    MODE_COMPARATIVE: "Comparative Evaluation (Real vs Synthetic)",
}


def validate_mode_purity(
    selected_mode: str,
    provenances: Sequence[str],
    context: str = "dataset",
) -> None:
    """
    Strictly prevent synthetic data from silently entering real-only mode or modelled values
    from masquerading as observed charging measurements.
    """
    mode = str(selected_mode).strip().upper()
    if mode not in ALL_DATA_MODES:
        raise ValueError(f"Unsupported ChargeMap operating mode '{selected_mode}'.")

    prov_upper = [str(p).strip().upper() for p in provenances]
    if mode == MODE_VERIFIED_REAL:
        bad_syn = [p for p in prov_upper if "SYNTHETIC" in p]
        if bad_syn:
            raise ValueError(
                f"Mode purity violation in '{context}': SYNTHETIC record(s) cannot appear in "
                f"{MODE_VERIFIED_REAL} mode ({bad_syn[:3]})."
            )
    if mode == MODE_REAL_PLUS_PROXIES:
        bad_syn = [p for p in prov_upper if "SYNTHETIC" in p]
        if bad_syn:
            raise ValueError(
                f"Mode purity violation in '{context}': SYNTHETIC record(s) rejected in real+proxy mode."
            )


def diff_dataset_snapshots(
    old_df: pd.DataFrame | None,
    new_df: pd.DataFrame,
    id_col: str,
) -> dict[str, Any]:
    """Compare two snapshot versions by ID without silently overwriting history."""
    new_ids = set(new_df[id_col].astype(str))
    if old_df is None or len(old_df) == 0:
        return {
            "previous_count": 0,
            "current_count": len(new_df),
            "added_ids": sorted(new_ids),
            "removed_ids": [],
            "unchanged_count": 0,
        }
    old_ids = set(old_df[id_col].astype(str))
    return {
        "previous_count": len(old_df),
        "current_count": len(new_df),
        "added_ids": sorted(new_ids - old_ids),
        "removed_ids": sorted(old_ids - new_ids),
        "unchanged_count": len(new_ids & old_ids),
    }


def write_dataset_manifest(
    manifest_path: Path | str,
    entries: list[dict[str, Any]],
) -> Path:
    """Persist structured dataset manifest with SHA-256 checksums, versions, and provenance."""
    out_p = Path(manifest_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "manifest_version": "1.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "entries": entries,
    }
    out_p.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    return out_p


def append_changelog_entry(
    changelog_path: Path | str,
    title: str,
    notes: str,
) -> Path:
    """Append a structured UTC entry to DATA_CHANGELOG.md without overwriting history."""
    p = Path(changelog_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    header = "# ChargeMap Real-World Data Changelog\n\n" if not p.exists() else ""
    entry = f"## [{ts}] {title}\n\n{notes}\n\n"
    if p.exists():
        existing = p.read_text(encoding="utf-8")
        p.write_text(existing.rstrip() + "\n\n" + entry, encoding="utf-8")
    else:
        p.write_text(header + entry, encoding="utf-8")
    return p
