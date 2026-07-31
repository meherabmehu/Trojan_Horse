"""Anomaly detection.

*"Anomaly detection flags unusual amounts."*

Three complementary detectors, combined into one verdict:
  1. Robust z-score (median / MAD) — resistant to the very outliers we hunt.
  2. Tukey IQR fences — catches skewed distributions the z-score misses.
  3. Rule engine — hard domain violations (capacity, trip limit, hours, SLA).

An LLM then explains the verdict in plain English and recommends an action.
The statistical verdict never depends on the LLM.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from app.models.enums import AnomalyType, Severity

# 0.6745 converts MAD into a standard-deviation-equivalent for normal data.
MAD_SCALE = 0.6745


@dataclass(slots=True)
class Verdict:
    is_anomaly: bool
    severity: Severity
    z_score: float
    expected: float
    observed: float
    deviation_pct: float
    method: str
    title: str
    detail: str
    reasons: list[str] = field(default_factory=list)


def robust_z(observed: float, history: Sequence[float]) -> tuple[float, float, float]:
    """Returns (z_score, median, mad)."""
    if len(history) < 3:
        return 0.0, float(observed), 0.0
    arr = np.asarray(history, dtype=float)
    median = float(np.median(arr))
    mad = float(np.median(np.abs(arr - median)))
    if mad < 1e-9:
        std = float(arr.std())
        if std < 1e-9:
            return (0.0 if abs(observed - median) < 1e-9 else 6.0), median, 0.0
        return float((observed - median) / std), median, 0.0
    return float(MAD_SCALE * (observed - median) / mad), median, mad


def iqr_fences(history: Sequence[float], k: float = 1.5) -> tuple[float, float]:
    if len(history) < 4:
        return float("-inf"), float("inf")
    arr = np.asarray(history, dtype=float)
    q1, q3 = float(np.percentile(arr, 25)), float(np.percentile(arr, 75))
    iqr = q3 - q1
    return q1 - k * iqr, q3 + k * iqr


def _severity_from_z(z: float) -> Severity:
    a = abs(z)
    if a >= 5:
        return Severity.CRITICAL
    if a >= 3.5:
        return Severity.HIGH
    if a >= 2.5:
        return Severity.MEDIUM
    if a >= 2.0:
        return Severity.LOW
    return Severity.INFO


class AnomalyDetector:
    def __init__(self, *, z_threshold: float = 2.5) -> None:
        self.z_threshold = z_threshold

    # -- statistical volume check ------------------------------------------
    def check_volume(
        self, observed: float, history: Sequence[float], *, label: str = "Collection"
    ) -> Verdict:
        z, median, mad = robust_z(observed, history)
        lo, hi = iqr_fences(history)
        outside_fence = observed < lo or observed > hi
        flagged = abs(z) >= self.z_threshold or (outside_fence and len(history) >= 6)

        deviation = ((observed - median) / median * 100) if median > 0 else 0.0
        reasons: list[str] = []
        if abs(z) >= self.z_threshold:
            reasons.append(
                f"Robust z-score {z:+.2f} exceeds the ±{self.z_threshold} threshold"
            )
        if outside_fence:
            reasons.append(f"Outside the Tukey fence [{lo:.1f}, {hi:.1f}] kg")
        if not reasons:
            reasons.append(f"Within normal range (z={z:+.2f})")

        direction = "higher" if observed > median else "lower"
        return Verdict(
            is_anomaly=flagged,
            severity=_severity_from_z(z) if flagged else Severity.INFO,
            z_score=round(z, 3),
            expected=round(median, 2),
            observed=round(observed, 2),
            deviation_pct=round(deviation, 1),
            method="robust-z+iqr",
            title=f"Unusual {label.lower()} volume: {observed:.1f} kg",
            detail=(
                f"{label} of {observed:.1f} kg is {abs(deviation):.0f}% {direction} than the "
                f"typical {median:.1f} kg for this source "
                f"(n={len(history)} historical records, MAD={mad:.2f})."
            ),
            reasons=reasons,
        )

    # -- weight reconciliation between driver and STS scale ----------------
    def check_variance(
        self, logged_kg: float, confirmed_kg: float, *, tolerance_pct: float = 5.0
    ) -> Verdict:
        diff = confirmed_kg - logged_kg
        pct = (abs(diff) / logged_kg * 100) if logged_kg > 0 else 0.0
        flagged = pct > tolerance_pct

        if pct > 25:
            severity = Severity.CRITICAL
        elif pct > 15:
            severity = Severity.HIGH
        elif pct > tolerance_pct:
            severity = Severity.MEDIUM
        else:
            severity = Severity.INFO

        direction = "less than" if diff < 0 else "more than"
        return Verdict(
            is_anomaly=flagged,
            severity=severity,
            z_score=round(pct / max(tolerance_pct, 1e-6), 3),
            expected=round(logged_kg, 2),
            observed=round(confirmed_kg, 2),
            deviation_pct=round((diff / logged_kg * 100) if logged_kg else 0.0, 1),
            method="tolerance-band",
            title=f"Weight mismatch of {abs(diff):.1f} kg ({pct:.1f}%)",
            detail=(
                f"The driver logged {logged_kg:.1f} kg but the station scale recorded "
                f"{confirmed_kg:.1f} kg — {abs(diff):.1f} kg {direction} declared "
                f"({pct:.1f}% variance against a {tolerance_pct:.0f}% tolerance)."
            ),
            reasons=[
                f"Variance {pct:.1f}% vs tolerance {tolerance_pct:.0f}%",
                "Possible causes: spillage in transit, scale calibration drift, "
                "or an unrecorded intermediate stop",
            ],
        )

    # -- SLA breach ---------------------------------------------------------
    def check_sla(self, wait_hours: float, *, sla_hours: float = 12.0) -> Verdict:
        flagged = wait_hours > sla_hours
        over = wait_hours - sla_hours
        if over > sla_hours:
            severity = Severity.HIGH
        elif over > sla_hours / 2:
            severity = Severity.MEDIUM
        elif flagged:
            severity = Severity.LOW
        else:
            severity = Severity.INFO
        return Verdict(
            is_anomaly=flagged,
            severity=severity,
            z_score=round(wait_hours / max(sla_hours, 1e-6), 3),
            expected=sla_hours,
            observed=round(wait_hours, 2),
            deviation_pct=round(over / sla_hours * 100, 1) if sla_hours else 0.0,
            method="sla-threshold",
            title=f"Pickup overdue by {over:.1f} hours",
            detail=(
                f"This household has waited {wait_hours:.1f} hours against a "
                f"{sla_hours:.0f}-hour service target."
            ),
            reasons=[f"Waited {wait_hours:.1f} h (target {sla_hours:.0f} h)"],
        )

    # -- ghost trip: dispatched but nothing ever arrived --------------------
    def check_ghost_trip(self, loaded_kg: float, received_kg: float) -> Verdict:
        missing = loaded_kg - received_kg
        pct = (missing / loaded_kg * 100) if loaded_kg > 0 else 0.0
        flagged = pct > 10 or (loaded_kg > 100 and received_kg <= 0)
        return Verdict(
            is_anomaly=flagged,
            severity=Severity.CRITICAL if pct > 30 else Severity.HIGH if flagged else Severity.INFO,
            z_score=round(pct / 10, 3),
            expected=round(loaded_kg, 2),
            observed=round(received_kg, 2),
            deviation_pct=round(-pct, 1),
            method="chain-reconciliation",
            title=f"{missing:.0f} kg unaccounted between STS and landfill",
            detail=(
                f"{loaded_kg:.0f} kg was loaded at the station but only {received_kg:.0f} kg "
                f"was weighed in at the landfill — a {pct:.1f}% loss along the haul."
            ),
            reasons=["Chain-of-custody reconciliation mismatch"],
        )


detector = AnomalyDetector()


ANOMALY_TITLES = {
    AnomalyType.WEIGHT_VARIANCE: "Weight variance",
    AnomalyType.UNUSUAL_VOLUME: "Unusual volume",
    AnomalyType.MISSED_SLA: "Service target breached",
    AnomalyType.GHOST_TRIP: "Unaccounted load",
    AnomalyType.OVERCAPACITY: "Capacity exceeded",
    AnomalyType.TRIP_LIMIT: "Trip limit reached",
    AnomalyType.HOURS_LIMIT: "Driving-hours limit",
    AnomalyType.ROUTE_DEVIATION: "Route deviation",
}


async def explain_anomaly(v: Verdict, atype: AnomalyType, context: str = "") -> tuple[str, str, str]:
    """LLM explanation + recommendation. Returns (explanation, recommendation, source)."""
    from app.ai.orchestrator import cache_key, orchestrator

    fallback_expl = v.detail
    fallback_reco = _fallback_recommendation(atype, v)

    result = await orchestrator.generate(
        system=(
            "You are a municipal waste-operations auditor. Given a detected anomaly, "
            "reply with strict JSON: {\"explanation\": string, \"recommendation\": string}. "
            "The explanation states in one or two sentences what likely happened and why it "
            "matters. The recommendation is one concrete action a supervisor should take now. "
            "Be measured and factual — never accuse anyone of theft."
        ),
        prompt=(
            f"Anomaly type: {atype}\n"
            f"Severity: {v.severity}\n"
            f"Expected: {v.expected}\nObserved: {v.observed}\n"
            f"Deviation: {v.deviation_pct}%\nScore: {v.z_score}\n"
            f"Detection method: {v.method}\n"
            f"Statistical notes: {'; '.join(v.reasons)}\n"
            f"Context: {context or 'none'}"
        ),
        fallback=lambda: fallback_expl,
        json_mode=True,
        temperature=0.2,
        cache=cache_key("anomaly", atype, round(v.observed, 1), round(v.expected, 1)),
    )
    if result.source != "fallback" and result.data:
        return (
            str(result.data.get("explanation") or fallback_expl),
            str(result.data.get("recommendation") or fallback_reco),
            result.source,
        )
    return fallback_expl, fallback_reco, "fallback"


def _fallback_recommendation(atype: AnomalyType, v: Verdict) -> str:
    match atype:
        case AnomalyType.WEIGHT_VARIANCE:
            return (
                "Ask the driver to confirm the route taken and check the station scale "
                "calibration log. If this driver shows repeated variances, schedule a "
                "supervised trip."
            )
        case AnomalyType.UNUSUAL_VOLUME:
            if v.observed > v.expected:
                return (
                    "Verify whether the household had an unusual event (renovation, "
                    "gathering). If it recurs, reassess the collection frequency for this address."
                )
            return "Check whether part of the waste was left behind or collected by another van."
        case AnomalyType.MISSED_SLA:
            return (
                "Assign the nearest available van to this address on its next trip and "
                "notify the resident with a revised time."
            )
        case AnomalyType.GHOST_TRIP:
            return (
                "Freeze the trip record and reconcile the STS loading log against the "
                "landfill weighbridge ticket before closing the chain."
            )
        case AnomalyType.OVERCAPACITY:
            return "Direct the vehicle to unload before accepting further collections."
        case AnomalyType.TRIP_LIMIT:
            return "Reassign remaining pickups to a van that still has trips available today."
        case AnomalyType.HOURS_LIMIT:
            return "Stand the driver down and dispatch a truck with remaining hours."
        case _:
            return "Review the record and confirm the operational log with the responsible staff."
