from datetime import date
from fastapi import APIRouter, HTTPException, Query, status
from sqlmodel import col, select

from app.api.deps import SessionDep
from app.models.doctor import (
    Doctor,
    DoctorCreate,
    DoctorRead,
    DoctorUpdate,
)
from app.schemas.availability import DoctorAvailabilityResponse
from app.services.schedule_service import get_doctor_availability_for_date

router = APIRouter(prefix="/doctors", tags=["Doctors"])


@router.post("/", response_model=DoctorRead, status_code=status.HTTP_201_CREATED)
def create_doctor(doctor_in: DoctorCreate, session: SessionDep):
    """Register a new doctor with their working hours and schedule rules."""
    doctor = Doctor.model_validate(doctor_in)
    session.add(doctor)
    session.commit()
    session.refresh(doctor)
    return doctor


@router.get("/", response_model=list[DoctorRead])
def list_doctors(
        session: SessionDep,
        specialization: str | None = Query(default=None, description="Filter by doctor specialization"),
        is_active: bool | None = Query(default=True, description="Filter by active status"),
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=100, ge=1, le=100),
):
    """List all clinic doctors with optional specialization filtering."""
    statement = select(Doctor)
    if specialization:
        statement = statement.where(col(Doctor.specialization).ilike(f"%{specialization}%"))
    if is_active is not None:
        statement = statement.where(Doctor.is_active == is_active)

    statement = statement.offset(offset).limit(limit)
    return session.exec(statement).all()


@router.get("/{doctor_id}", response_model=DoctorRead)
def get_doctor(doctor_id: int, session: SessionDep):
    """Fetch details of a specific doctor by ID."""
    doctor = session.get(Doctor, doctor_id)
    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Doctor with ID {doctor_id} not found",
        )
    return doctor


@router.patch("/{doctor_id}", response_model=DoctorRead)
def update_doctor(doctor_id: int, doctor_update: DoctorUpdate, session: SessionDep):
    """Update doctor profile or schedule configuration."""
    doctor = session.get(Doctor, doctor_id)
    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Doctor with ID {doctor_id} not found",
        )

    update_data = doctor_update.model_dump(exclude_unset=True)
    doctor.sqlmodel_update(update_data)
    session.add(doctor)
    session.commit()
    session.refresh(doctor)
    return doctor


@router.get("/{doctor_id}/availability", response_model=DoctorAvailabilityResponse)
def get_doctor_availability(
        doctor_id: int,
        session: SessionDep,
        target_date: date = Query(
            default_factory=date.today,
            alias="date",
            description="Date to check availability for (YYYY-MM-DD)",
        ),
):
    """
    Get all appointment time slots for a doctor on a specific date,
    indicating whether each slot is currently available or already booked.
    """
    doctor = session.get(Doctor, doctor_id)
    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Doctor with ID {doctor_id} not found",
        )

    return get_doctor_availability_for_date(
        session=session,
        doctor=doctor,
        target_date=target_date,
    )
