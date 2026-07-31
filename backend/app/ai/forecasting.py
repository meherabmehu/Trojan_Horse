"""STS fill-level forecasting.

*"The system predicts when an STS will fill up, so trucks can be dispatched
before it becomes urgent."*

Method: Holt's linear trend applied to the hourly inflow series, blended with
a recency-weighted average of the most recent observations. Pure NumPy — no
model download, no training job, deterministic and instant.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import numpy as np


@dataclass(slots=True)
class Observation:
    at: datetime
    load_kg: float


@dataclass(slots=True)
class Forecast:
    current_load_kg: float
    capacity_kg: float
    fill_pct: float
    inflow_rate_kg_h: float
    trend_kg_h2: float
    minutes_to_full: int | None
    full_at: datetime | None
    minutes_to_threshold: int | None
    threshold_at: datetime | None
    confidence: float
    confidence_band_minutes: int
    horizon: list[dict]
    method: str
    advice: str


def _aware(dt: datetime) -> datetime:
    """Treat a naive timestamp as UTC so arithmetic never raises."""
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def _holt_linear(values: np.ndarray, alpha: float = 0.5, beta: float = 0.3) -> tuple[float, float]:
    """Holt's linear (double exponential) smoothing -> (level, trend)."""
    if len(values) == 0:
        return 0.0, 0.0
    if len(values) == 1:
        return float(values[0]), 0.0
    level = float(values[0])
    trend = float(values[1] - values[0])
    for v in values[1:]:
        prev_level = level
        level = alpha * float(v) + (1 - alpha) * (level + trend)
        trend = beta * (level - prev_level) + (1 - beta) * trend
    return level, trend


class FillForecaster:
    """Projects an STS fill curve forward in time."""

    def __init__(self, *, horizon_hours: int = 12, step_minutes: int = 30) -> None:
        self.horizon_hours = horizon_hours
        self.step_minutes = step_minutes

    def forecast(
        self,
        observations: Sequence[Observation],
        *,
        capacity_kg: float,
        current_load_kg: float,
        threshold_pct: float = 80.0,
        now: datetime | None = None,
    ) -> Forecast:
        now = now or datetime.now(UTC)
        capacity_kg = max(capacity_kg, 1e-6)
        fill_pct = round(current_load_kg / capacity_kg * 100, 2)

        rate, trend, confidence, method = self._estimate_rate(observations, now)

        # Project the curve forward, allowing the inflow rate itself to drift.
        horizon: list[dict] = []
        steps = int(self.horizon_hours * 60 / self.step_minutes)
        load = current_load_kg
        minutes_to_full: int | None = None
        minutes_to_threshold: int | None = None
        threshold_kg = capacity_kg * threshold_pct / 100.0
        dt_h = self.step_minutes / 60.0

        if current_load_kg >= threshold_kg:
            minutes_to_threshold = 0

        for i in range(1, steps + 1):
            step_rate = max(0.0, rate + trend * (i * dt_h) * 0.5)
            load = min(capacity_kg, load + step_rate * dt_h)
            minute = i * self.step_minutes
            horizon.append(
                {
                    "at": (now + timedelta(minutes=minute)).isoformat(),
                    "minutes": minute,
                    "load_kg": round(load, 2),
                    "fill_pct": round(load / capacity_kg * 100, 2),
                }
            )
            if minutes_to_threshold is None and load >= threshold_kg:
                minutes_to_threshold = minute
            if minutes_to_full is None and load >= capacity_kg - 1e-6:
                minutes_to_full = minute

        band = self._confidence_band(minutes_to_full or minutes_to_threshold, confidence)

        return Forecast(
            current_load_kg=round(current_load_kg, 2),
            capacity_kg=round(capacity_kg, 2),
            fill_pct=fill_pct,
            inflow_rate_kg_h=round(rate, 2),
            trend_kg_h2=round(trend, 3),
            minutes_to_full=minutes_to_full,
            full_at=now + timedelta(minutes=minutes_to_full) if minutes_to_full else None,
            minutes_to_threshold=minutes_to_threshold,
            threshold_at=(
                now + timedelta(minutes=minutes_to_threshold)
                if minutes_to_threshold is not None
                else None
            ),
            confidence=confidence,
            confidence_band_minutes=band,
            horizon=horizon,
            method=method,
            advice=self._advice(fill_pct, minutes_to_full, minutes_to_threshold, rate),
        )

    # ------------------------------------------------------------------
    def _estimate_rate(
        self, observations: Sequence[Observation], now: datetime
    ) -> tuple[float, float, float, str]:
        """Returns (kg/hour, trend kg/hour², confidence 0-1, method name)."""
        obs = sorted(
            (Observation(at=_aware(o.at), load_kg=o.load_kg) for o in observations),
            key=lambda o: o.at,
        )
        if len(obs) < 2:
            return 0.0, 0.0, 0.15, "insufficient-history"

        # Per-interval inflow rates, ignoring the drops caused by truck pickups.
        rates: list[float] = []
        weights: list[float] = []
        for a, b in zip(obs, obs[1:], strict=False):
            hours = (b.at - a.at).total_seconds() / 3600.0
            if hours <= 0.01:
                continue
            delta = b.load_kg - a.load_kg
            if delta < 0:
                continue  # STS was emptied — not an inflow observation
            rates.append(delta / hours)
            age_h = max(0.0, (now - b.at).total_seconds() / 3600.0)
            weights.append(math.exp(-age_h / 8.0))  # 8-hour recency half-life

        if not rates:
            return 0.0, 0.0, 0.2, "no-inflow-observed"

        arr = np.asarray(rates, dtype=float)
        w = np.asarray(weights, dtype=float)
        weighted = float(np.average(arr, weights=w)) if w.sum() > 0 else float(arr.mean())

        level, trend = _holt_linear(arr)
        # Blend: Holt reacts to trend, the weighted mean keeps it stable.
        rate = max(0.0, 0.6 * weighted + 0.4 * max(0.0, level))

        # Confidence from sample size and dispersion.
        n_factor = min(1.0, len(arr) / 12.0)
        cv = float(arr.std() / arr.mean()) if arr.mean() > 0 else 1.0
        stability = 1.0 / (1.0 + cv)
        confidence = round(max(0.15, min(0.95, 0.35 * n_factor + 0.65 * stability)), 2)

        method = "holt-linear+recency-weighted" if len(arr) >= 4 else "recency-weighted"
        return rate, float(trend), confidence, method

    @staticmethod
    def _confidence_band(minutes: int | None, confidence: float) -> int:
        if not minutes:
            return 0
        return int(round(minutes * (1.0 - confidence) * 0.5))

    @staticmethod
    def _advice(
        fill_pct: float, to_full: int | None, to_threshold: int | None, rate: float
    ) -> str:
        if fill_pct >= 99:
            return "Station is full. Halt van intake and escalate the truck request now."
        if to_full is not None and to_full <= 60:
            return (
                f"Critical — projected full in about {to_full} minutes. "
                "Request a truck immediately."
            )
        if to_threshold is not None and to_threshold <= 90:
            return (
                f"Approaching the dispatch threshold in roughly {to_threshold} minutes. "
                "Raise a truck request now to avoid an overflow."
            )
        if rate < 1:
            return "Inflow is negligible right now. No action needed."
        return (
            f"Steady inflow of about {rate:.0f} kg/h. "
            "No dispatch needed yet — recheck within the hour."
        )


