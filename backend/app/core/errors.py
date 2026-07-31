"""A typed error taxonomy so the frontend can react precisely."""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status


class AppError(HTTPException):
    code = "APP_ERROR"
    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(self, message: str, *, details: dict[str, Any] | None = None):
        super().__init__(
            status_code=self.status_code,
            detail={"code": self.code, "message": message, "details": details or {}},
        )


class NotFound(AppError):
    code = "NOT_FOUND"
    status_code = status.HTTP_404_NOT_FOUND


class Conflict(AppError):
    code = "CONFLICT"
    status_code = status.HTTP_409_CONFLICT


class Forbidden(AppError):
    code = "FORBIDDEN"
    status_code = status.HTTP_403_FORBIDDEN


class Unauthorized(AppError):
    code = "UNAUTHORIZED"
    status_code = status.HTTP_401_UNAUTHORIZED


class ValidationError(AppError):
    code = "VALIDATION_ERROR"
    status_code = 422


# --- Domain-specific errors, mirroring the problem statement's hard rules ---


class VanOverCapacity(Conflict):
    code = "VAN_OVER_CAPACITY"


class TruckOverCapacity(Conflict):
    code = "TRUCK_OVER_CAPACITY"


class STSOverCapacity(Conflict):
    code = "STS_OVER_CAPACITY"


class TripLimitReached(Conflict):
    code = "TRIP_LIMIT_REACHED"


class DrivingHoursExceeded(Conflict):
    code = "DRIVING_HOURS_EXCEEDED"


class InvalidStateTransition(Conflict):
    code = "INVALID_STATE_TRANSITION"


class DuplicateRequest(Conflict):
    code = "DUPLICATE_REQUEST"


class OutOfScope(Forbidden):
    code = "OUT_OF_SCOPE"
