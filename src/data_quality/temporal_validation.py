"""Temporal provenance separation (published vs observed vs retrieved) & freshness policy."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class TemporalAssessment:
    """Explicit temporal audit distinguishing publication, observation, retrieval, and staleness."""

    source_published_date: str
    observation_as_of: str
    retrieved_at: str
    age_days_from_observation: int | None
    freshness_threshold_days: int
    is_stale: bool
    operational_confidence_note: str


def assess_temporal_freshness(
    observation_as_of: str,
    retrieved_at: str,
    source_published_date: str | None = None,
    reference_now_utc: datetime | None = None,
    freshness_threshold_days: int = 180,
) -> TemporalAssessment:
    """
    Evaluate dataset age relative to observation date — never download date.

    A 2025 register downloaded in Nov 2026 retains its 2025 observation date and is
    explicitly flagged stale for current-day operational status claims.
    """
    now = reference_now_utc or datetime.now(timezone.utc)
    obs_str = str(observation_as_of).strip()
    pub_str = str(source_published_date or obs_str).strip()

    obs_dt: datetime | None = None
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m", "%Y"):
        try:
            obs_dt = datetime.strptime(obs_str[:10], fmt) if fmt == "%Y-%m-%d" else datetime.strptime(obs_str, fmt)
            if obs_dt.tzinfo is None:
                obs_dt = obs_dt.replace(tzinfo=timezone.utc)
            break
        except ValueError:
            continue

    if obs_dt is None:
        return TemporalAssessment(
            source_published_date=pub_str,
            observation_as_of=obs_str,
            retrieved_at=str(retrieved_at),
            age_days_from_observation=None,
            freshness_threshold_days=int(freshness_threshold_days),
            is_stale=True,
            operational_confidence_note="Unparseable observation date; treat operational currency as unverified.",
        )

    age_days = max(0, int((now - obs_dt).days))
    stale = age_days > int(freshness_threshold_days)
    if stale:
        note = (
            f"Reference snapshot observed {age_days} day(s) prior ({obs_str}) exceeds "
            f"{freshness_threshold_days}-day freshness policy; status requires live re-verification."
        )
    else:
        note = f"Observed {age_days} day(s) ago ({obs_str}), within {freshness_threshold_days}-day freshness window."

    return TemporalAssessment(
        source_published_date=pub_str,
        observation_as_of=obs_str,
        retrieved_at=str(retrieved_at),
        age_days_from_observation=age_days,
        freshness_threshold_days=int(freshness_threshold_days),
        is_stale=stale,
        operational_confidence_note=note,
    )
