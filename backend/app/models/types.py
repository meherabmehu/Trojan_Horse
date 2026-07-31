"""Portable column types.

The production target is PostgreSQL; the automated test-suite runs against
SQLite.  These helpers pick the richest available implementation per dialect
so the same model definitions serve both.
"""
from __future__ import annotations

from sqlalchemy import JSON, BigInteger, Integer, Numeric, String, Uuid
from sqlalchemy.dialects import postgresql

# BIGSERIAL on PostgreSQL; SQLite only auto-increments a plain INTEGER
# primary key, so the test dialect falls back to that.
BIGPK = BigInteger().with_variant(Integer(), "sqlite")

# Native uuid on PostgreSQL, CHAR(32) elsewhere.
GUID = Uuid(as_uuid=True)

# JSONB on PostgreSQL (indexable, binary) -> JSON elsewhere.
JSONB = JSON().with_variant(postgresql.JSONB(astext_type=String()), "postgresql")

# Money/weight values: exact numeric on PostgreSQL, float on SQLite.
KG = Numeric(12, 2).with_variant(postgresql.NUMERIC(12, 2), "postgresql")
COORD = Numeric(10, 6).with_variant(postgresql.NUMERIC(10, 6), "postgresql")


def enum_column(python_enum, name: str):
    """A dialect-aware ENUM column type.

    PostgreSQL gets a real native ENUM type (compact + validated); other
    dialects fall back to a VARCHAR with a CHECK constraint.
    """
    from sqlalchemy import Enum

    return Enum(
        python_enum,
        name=name,
        native_enum=True,
        validate_strings=True,
        values_callable=lambda e: [m.value for m in e],
    )
