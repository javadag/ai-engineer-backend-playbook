from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Query, status
from sqlmodel import col, select

from app.api.deps import SessionDep
from app.models.appointment import (
    Appointment,
    AppointmentCreate,
    AppointmentRead,
    AppointmentStatus,
    AppointmentStatusUpdate,
    AppointmentUpdate,
)
from app.models.doctor import Doctor
from app.models.patient import Patient
from app.services.schedule_service import check_appointment_conflict
from app.workers.tasks import dispatch_booking_notifications

router = APIRouter(prefix="/appointments", tags=["Appointments"])


@router.post("/", response_model=AppointmentRead, status_code=status.HTTP_201_CREATED)
def create_appointment(appointment_in: AppointmentCreate, session: SessionDep):
    """
    Book a new appointment slot for a patient with a doctor.
    Performs validation ensuring doctor and patient exist, valid time range,
    and prevents double-booking through conflict detection.
    """
    if appointment_in.start_time >= appointment_in.end_time:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Appointment start_time must be strictly before end_time",
        )

    doctor = session.get(Doctor, appointment_in.doctor_id)
    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Doctor with ID {appointment_in.doctor_id} not found",
        )
    if not doctor.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Doctor {doctor.name} is currently inactive",
        )

    patient = session.get(Patient, appointment_in.patient_id)
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient with ID {appointment_in.patient_id} not found",
        )

    # Conflict check
    has_conflict = check_appointment_conflict(
        session=session,
        doctor_id=appointment_in.doctor_id,
        start_time=appointment_in.start_time,
        end_time=appointment_in.end_time,
    )
    if has_conflict:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Doctor {doctor.name} already has a booked appointment overlapping {appointment_in.start_time.isoformat()} to {appointment_in.end_time.isoformat()}",
        )

    appointment = Appointment.model_validate(appointment_in)
    session.add(appointment)
    session.commit()
    session.refresh(appointment)

    # Phase 4: offload confirmation email/SMS to the Celery worker
    dispatch_booking_notifications(appointment.id)  # type: ignore[arg-type]

    return appointment


@router.get("/", response_model=list[AppointmentRead])
def list_appointments(
    session: SessionDep,
    doctor_id: int | None = Query(default=None, description="Filter by doctor ID"),
    patient_id: int | None = Query(default=None, description="Filter by patient ID"),
    status_filter: AppointmentStatus | None = Query(default=None, alias="status", description="Filter by appointment status"),
    start_date: datetime | None = Query(default=None, description="Filter appointments starting on or after this timestamp"),
    end_date: datetime | None = Query(default=None, description="Filter appointments starting on or before this timestamp"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
):
    """List appointments with extensive filtering options."""
    statement = select(Appointment)
    
    if doctor_id is not None:
        statement = statement.where(Appointment.doctor_id == doctor_id)
    if patient_id is not None:
        statement = statement.where(Appointment.patient_id == patient_id)
    if status_filter is not None:
        statement = statement.where(Appointment.status == status_filter)
    if start_date is not None:
        statement = statement.where(Appointment.start_time >= start_date)
    if end_date is not None:
        statement = statement.where(Appointment.start_time <= end_date)
        
    statement = statement.order_by(col(Appointment.start_time).asc()).offset(offset).limit(limit)
    return session.exec(statement).all()


@router.get("/{appointment_id}", response_model=AppointmentRead)
def get_appointment(appointment_id: int, session: SessionDep):
    """Fetch details of an appointment by ID."""
    appointment = session.get(Appointment, appointment_id)
    if not appointment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Appointment with ID {appointment_id} not found",
        )
    return appointment


@router.patch("/{appointment_id}", response_model=AppointmentRead)
def update_appointment(
    appointment_id: int,
    appointment_update: AppointmentUpdate,
    session: SessionDep,
):
    """Update appointment details, including rescheduling with conflict verification."""
    appointment = session.get(Appointment, appointment_id)
    if not appointment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Appointment with ID {appointment_id} not found",
        )

    new_start = appointment_update.start_time or appointment.start_time
    new_end = appointment_update.end_time or appointment.end_time

    if new_start >= new_end:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Appointment start_time must be strictly before end_time",
        )

    # If time is changing or status is being reactivated, check for conflicts
    if appointment_update.start_time or appointment_update.end_time or (
        appointment_update.status in [AppointmentStatus.CONFIRMED, AppointmentStatus.PENDING]
        and appointment.status == AppointmentStatus.CANCELLED
    ):
        has_conflict = check_appointment_conflict(
            session=session,
            doctor_id=appointment.doctor_id,
            start_time=new_start,
            end_time=new_end,
            exclude_appointment_id=appointment.id,
        )
        if has_conflict:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Doctor already has a booked appointment overlapping {new_start.isoformat()} to {new_end.isoformat()}",
            )

    update_data = appointment_update.model_dump(exclude_unset=True)
    update_data["updated_at"] = datetime.now(timezone.utc)
    appointment.sqlmodel_update(update_data)
    
    session.add(appointment)
    session.commit()
    session.refresh(appointment)
    return appointment


@router.patch("/{appointment_id}/status", response_model=AppointmentRead)
def update_appointment_status(
    appointment_id: int,
    status_update: AppointmentStatusUpdate,
    session: SessionDep,
):
    """Quick update of appointment status (e.g. cancel, confirm, complete)."""
    appointment = session.get(Appointment, appointment_id)
    if not appointment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Appointment with ID {appointment_id} not found",
        )

    appointment.status = status_update.status
    if status_update.notes:
        appointment.notes = f"{appointment.notes or ''}\n[Status update to {status_update.status.value}]: {status_update.notes}".strip()
    appointment.updated_at = datetime.now(timezone.utc)


    session.add(appointment)
    session.commit()
    session.refresh(appointment)
    return appointment
