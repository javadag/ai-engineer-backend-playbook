import logging

from celery import Task
from sqlmodel import Session

from app.core.database import engine
from app.models.appointment import Appointment, AppointmentStatus
from app.models.doctor import Doctor
from app.models.patient import Patient
from app.services.notifications import (
    build_booking_confirmation_email,
    build_booking_confirmation_sms,
    send_email,
    send_sms,
)
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


class DatabaseTask(Task):
    """Base task providing a fresh DB session per task execution.

    Workers are separate processes from the API, so every task must open its
    own session (never reuse a request-scoped one).
    """

    autoretry_for = (Exception,)
    retry_kwargs = {"max_retries": 3}
    retry_backoff = True
    retry_backoff_max = 60
    retry_jitter = True


def _load_booking(session: Session, appointment_id: int) -> tuple[Appointment, Doctor, Patient] | None:
    """Load the appointment plus related doctor/patient, skipping stale rows."""
    appointment = session.get(Appointment, appointment_id)
    if not appointment:
        logger.warning("Appointment %s no longer exists; skipping notification.", appointment_id)
        return None
    if appointment.status == AppointmentStatus.CANCELLED:
        logger.info("Appointment %s was cancelled; skipping notification.", appointment_id)
        return None
    doctor = session.get(Doctor, appointment.doctor_id)
    patient = session.get(Patient, appointment.patient_id)
    if not doctor or not patient:
        logger.warning(
            "Appointment %s missing doctor/patient (doctor=%s patient=%s); skipping.",
            appointment_id,
            appointment.doctor_id,
            appointment.patient_id,
        )
        return None
    return appointment, doctor, patient


@celery_app.task(base=DatabaseTask, bind=True, name="notifications.booking_confirmation_email")
def send_booking_confirmation_email(self, appointment_id: int) -> str:
    with Session(engine) as session:
        loaded = _load_booking(session, appointment_id)
        if loaded is None:
            return "skipped"
        appointment, doctor, patient = loaded

        subject, body = build_booking_confirmation_email(
            patient_name=patient.full_name,
            doctor_name=doctor.name,
            start_time=appointment.start_time,
            end_time=appointment.end_time,
            reason=appointment.reason or "General Consultation",
            appointment_id=appointment.id,
        )
        recipient = patient.email or f"{patient.phone_number}@sms.local"
        send_email(to_address=recipient, subject=subject, body=body)
        return f"email queued to {recipient}"


@celery_app.task(base=DatabaseTask, bind=True, name="notifications.booking_confirmation_sms")
def send_booking_confirmation_sms(self, appointment_id: int) -> str:
    with Session(engine) as session:
        loaded = _load_booking(session, appointment_id)
        if loaded is None:
            return "skipped"
        appointment, doctor, patient = loaded

        body = build_booking_confirmation_sms(
            patient_name=patient.full_name,
            doctor_name=doctor.name,
            start_time=appointment.start_time,
        )
        send_sms(to_number=patient.phone_number, body=body)
        return f"sms queued to {patient.phone_number}"


def dispatch_booking_notifications(appointment_id: int) -> None:
    """
    Fan out confirmation tasks for a freshly booked appointment.

    Never raises: a broker outage must not fail an otherwise successful
    booking. In eager mode (dev/tests) tasks run inline; in production they
    are pushed to Redis and picked up by workers.
    """
    try:
        send_booking_confirmation_email.delay(appointment_id)  # type: ignore[attr-defined]
        send_booking_confirmation_sms.delay(appointment_id)  # type: ignore[attr-defined]
    except Exception:
        logger.exception(
            "Failed to enqueue confirmation notifications for appointment %s. "
            "Booking is still valid; notifications can be replayed manually.",
            appointment_id,
        )
