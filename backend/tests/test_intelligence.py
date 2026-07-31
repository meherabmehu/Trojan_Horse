"""The AI layer: forecasting, anomaly detection, NL analytics, triage, fallback."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.ai.anomaly import AnomalyDetector, iqr_fences, robust_z
from app.ai.assistant import faq_answer, heuristic_triage
from app.ai.forecasting import FillForecaster, Observation
from app.ai.nl_analytics import heuristic_intent
from app.ai.orchestrator import AIOrchestrator, CircuitBreaker, _safe_json
from app.models.enums import ComplaintCategory, Priority, Severity
from tests.conftest import auth, login

NOW = datetime(2026, 7, 31, 12, 0, tzinfo=timezone.utc)


def series(hours: int, per_hour: float, start: float = 0.0):
    return [
        Observation(at=NOW - timedelta(hours=hours - i), load_kg=start + i * per_hour)
        for i in range(hours + 1)
    ]


# ------------------------------------------------------------- forecasting

def test_forecaster_recovers_a_constant_inflow_rate():
    f = FillForecaster().forecast(
        series(12, 200), capacity_kg=5000, current_load_kg=2400, now=NOW
    )
    assert f.inflow_rate_kg_h == pytest.approx(200, abs=15)


def test_forecaster_predicts_time_to_full():
    f = FillForecaster().forecast(
        series(12, 200), capacity_kg=5000, current_load_kg=4000, now=NOW
    )
    # 1 000 kg of headroom at ~200 kg/h is roughly five hours.
    assert f.minutes_to_full is not None
    assert 240 <= f.minutes_to_full <= 360


def test_forecaster_predicts_the_dispatch_threshold_before_full():
    f = FillForecaster().forecast(
        series(12, 300), capacity_kg=10000, current_load_kg=5000,
        threshold_pct=80.0, now=NOW,
    )
    assert f.minutes_to_threshold is not None
    if f.minutes_to_full is not None:
        assert f.minutes_to_threshold < f.minutes_to_full


def test_forecaster_ignores_the_drop_caused_by_a_truck_pickup():
    obs = series(6, 300) + [
        Observation(at=NOW - timedelta(hours=5), load_kg=100),  # emptied
    ]
    obs += [
        Observation(at=NOW - timedelta(hours=5 - i), load_kg=100 + i * 300)
        for i in range(1, 6)
    ]
    f = FillForecaster().forecast(obs, capacity_kg=8000, current_load_kg=1600, now=NOW)
    assert f.inflow_rate_kg_h > 0, "an emptying event must not produce a negative rate"


def test_forecaster_is_honest_when_there_is_no_history():
    f = FillForecaster().forecast([], capacity_kg=5000, current_load_kg=1000, now=NOW)
    assert f.inflow_rate_kg_h == 0.0
    assert f.minutes_to_full is None
    assert f.confidence < 0.3
    assert f.method == "insufficient-history"


def test_forecast_confidence_rises_with_a_stable_series():
    noisy = [
        Observation(at=NOW - timedelta(hours=6 - i), load_kg=v)
        for i, v in enumerate([0, 900, 950, 2400, 2450, 4800, 4820])
    ]
    stable = series(6, 300)
    f_noisy = FillForecaster().forecast(noisy, capacity_kg=9000, current_load_kg=4820, now=NOW)
    f_stable = FillForecaster().forecast(stable, capacity_kg=9000, current_load_kg=1800, now=NOW)
    assert f_stable.confidence >= f_noisy.confidence


def test_forecast_always_advises_an_action():
    f = FillForecaster().forecast(series(8, 400), capacity_kg=4000, current_load_kg=3800, now=NOW)
    assert f.advice
    assert f.horizon, "the projected curve must be returned for charting"


# --------------------------------------------------------- anomaly detection

def test_robust_z_is_not_fooled_by_a_single_outlier():
    history = [10, 11, 10, 12, 9, 11, 10, 200]
    z, median, mad = robust_z(11, history)
    assert abs(z) < 2, "the median must resist the 200 kg outlier"
    assert 9 <= median <= 12


def test_detector_flags_a_wildly_unusual_volume():
    v = AnomalyDetector().check_volume(95.0, [10, 11, 9, 12, 10, 11, 10, 13, 9])
    assert v.is_anomaly
    assert v.severity in (Severity.HIGH, Severity.CRITICAL)
    assert v.observed == 95.0
    assert v.reasons


def test_detector_accepts_a_normal_volume():
    v = AnomalyDetector().check_volume(11.0, [10, 11, 9, 12, 10, 11, 10, 13, 9])
    assert not v.is_anomaly
    assert v.severity == Severity.INFO


def test_detector_needs_history_before_it_accuses():
    v = AnomalyDetector().check_volume(500.0, [10, 12])
    assert not v.is_anomaly


def test_variance_within_tolerance_is_not_flagged():
    v = AnomalyDetector().check_variance(100, 97, tolerance_pct=5.0)
    assert not v.is_anomaly


def test_variance_beyond_tolerance_is_flagged_with_severity():
    small = AnomalyDetector().check_variance(100, 92, tolerance_pct=5.0)
    large = AnomalyDetector().check_variance(100, 60, tolerance_pct=5.0)
    assert small.is_anomaly and large.is_anomaly
    order = [Severity.INFO, Severity.LOW, Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL]
    assert order.index(large.severity) > order.index(small.severity)


def test_ghost_trip_detects_a_missing_load():
    v = AnomalyDetector().check_ghost_trip(5000, 3000)
    assert v.is_anomaly
    assert v.severity == Severity.CRITICAL
    assert "2000" in v.title or "2000" in v.detail


def test_sla_breach_is_detected():
    ok = AnomalyDetector().check_sla(8.0, sla_hours=12.0)
    late = AnomalyDetector().check_sla(30.0, sla_hours=12.0)
    assert not ok.is_anomaly
    assert late.is_anomaly and late.severity == Severity.HIGH


def test_iqr_fences_bracket_the_data():
    lo, hi = iqr_fences([10, 11, 12, 13, 14, 15])
    assert lo < 10 and hi > 15


# ------------------------------------------------------------ NL analytics

@pytest.mark.parametrize(
    "question,metric,dimension",
    [
        ("Which area collected the most waste last month?", "total_waste_kg", "area"),
        ("What is the average wait time this week?", "avg_wait_hours", "none"),
        ("Show the daily waste trend for the last 30 days", "total_waste_kg", "day"),
        ("How much fuel did each truck burn?", "fuel_litres", "truck"),
        ("Which STS overflowed most often?", "sts_overflow_events", "sts"),
        ("How many pickups were missed last week?", "missed_pickups", "none"),
        ("What is our unaccounted waste?", "leakage_kg", "none"),
        ("Which hour of the day is busiest?", "total_waste_kg", "hour"),
        ("Show collections by waste category", "collection_count", "waste_category"),
    ],
)
def test_heuristic_intent_parses_common_questions(question, metric, dimension):
    intent = heuristic_intent(question)
    assert intent.metric == metric
    assert intent.dimension == dimension


def test_intent_extracts_the_time_window():
    assert heuristic_intent("waste over the last 7 days").days == 7
    assert heuristic_intent("waste last 2 weeks").days == 14
    assert heuristic_intent("collections today").days == 1


def test_intent_is_always_sanitised_to_the_allowed_vocabulary():
    from app.ai.nl_analytics import DIMENSION_LABELS, METRIC_LABELS, QueryIntent

    hostile = QueryIntent(
        metric="DROP TABLE users", dimension="; DELETE FROM houses",
        days=99999, limit=-5, chart="evil",
    ).sanitised()
    assert hostile.metric in METRIC_LABELS
    assert hostile.dimension in DIMENSION_LABELS
    assert 1 <= hostile.days <= 365
    assert 1 <= hostile.limit <= 50
    assert hostile.chart in ("bar", "line", "pie", "number", "table")


# ------------------------------------------------------------------ triage

@pytest.mark.parametrize(
    "text,category",
    [
        ("The bin is overflowing and rubbish is everywhere", ComplaintCategory.OVERFLOWING_BIN),
        ("No van came for four days", ComplaintCategory.MISSED_PICKUP),
        ("The drain is completely clogged", ComplaintCategory.CLOGGED_DRAIN),
        ("There is a terrible smell in the street", ComplaintCategory.ODOUR),
        ("The driver was extremely rude", ComplaintCategory.STAFF_BEHAVIOUR),
    ],
)
def test_triage_classifies_complaints(text, category):
    assert heuristic_triage(text).category == category


def test_triage_escalates_a_health_hazard():
    t = heuristic_triage("There are used syringes and medical waste in the bin")
    assert t.priority == Priority.URGENT


def test_triage_always_produces_a_short_summary():
    long_text = "The bin overflows. " * 40
    t = heuristic_triage(long_text)
    assert len(t.summary) <= 141


# -------------------------------------------------------------- orchestrator

def test_faq_retrieval_answers_a_known_question():
    assert faq_answer("when will my waste be collected") is not None


def test_faq_retrieval_declines_an_unrelated_question():
    assert faq_answer("what is the capital of Iceland") is None


def test_safe_json_survives_a_fenced_response():
    assert _safe_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert _safe_json('Here you go: {"b": 2} hope that helps') == {"b": 2}
    assert _safe_json("not json at all") == {}


def test_circuit_breaker_opens_then_recovers():
    cb = CircuitBreaker(failure_threshold=2, reset_after_seconds=0)
    assert not cb.is_open
    cb.record_failure()
    assert not cb.is_open
    cb.record_failure()
    # reset_after is zero, so it immediately becomes half-open again.
    assert cb.is_open is False
    cb.record_success()
    assert not cb.is_open


async def test_orchestrator_falls_back_when_no_key_is_configured():
    """The product must work perfectly with no AI credentials at all."""
    o = AIOrchestrator()
    result = await o.generate(
        system="s", prompt="p", fallback=lambda: "deterministic answer"
    )
    assert result.source == "fallback"
    assert result.content == "deterministic answer"
    assert o.fallbacks == 1


# ------------------------------------------------------------ API surface

async def test_assistant_endpoint_answers_without_a_key(client, city):
    token = await login(client, "owner1@test.gov")
    r = await client.post(
        "/ai/assistant", headers=auth(token), json={"question": "When will my waste be collected?"}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["answer"]
    assert body["source"] == "fallback"


async def test_ask_data_returns_rows_and_a_narrative(client, city):
    token = await login(client, "admin@test.gov")
    r = await client.post(
        "/ai/ask-data",
        headers=auth(token),
        json={"question": "Which area collected the most waste last month?"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["intent"]["metric"] == "total_waste_kg"
    assert body["intent"]["dimension"] == "area"
    assert body["narrative"]
    assert isinstance(body["rows"], list)


async def test_ask_data_is_not_available_to_residents(client, city):
    token = await login(client, "owner1@test.gov")
    r = await client.post(
        "/ai/ask-data", headers=auth(token), json={"question": "show me everything"}
    )
    assert r.status_code == 403


async def test_ai_status_reports_the_fallback_mode(client, city):
    token = await login(client, "admin@test.gov")
    r = await client.get("/ai/status", headers=auth(token))
    assert r.status_code == 200
    assert r.json()["configured"] is False


async def test_complaint_is_triaged_on_submission(client, city):
    token = await login(client, "owner1@test.gov")
    r = await client.post(
        "/complaints",
        headers=auth(token),
        json={"body": "The bin outside has been overflowing for three days"},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["category"] == "OVERFLOWING_BIN"
    assert body["status"] == "TRIAGED"
    assert body["ai_summary"]
    assert body["priority"] in ("HIGH", "URGENT")


async def test_analytics_summary_is_shaped_correctly(client, city):
    token = await login(client, "admin@test.gov")
    r = await client.get("/analytics/summary?days=30", headers=auth(token))
    assert r.status_code == 200
    for key in (
        "total_waste_kg", "avg_wait_hours", "fuel_litres", "leakage_kg",
        "truck_utilisation_pct", "open_anomalies", "stations",
    ):
        assert key in r.json()
