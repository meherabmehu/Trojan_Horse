"""Dialect-portable SQL fragments.

PostgreSQL is the production target, but the automated test-suite and the
zero-setup developer experience run on SQLite. These helpers emit the right
expression for whichever dialect is bound, so one query definition serves both.
"""
from __future__ import annotations

from datetime import UTC

from sqlalchemy import Date, Float, cast, func
from sqlalchemy.ext.asyncio import AsyncSession


def dialect_of(db: AsyncSession) -> str:
    bind = db.bind
    return bind.dialect.name if bind is not None else "postgresql"


def hours_between(db: AsyncSession, later, earlier):
    """Difference between two timestamp columns, expressed in hours."""
    if dialect_of(db) == "postgresql":
        return func.extract("epoch", later - earlier) / 3600.0
    # SQLite stores timestamps as text; julianday() yields fractional days.
    return (func.julianday(later) - func.julianday(earlier)) * 24.0


def day_of(db: AsyncSession, column):
    """Truncate a timestamp to a calendar day.

    `func.date_trunc` returns a timestamp, so it is cast to DATE explicitly.
    The type must be a real SQLAlchemy type -- deriving it from the column
    yields NullType and breaks DDL generation.
    """
    if dialect_of(db) == "postgresql":
        return cast(func.date_trunc("day", column), Date)
    return func.date(column)


def hour_of(db: AsyncSession, column):
    """Extract the hour-of-day as an integer."""
    if dialect_of(db) == "postgresql":
        return func.extract("hour", column)
    return func.cast(func.strftime("%H", column), Float)


def as_utc(value):
    """Normalise a datetime read from the database to timezone-aware UTC.

    PostgreSQL's TIMESTAMPTZ returns aware datetimes; SQLite (used by the
    test-suite) returns naive ones. Comparing the two raises, so every
    timestamp that meets `datetime.now(timezone.utc)` passes through here.
    """
    from datetime import datetime

    if value is None:
        return None
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value
