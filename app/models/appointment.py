from datetime import datetime, timezone
from enum import Enum
from typing import TYPE_CHECKING
from sqlmodel import Field, Relationship, SQLModel

if TYPE_CHECKING:
    from .doctor import Doctor
    from .patient import Patient


class AppointmentStatus(str, Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    COMPLETED = "completed"


class AppointmentBase(SQLModel):
    doctor_id: int = Field(foreign_key="doctor.id", index=True, description="ID of the assigned doctor")
    patient_id: int = Field(foreign_key="patient.id", index=True, description="ID of the patient")
    start_time: datetime = Field(index=True, description="Start timestamp of the appointment")
    end_time: datetime = Field(index=True, description="End timestamp of the appointment")
    status: AppointmentStatus = Field(default=AppointmentStatus.CONFIRMED, index=True)
    reason: str | None = Field(default=None, description="Chief complaint or reason for visit")
    notes: str | None = Field(default=None, description="Doctor or receptionist notes")


class Appointment(AppointmentBase, table=True):
    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    doctor: "Doctor" = Relationship(back_populates="appointments")
    patient: "Patient" = Relationship(back_populates="appointments")


class AppointmentCreate(AppointmentBase):
    pass


class AppointmentRead(AppointmentBase):
    id: int
    created_at: datetime
    updated_at: datetime


class AppointmentUpdate(SQLModel):
    start_time: datetime | None = None
    end_time: datetime | None = None
    status: AppointmentStatus | None = None
    reason: str | None = None
    notes: str | None = None


class AppointmentStatusUpdate(SQLModel):
    status: AppointmentStatus
    notes: str | None = None
