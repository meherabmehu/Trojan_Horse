"""SQLAlchemy models — import order matters for relationship resolution."""
from app.models.area import Area
from app.models.house import House
from app.models.intelligence import (
    AIInsight,
    Anomaly,
    AuditLog,
    Complaint,
    Notification,
)
from app.models.landfill import Landfill, Truck
from app.models.operations import (
    Collection,
    CustodyEvent,
    PickupRequest,
    TruckRequest,
    TruckTrip,
    VanTrip,
)
from app.models.sts import STS, STSFillSnapshot
from app.models.user import RefreshToken, User
from app.models.van import Van

__all__ = [
    "Area",
    "House",
    "User",
    "RefreshToken",
    "STS",
    "STSFillSnapshot",
    "Van",
    "Landfill",
    "Truck",
    "PickupRequest",
    "VanTrip",
    "Collection",
    "TruckRequest",
    "TruckTrip",
    "CustodyEvent",
    "Anomaly",
    "Complaint",
    "Notification",
    "AuditLog",
    "AIInsight",
]
