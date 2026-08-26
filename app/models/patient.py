from datetime import date, datetime, timezone
from typing import TYPE_CHECKING
from sqlmodel import Field, Relationship, SQLModel

if TYPE_CHECKING:
    from .appointment import Appointment


class PatientBase(SQLModel):
    full_name: str = Field(index=True, description="Full name of the patient")
    phone_number: str = Field(index=True, unique=True, description="Primary contact phone number (e.g. +1234567890)")
    email: str | None = Field(default=None, index=True)
    date_of_birth: date | None = Field(default=None, description="Patient's date of birth (YYYY-MM-DD)")
    notes: str | None = Field(default=None, description="General medical or administrative notes")


class Patient(PatientBase, table=True):
    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


    # Relationships
    appointments: list["Appointment"] = Relationship(back_populates="patient")


class PatientCreate(PatientBase):
    pass


class PatientRead(PatientBase):
    id: int
    created_at: datetime


class PatientUpdate(SQLModel):
    full_name: str | None = None
    phone_number: str | None = None
    email: str | None = None
    date_of_birth: date | None = None
    notes: str | None = None
