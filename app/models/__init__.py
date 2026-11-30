from app.models.assignment import Assignment
from app.models.gps import GPSHistory, VehicleLatestLocation
from app.models.route import Route
from app.models.route_point import RoutePoint
from app.models.user import User
from app.models.vehicle import Vehicle

__all__ = [
    "Assignment",
    "GPSHistory",
    "Route",
    "RoutePoint",
    "User",
    "Vehicle",
    "VehicleLatestLocation",
]