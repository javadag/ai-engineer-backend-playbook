import logging
from datetime import datetime

from app.core.config import settings

logger = logging.getLogger(__name__)


class NotificationDeliveryError(Exception):
    """Raised when an email/SMS provider fails to deliver a message."""


def send_email(to_address: str, subject: str, body: str) -> bool:
    """
    Deliver a transactional email.

    Console backend for development: logs the message instead of calling a
    real provider (SendGrid/SES/SMTP). Swap this implementation out in
    production without changing any callers.
    """
    logger.info(
        "[EMAIL] to=%s subject=%r\n%s",
        to_address,
        subject,
        body,
    )
    return True


def send_sms(to_number: str, body: str) -> bool:
    """
    Deliver an SMS message.

    Console backend for development: logs the message instead of calling a
    real provider (Twilio/Vonage).
    """
    logger.info("[SMS] to=%s\n%s", to_number, body)
    return True


def build_booking_confirmation_email(
    patient_name: str,
    doctor_name: str,
    start_time: datetime,
    end_time: datetime,
    reason: str,
    appointment_id: int | None = None,
) -> tuple[str, str]:
    """Return (subject, body) for a booking confirmation email."""
    formatted = start_time.strftime("%A, %B %d, %Y at %I:%M %p")
    duration_minutes = int((end_time - start_time).total_seconds() // 60)
    ref = f" (Appointment #{appointment_id})" if appointment_id else ""
    subject = f"Appointment Confirmed{ref} - {settings.PROJECT_NAME}"
    body = (
        f"Hi {patient_name},\n\n"
        f"Your appointment has been confirmed.\n\n"
        f"  Doctor: {doctor_name}\n"
        f"  When:   {formatted} ({duration_minutes} min)\n"
        f"  Reason: {reason}\n"
        + (f"  Ref:    #{appointment_id}\n" if appointment_id else "")
        + "\nIf you need to reschedule or cancel, please contact us at least 24 hours in advance.\n\n"
        f"— {settings.PROJECT_NAME}"
    )
    return subject, body


def build_booking_confirmation_sms(
    patient_name: str,
    doctor_name: str,
    start_time: datetime,
) -> str:
    """Return the text for a booking confirmation SMS."""
    formatted = start_time.strftime("%b %d at %I:%M %p")
    return (
        f"Hi {patient_name}, your appointment with {doctor_name} "
        f"is confirmed for {formatted}. Reply or call us to reschedule."
    )
