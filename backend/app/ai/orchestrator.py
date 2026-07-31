"""LLM gateway with provider abstraction, circuit breaker and a guaranteed
deterministic fallback.

Design rule for this project: **no AI feature may ever break the product.**
Every call routes through `generate()`, which returns a structured result
tagged with its `source`. If no API key is configured, the provider errors,
times out, rate-limits, or the breaker is open, the caller's `fallback`
callable produces a deterministic answer instead.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger("nirmol.ai")


@dataclass(slots=True)
class AIResult:
    content: str
    data: dict[str, Any] = field(default_factory=dict)
    source: str = "fallback"
    model: str | None = None
    latency_ms: int = 0
    cached: bool = False


class CircuitBreaker:
    """Stops hammering a provider that is clearly unhealthy."""

    def __init__(self, failure_threshold: int = 3, reset_after_seconds: int = 60) -> None:
        self.failure_threshold = failure_threshold
        self.reset_after = timedelta(seconds=reset_after_seconds)
        self._failures = 0
        self._opened_at: datetime | None = None

    @property
    def is_open(self) -> bool:
        if self._opened_at is None:
            return False
        if datetime.now(timezone.utc) - self._opened_at > self.reset_after:
            self._failures = 0
            self._opened_at = None
            logger.info("ai circuit breaker half-open, retrying provider")
            return False
        return True

    def record_success(self) -> None:
        self._failures = 0
        self._opened_at = None

    def record_failure(self) -> None:
        self._failures += 1
        if self._failures >= self.failure_threshold:
            self._opened_at = datetime.now(timezone.utc)
            logger.warning("ai circuit breaker OPEN after %s failures", self._failures)


class _TTLCache:
    def __init__(self, ttl_seconds: int, max_items: int = 512) -> None:
        self.ttl = ttl_seconds
        self.max_items = max_items
        self._store: dict[str, tuple[float, AIResult]] = {}

    def get(self, key: str) -> AIResult | None:
        hit = self._store.get(key)
        if not hit:
            return None
        ts, value = hit
        if time.time() - ts > self.ttl:
            self._store.pop(key, None)
            return None
        return value

    def set(self, key: str, value: AIResult) -> None:
        if len(self._store) >= self.max_items:
            oldest = min(self._store.items(), key=lambda kv: kv[1][0])[0]
            self._store.pop(oldest, None)
        self._store[key] = (time.time(), value)


def cache_key(*parts: Any) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:32]


class AIOrchestrator:
    def __init__(self) -> None:
        self.breaker = CircuitBreaker()
        self.cache = _TTLCache(settings.AI_CACHE_TTL_SECONDS)
        self._client: httpx.AsyncClient | None = None
        self.calls = 0
        self.fallbacks = 0

    async def client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=settings.AI_TIMEOUT_SECONDS)
        return self._client

    async def aclose(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    @property
    def available(self) -> bool:
        return settings.AI_ENABLED and settings.ai_configured and not self.breaker.is_open

    # ------------------------------------------------------------------
    async def _call_groq(self, messages: list[dict], *, json_mode: bool, temperature: float) -> str:
        client = await self.client()
        body: dict[str, Any] = {
            "model": settings.GROQ_MODEL,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": 1024,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        resp = await client.post(
            f"{settings.GROQ_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"},
            json=body,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]

    async def _call_gemini(self, messages: list[dict], *, json_mode: bool, temperature: float) -> str:
        client = await self.client()
        system = "\n".join(m["content"] for m in messages if m["role"] == "system")
        user = "\n".join(m["content"] for m in messages if m["role"] == "user")
        gen: dict[str, Any] = {"temperature": temperature, "maxOutputTokens": 1024}
        if json_mode:
            gen["responseMimeType"] = "application/json"
        resp = await client.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{settings.GEMINI_MODEL}:generateContent",
            params={"key": settings.GEMINI_API_KEY},
            json={
                "system_instruction": {"parts": [{"text": system}]} if system else None,
                "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": gen,
            },
        )
        resp.raise_for_status()
        return resp.json()["candidates"][0]["content"]["parts"][0]["text"]

    # ------------------------------------------------------------------
    async def generate(
        self,
        *,
        system: str,
        prompt: str,
        fallback: Callable[[], str] | str,
        json_mode: bool = False,
        temperature: float = 0.3,
        cache: str | None = None,
    ) -> AIResult:
        """Single entry point for every LLM interaction in the system."""

        def _fallback_result(reason: str) -> AIResult:
            self.fallbacks += 1
            text = fallback() if callable(fallback) else fallback
            logger.debug("ai fallback used (%s)", reason)
            return AIResult(content=text, source="fallback")

        if cache:
            hit = self.cache.get(cache)
            if hit:
                return AIResult(
                    content=hit.content,
                    data=hit.data,
                    source=hit.source,
                    model=hit.model,
                    latency_ms=hit.latency_ms,
                    cached=True,
                )

        if not settings.AI_ENABLED:
            return _fallback_result("ai disabled")
        if not settings.ai_configured:
            return _fallback_result("no api key configured")
        if self.breaker.is_open:
            return _fallback_result("circuit breaker open")

        messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
        started = time.perf_counter()

        for attempt in range(settings.AI_MAX_RETRIES + 1):
            try:
                self.calls += 1
                if settings.GROQ_API_KEY:
                    text = await self._call_groq(
                        messages, json_mode=json_mode, temperature=temperature
                    )
                    provider, model = "groq", settings.GROQ_MODEL
                else:
                    text = await self._call_gemini(
                        messages, json_mode=json_mode, temperature=temperature
                    )
                    provider, model = "gemini", settings.GEMINI_MODEL

                self.breaker.record_success()
                latency = int((time.perf_counter() - started) * 1000)
                data: dict[str, Any] = {}
                if json_mode:
                    data = _safe_json(text)
                    if not data:
                        return _fallback_result("provider returned unparsable json")
                result = AIResult(
                    content=text.strip(), data=data, source=provider, model=model, latency_ms=latency
                )
                if cache:
                    self.cache.set(cache, result)
                return result

            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                if status == 429 and attempt < settings.AI_MAX_RETRIES:
                    await asyncio.sleep(0.6 * (attempt + 1))
                    continue
                if 500 <= status < 600 and attempt < settings.AI_MAX_RETRIES:
                    await asyncio.sleep(0.4 * (attempt + 1))
                    continue
                self.breaker.record_failure()
                return _fallback_result(f"http {status}")
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                if attempt < settings.AI_MAX_RETRIES:
                    continue
                self.breaker.record_failure()
                return _fallback_result(f"transport: {type(exc).__name__}")
            except Exception as exc:  # pragma: no cover - defensive
                self.breaker.record_failure()
                logger.exception("unexpected ai error")
                return _fallback_result(f"unexpected: {type(exc).__name__}")

        return _fallback_result("retries exhausted")

    @property
    def stats(self) -> dict[str, Any]:
        return {
            "enabled": settings.AI_ENABLED,
            "configured": settings.ai_configured,
            "provider": "groq" if settings.GROQ_API_KEY else ("gemini" if settings.GEMINI_API_KEY else None),
            "model": settings.GROQ_MODEL if settings.GROQ_API_KEY else settings.GEMINI_MODEL,
            "breaker_open": self.breaker.is_open,
            "calls": self.calls,
            "fallbacks": self.fallbacks,
        }


def _safe_json(text: str) -> dict[str, Any]:
    """Parse JSON even when the model wraps it in prose or a code fence."""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else {"value": parsed}
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(text[start : end + 1])
                return parsed if isinstance(parsed, dict) else {}
            except json.JSONDecodeError:
                return {}
    return {}


orchestrator = AIOrchestrator()
