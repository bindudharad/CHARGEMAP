"""Atomic run artifact persistence and run history management under data/analysis_runs/."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.utils.config import DATA_DIR
from src.utils.helpers import atomic_write_bytes, atomic_write_text
from src.workflow.workflow_models import IntegratedWorkflowRun
from src.workflow.workflow_report import build_all_workflow_exports, build_workflow_manifest_dict

ANALYSIS_RUNS_DIR = DATA_DIR / "analysis_runs"

ARTIFACT_SUBDIRS: tuple[str, ...] = (
    "inputs",
    "distance_similarity",
    "clustering",
    "coverage",
    "optimization",
    "reports",
    "exports",
    "logs",
)

_FILENAME_TO_SUBDIR: dict[str, str] = {
    "01_master_analytical_dataset.csv": "inputs",
    "02_distance_analysis.csv": "distance_similarity",
    "03_similarity_results.csv": "distance_similarity",
    "04_clustering_assignments.csv": "clustering",
    "05_cluster_summaries.csv": "clustering",
    "06_coverage_results.csv": "coverage",
    "07_underserved_areas.csv": "coverage",
    "08_optimization_selected_locations.csv": "optimization",
    "09_optimization_coverage_improvement.csv": "optimization",
    "10_final_scenario_comparison.csv": "exports",
    "11_master_gis_results.geojson": "exports",
    "12_workflow_configuration.json": "inputs",
    "13_workflow_manifest.json": "logs",
    "14_final_analytical_report.pdf": "reports",
    "15_final_analytical_report.md": "reports",
    "16_final_analytical_report.html": "reports",
    "17_candidate_cell_traceability.csv": "optimization",
}


def save_workflow_run_artifacts(
    run: IntegratedWorkflowRun,
    runs_root: Path = ANALYSIS_RUNS_DIR,
) -> Path:
    """
    Atomically persist all stage outputs, exports, manifest, and reports for a workflow run
    under data/analysis_runs/<workflow_run_id>/ without overwriting source datasets or prior runs.
    """
    run_dir = runs_root / run.workflow_run_id
    for sub in ARTIFACT_SUBDIRS:
        (run_dir / sub).mkdir(parents=True, exist_ok=True)

    exports = build_all_workflow_exports(run)
    for fname, payload in exports.items():
        sub = _FILENAME_TO_SUBDIR.get(fname, "exports")
        atomic_write_bytes(run_dir / sub / fname, payload)
        # Also place consolidated copies inside exports/ for easy single-folder download
        if sub != "exports":
            atomic_write_bytes(run_dir / "exports" / fname, payload)

    # Save structured stage execution log
    manifest = build_workflow_manifest_dict(run)
    atomic_write_text(run_dir / "logs" / "workflow_manifest.json", json.dumps(manifest, indent=2, default=str))
    run.artifact_dir = str(run_dir)
    return run_dir


def list_saved_workflow_runs(runs_root: Path = ANALYSIS_RUNS_DIR) -> list[dict[str, Any]]:
    """Discover previously persisted workflow run manifests ordered newest-first."""
    if not runs_root.exists():
        return []
    entries: list[dict[str, Any]] = []
    for child in sorted(runs_root.iterdir(), reverse=True):
        if not child.is_dir():
            continue
        manifest_path = child / "logs" / "workflow_manifest.json"
        if not manifest_path.exists():
            continue
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            entries.append(
                {
                    "workflow_run_id": data.get("workflow_run_id", child.name),
                    "timestamp_utc": data.get("timestamp_utc", ""),
                    "overall_status": data.get("overall_status", "UNKNOWN"),
                    "dataset_fingerprint": data.get("dataset_fingerprint", ""),
                    "config_fingerprint": data.get("config_fingerprint", ""),
                    "artifact_dir": str(child),
                }
            )
        except (OSError, ValueError):
            continue
    return entries


def load_workflow_manifest(
    workflow_run_id: str,
    runs_root: Path = ANALYSIS_RUNS_DIR,
) -> dict[str, Any] | None:
    """Load saved workflow manifest JSON for a historical run."""
    path = runs_root / workflow_run_id / "logs" / "workflow_manifest.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