forecaster = FillForecaster()


async def narrate_forecast(f: Forecast, sts_name: str) -> tuple[str, str]:
    """Optional LLM narration of a forecast. Returns (text, source)."""
    from app.ai.orchestrator import cache_key, orchestrator

    def _fallback() -> str:
        if f.minutes_to_full:
            h, m = divmod(f.minutes_to_full, 60)
            when = f"{h}h {m:02d}m" if h else f"{m} minutes"
            return (
                f"{sts_name} is {f.fill_pct:.0f}% full and taking in roughly "
                f"{f.inflow_rate_kg_h:.0f} kg per hour. At this rate it reaches capacity "
                f"in about {when} (±{f.confidence_band_minutes} min). {f.advice}"
            )
        return (
            f"{sts_name} is {f.fill_pct:.0f}% full with an inflow of about "
            f"{f.inflow_rate_kg_h:.0f} kg/h. It is not projected to fill within the next "
            f"{f.horizon and len(f.horizon) // 2 or 12} hours. {f.advice}"
        )

    result = await orchestrator.generate(
        system=(
            "You are the operations analyst for a municipal waste system. "
            "Write two short sentences for a station manager: the situation, then the action. "
            "Be concrete, use the numbers given, no bullet points, no preamble."
        ),
        prompt=(
            f"Station: {sts_name}\n"
            f"Current fill: {f.fill_pct}% ({f.current_load_kg:.0f} of {f.capacity_kg:.0f} kg)\n"
            f"Inflow rate: {f.inflow_rate_kg_h:.1f} kg/h (trend {f.trend_kg_h2:+.2f} kg/h²)\n"
            f"Projected full in: {f.minutes_to_full if f.minutes_to_full else 'beyond horizon'} minutes\n"
            f"Projected to hit dispatch threshold in: {f.minutes_to_threshold} minutes\n"
            f"Forecast confidence: {f.confidence:.0%}"
        ),
        fallback=_fallback,
        temperature=0.25,
        cache=cache_key("forecast", sts_name, int(f.fill_pct), f.minutes_to_full),
    )
    return result.content, result.source
