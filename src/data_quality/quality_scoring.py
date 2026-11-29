"""Multi-dimensional transparent dataset quality scoring and strict status enum."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

QUALITY_STATUSES: tuple[str, ...] = (
    "VERIFIED",
    "VALIDATED_WITH_LIMITATIONS",
    "PARTIALLY_VERIFIED",
    "UNVERIFIED",
    "STALE",
    "INVALID",
    "DUPLICATE_REVIEW",
    "UNAVAILABLE",
)


@dataclass
class MultiDimensionalQualityScore:
    """
    Transparent 7-dimension quality audit (0–100 per dimension, never hiding gaps behind 1 number).
    """

    dataset_id: str
    dataset_name: str
    quality_status: str
    authority_score: float
    geographic_precision_score: float
    temporal_recency_score: float
    completeness_score: float
    consistency_score: float
    verification_status_score: float
    license_clarity_score: float
    composite_summary_score: float
    weights_formula: str
    identified_gaps: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset_id": self.dataset_id,
            "dataset_name": self.dataset_name,
            "quality_status": self.quality_status,
            "authority_score": self.authority_score,
            "geographic_precision_score": self.geographic_precision_score,
            "temporal_recency_score": self.temporal_recency_score,
            "completeness_score": self.completeness_score,
            "consistency_score": self.consistency_score,
            "verification_status_score": self.verification_status_score,
            "license_clarity_score": self.license_clarity_score,
            "composite_summary_score": self.composite_summary_score,
            "weights_formula": self.weights_formula,
            "identified_gaps": "; ".join(self.identified_gaps) if self.identified_gaps else "None",
        }


def compute_quality_score(
    dataset_id: str,
    dataset_name: str,
    quality_status: str,
    authority_score: float,
    geographic_precision_score: float,
    temporal_recency_score: float,
    completeness_score: float,
    consistency_score: float,
    verification_status_score: float,
    license_clarity_score: float,
    identified_gaps: list[str] | None = None,
) -> MultiDimensionalQualityScore:
    """Compute a transparent multi-dimensional quality assessment using documented equal weights."""
    st = str(quality_status).strip().upper()
    if st not in QUALITY_STATUSES:
        raise ValueError(f"Unsupported quality status '{quality_status}'.")

    dims = [
        float(authority_score),
        float(geographic_precision_score),
        float(temporal_recency_score),
        float(completeness_score),
        float(consistency_score),
        float(verification_status_score),
        float(license_clarity_score),
    ]
    for d in dims:
        if not (0.0 <= d <= 100.0):
            raise ValueError(f"Dimension scores must lie in [0, 100], got {d}.")

    comp = round(sum(dims) / 7.0, 2)
    return MultiDimensionalQualityScore(
        dataset_id=dataset_id,
        dataset_name=dataset_name,
        quality_status=st,
        authority_score=round(authority_score, 1),
        geographic_precision_score=round(geographic_precision_score, 1),
        temporal_recency_score=round(temporal_recency_score, 1),
        completeness_score=round(completeness_score, 1),
        consistency_score=round(consistency_score, 1),
        verification_status_score=round(verification_status_score, 1),
        license_clarity_score=round(license_clarity_score, 1),
        composite_summary_score=comp,
        weights_formula="Equal-weighted mean across 7 explicit dimensions (1/7 each); missing data dims kept visibly separate.",
        identified_gaps=list(identified_gaps or []),
    )
