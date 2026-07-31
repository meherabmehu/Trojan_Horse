"""Domain enumerations shared by models, schemas and services."""
from __future__ import annotations

import enum


class StrEnum(str, enum.Enum):
    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


class UserRole(StrEnum):
    ADMIN = "ADMIN"
    AREA_HEAD = "AREA_HEAD"
    STS_MANAGER = "STS_MANAGER"
    LANDFILL_MANAGER = "LANDFILL_MANAGER"
    VAN_DRIVER = "VAN_DRIVER"
    HOUSE_OWNER = "HOUSE_OWNER"


class VanStatus(StrEnum):
    IDLE = "IDLE"
    COLLECTING = "COLLECTING"
    RETURNING = "RETURNING"
    UNLOADING = "UNLOADING"
    MAINTENANCE = "MAINTENANCE"


class TruckStatus(StrEnum):
    IDLE = "IDLE"
    DISPATCHED = "DISPATCHED"
    AT_STS = "AT_STS"
    LOADING = "LOADING"
    MOVING = "MOVING"
    AT_LANDFILL = "AT_LANDFILL"
    MAINTENANCE = "MAINTENANCE"


class RequestStatus(StrEnum):
    PENDING = "PENDING"
    CLAIMED = "CLAIMED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


class Priority(StrEnum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    URGENT = "URGENT"


PRIORITY_WEIGHT: dict[str, float] = {
    Priority.LOW: 0.5,
    Priority.NORMAL: 1.0,
    Priority.HIGH: 2.0,
    Priority.URGENT: 3.5,
}


class TripStatus(StrEnum):
    ACTIVE = "ACTIVE"
    RETURNING = "RETURNING"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    CONFIRMED = "CONFIRMED"
    FLAGGED = "FLAGGED"
    CLOSED = "CLOSED"


OPEN_TRIP_STATUSES = (
    TripStatus.ACTIVE,
    TripStatus.RETURNING,
    TripStatus.AWAITING_CONFIRMATION,
)


class TruckTripStatus(StrEnum):
    DISPATCHED = "DISPATCHED"
    AT_STS = "AT_STS"
    LOADED = "LOADED"
    DEPARTED_STS = "DEPARTED_STS"
    AT_LANDFILL = "AT_LANDFILL"
    RECEIVED = "RECEIVED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class CustodyStage(StrEnum):
    HOUSE_REQUEST = "HOUSE_REQUEST"
    VAN_COLLECT = "VAN_COLLECT"
    VAN_ARRIVE_STS = "VAN_ARRIVE_STS"
    STS_CONFIRM = "STS_CONFIRM"
    STS_REQUEST_TRUCK = "STS_REQUEST_TRUCK"
    TRUCK_DISPATCH = "TRUCK_DISPATCH"
    TRUCK_ARRIVE_STS = "TRUCK_ARRIVE_STS"
    TRUCK_LOAD = "TRUCK_LOAD"
    TRUCK_DEPART_STS = "TRUCK_DEPART_STS"
    LANDFILL_ENTRY = "LANDFILL_ENTRY"
    LANDFILL_RECEIVE = "LANDFILL_RECEIVE"
    LANDFILL_EXIT = "LANDFILL_EXIT"


class WasteCategory(StrEnum):
    ORGANIC = "ORGANIC"
    RECYCLABLE = "RECYCLABLE"
    HAZARDOUS = "HAZARDOUS"
    E_WASTE = "E_WASTE"
    MIXED = "MIXED"


class AnomalyType(StrEnum):
    WEIGHT_VARIANCE = "WEIGHT_VARIANCE"
    OVERCAPACITY = "OVERCAPACITY"
    TRIP_LIMIT = "TRIP_LIMIT"
    HOURS_LIMIT = "HOURS_LIMIT"
    MISSED_SLA = "MISSED_SLA"
    UNUSUAL_VOLUME = "UNUSUAL_VOLUME"
    ROUTE_DEVIATION = "ROUTE_DEVIATION"
    GHOST_TRIP = "GHOST_TRIP"


class Severity(StrEnum):
    INFO = "INFO"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class ComplaintCategory(StrEnum):
    MISSED_PICKUP = "MISSED_PICKUP"
    OVERFLOWING_BIN = "OVERFLOWING_BIN"
    CLOGGED_DRAIN = "CLOGGED_DRAIN"
    ODOUR = "ODOUR"
    STAFF_BEHAVIOUR = "STAFF_BEHAVIOUR"
    OTHER = "OTHER"


class ComplaintStatus(StrEnum):
    OPEN = "OPEN"
    TRIAGED = "TRIAGED"
    IN_PROGRESS = "IN_PROGRESS"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"
