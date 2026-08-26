from datetime import datetime, timezone
from typing import TYPE_CHECKING
from sqlmodel import Field, Relationship, SQLModel

if TYPE_CHECKING:
    from .appointment import Appointment


class DoctorBase(SQLModel):
    name: str = Field(index=True, description="Full name of the doctor with title (e.g., Dr. Jane Smith)")
    specialization: str = Field(index=True, description="Medical specialization (e.g., General Medicine, Cardiology, Dermatology)")
    email: str | None = Field(default=None, index=True)
    phone: str | None = Field(default=None)
    bio: str | None = Field(default=None)
    work_start_time: str = Field(default="09:00", description="Daily start time in HH:MM format (24-hour)")
    work_end_time: str = Field(default="17:00", description="Daily end time in HH:MM format (24-hour)")
    working_days: str = Field(default="1,2,3,4,5",
                              description="Comma-separated ISO weekday numbers: 1=Mon, 2=Tue, 3=Wed, 4=Thu, 5=Fri, 6=Sat, 7=Sun")
    slot_duration_minutes: int = Field(default=30, description="Duration of each appointment slot in minutes")
    is_active: bool = Field(default=True, index=True)


class Doctor(DoctorBase, table=True):
    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    appointments: list["Appointment"] = Relationship(back_populates="doctor")


class DoctorCreate(DoctorBase):
    pass


class DoctorRead(DoctorBase):
    id: int
    created_at: datetime


class DoctorUpdate(SQLModel):
    name: str | None = None
    specialization: str | None = None
    email: str | None = None
    phone: str | None = None
    bio: str | None = None
    work_start_time: str | None = None
    work_end_time: str | None = None
    working_days: str | None = None
    slot_duration_minutes: int | None = None
    is_active: bool | None = None
