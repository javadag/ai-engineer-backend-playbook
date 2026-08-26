from datetime import date, datetime
from pydantic import BaseModel


class TimeSlot(BaseModel):
    start_time: datetime
    end_time: datetime
    is_available: bool


class DoctorAvailabilityResponse(BaseModel):
    doctor_id: int
    doctor_name: str
    specialization: str
    date: date
    is_working_day: bool
    slot_duration_minutes: int
    total_slots: int
    available_slots_count: int
    slots: list[TimeSlot]
