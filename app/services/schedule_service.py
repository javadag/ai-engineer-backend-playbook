from datetime import date, datetime, time, timedelta
from sqlmodel import Session, col, select

from app.models.appointment import Appointment, AppointmentStatus
from app.models.doctor import Doctor
from app.schemas.availability import DoctorAvailabilityResponse, TimeSlot


def parse_time_str(time_str: str) -> time:
    """Parse 'HH:MM' string into datetime.time."""
    parts = [int(p) for p in time_str.strip().split(":")]
    return time(hour=parts[0], minute=parts[1])


def get_doctor_working_days(doctor: Doctor) -> set[int]:
    """Return set of ISO weekday integers (1=Mon, 7=Sun) for the doctor."""
    if not doctor.working_days:
        return {1, 2, 3, 4, 5}
    return {int(d.strip()) for d in doctor.working_days.split(",") if d.strip().isdigit()}


def check_appointment_conflict(
    session: Session,
    doctor_id: int,
    start_time: datetime,
    end_time: datetime,
    exclude_appointment_id: int | None = None,
) -> bool:
    """
    Check if a doctor already has an overlapping active (confirmed or pending) appointment.
    Two intervals [A_start, A_end] and [B_start, B_end] overlap if A_start < B_end and A_end > B_start.
    """
    statement = (select(Appointment).where(
        Appointment.doctor_id == doctor_id,
        col(Appointment.status).in_([AppointmentStatus.CONFIRMED, AppointmentStatus.PENDING]),
        Appointment.start_time < end_time,
        Appointment.end_time > start_time,
    ))
    if exclude_appointment_id is not None:
        statement = statement.where(Appointment.id != exclude_appointment_id)

    overlapping = session.exec(statement).first()
    return overlapping is not None


def get_doctor_availability_for_date(
    session: Session,
    doctor: Doctor,
    target_date: date,
) -> DoctorAvailabilityResponse:
    """
    Generate all time slots for a doctor on target_date and mark availability based on active appointments.
    """
    weekday = target_date.isoweekday()  # 1=Mon, 7=Sun
    working_days = get_doctor_working_days(doctor)
    is_working_day = weekday in working_days and doctor.is_active

    if not is_working_day:
        return DoctorAvailabilityResponse(
            doctor_id=doctor.id,  # type: ignore
            doctor_name=doctor.name,
            specialization=doctor.specialization,
            date=target_date,
            is_working_day=False,
            slot_duration_minutes=doctor.slot_duration_minutes,
            total_slots=0,
            available_slots_count=0,
            slots=[],
        )

    # Fetch all active appointments for this doctor on target_date
    day_start = datetime.combine(target_date, time.min)
    day_end = datetime.combine(target_date, time.max)

    statement = (select(Appointment).where(
        Appointment.doctor_id == doctor.id,
        col(Appointment.status).in_([AppointmentStatus.CONFIRMED, AppointmentStatus.PENDING]),
        Appointment.start_time >= day_start,
        Appointment.start_time <= day_end,
    ))
    existing_appointments = session.exec(statement).all()

    # Generate slots from work_start_time to work_end_time
    start_t = parse_time_str(doctor.work_start_time)
    end_t = parse_time_str(doctor.work_end_time)

    current_slot_start = datetime.combine(target_date, start_t)
    work_finish_dt = datetime.combine(target_date, end_t)
    duration = timedelta(minutes=doctor.slot_duration_minutes)

    slots: list[TimeSlot] = []

    while current_slot_start + duration <= work_finish_dt:
        slot_end = current_slot_start + duration

        # Check if slot overlaps with any active appointment
        is_booked = any(appt.start_time < slot_end and appt.end_time > current_slot_start for appt in existing_appointments)

        slots.append(TimeSlot(
            start_time=current_slot_start,
            end_time=slot_end,
            is_available=not is_booked,
        ))
        current_slot_start = slot_end

    available_count = sum(1 for s in slots if s.is_available)

    return DoctorAvailabilityResponse(
        doctor_id=doctor.id,  # type: ignore[arg-type]  # persisted doctor always has an id
        doctor_name=doctor.name,
        specialization=doctor.specialization,
        date=target_date,
        is_working_day=True,
        slot_duration_minutes=doctor.slot_duration_minutes,
        total_slots=len(slots),
        available_slots_count=available_count,
        slots=slots,
    )
