"""Pydantic and SQLModel response/request schemas."""
from app.schemas.availability import DoctorAvailabilityResponse, TimeSlot

__all__ = ["DoctorAvailabilityResponse", "TimeSlot"]
