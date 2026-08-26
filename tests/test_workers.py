"""Phase 4 tests: Celery workers, notification pipeline, and booking guardrails.

These tests are fully deterministic - no LLM, no Redis:
- Celery runs in eager mode (tasks execute inline via conftest env var)
- Notifications use the console backend (asserted through log capture)
- The autouse `stub_notification_dispatch` fixture records dispatch wiring
"""

import logging
from datetime import datetime

from fastapi.testclient import TestClient
from sqlmodel import Session, col, select

from app.models.appointment import Appointment, AppointmentStatus
from app.models.doctor import Doctor
from app.models.patient import Patient
from app.services.notifications import build_booking_confirmation_email
from app.workers.celery_app import celery_app
from app.workers.tasks import (
    dispatch_booking_notifications,
    send_booking_confirmation_email,
    send_booking_confirmation_sms,
)
from main import app
from tests.conftest import build_client


def seed_doctor_and_patient(session: Session) -> tuple[Doctor, Patient]:
    doctor = Doctor(
        name="Dr. Maya Patel",
        specialization="Dental",
        work_start_time="09:00",
        work_end_time="12:00",
        working_days="1,2,3,4,5",
        slot_duration_minutes=30,
        is_active=True,
    )
    patient = Patient(full_name="Chris Wong", phone_number="+1-555-7777", email="chris@example.com")
    session.add(doctor)
    session.add(patient)
    session.commit()
    session.refresh(doctor)
    session.refresh(patient)
    return doctor, patient


def book(session: Session, doctor: Doctor, patient: Patient, start: str, end: str) -> Appointment:
    appointment = Appointment(
        doctor_id=doctor.id,  # type: ignore[arg-type]
        patient_id=patient.id,  # type: ignore[arg-type]
        start_time=datetime.fromisoformat(start),
        end_time=datetime.fromisoformat(end),
        reason="Cleaning",
        status=AppointmentStatus.CONFIRMED,
    )
    session.add(appointment)
    session.commit()
    session.refresh(appointment)
    return appointment


# --------------------------------------------------------------------------
# Notification task execution (eager mode)
# --------------------------------------------------------------------------


def test_confirmation_tasks_send_email_and_sms(db_engine, worker_session: Session, caplog):
    doctor, patient = seed_doctor_and_patient(worker_session)
    appointment = book(worker_session, doctor, patient, "2026-08-24T09:00:00", "2026-08-24T09:30:00")

    with caplog.at_level(logging.INFO):
        email_result = send_booking_confirmation_email.apply(args=(appointment.id,)).get()  # type: ignore[attr-defined]
        sms_result = send_booking_confirmation_sms.apply(args=(appointment.id,)).get()  # type: ignore[attr-defined]

    assert "email queued to chris@example.com" in email_result
    assert "sms queued to +1-555-7777" in sms_result
    assert "[EMAIL]" in caplog.text
    assert "Dr. Maya Patel" in caplog.text
    assert "[SMS]" in caplog.text


def test_cancelled_appointments_are_skipped(db_engine, worker_session: Session, caplog):
    doctor, patient = seed_doctor_and_patient(worker_session)
    appointment = book(worker_session, doctor, patient, "2026-08-24T10:00:00", "2026-08-24T10:30:00")
    appointment.status = AppointmentStatus.CANCELLED
    worker_session.add(appointment)
    worker_session.commit()

    with caplog.at_level(logging.INFO):
        result = send_booking_confirmation_email.apply(args=(appointment.id,)).get()  # type: ignore[attr-defined]

    assert result == "skipped"
    assert "[EMAIL]" not in caplog.text


def test_missing_appointment_does_not_raise(db_engine):
    # Idempotency/guard: replaying a notification for a deleted booking is a no-op.
    result = send_booking_confirmation_sms.apply(args=(99999,)).get()  # type: ignore[attr-defined]
    assert result == "skipped"


def test_dispatch_fans_out_to_both_tasks(db_engine, monkeypatch, worker_session: Session):
    doctor, patient = seed_doctor_and_patient(worker_session)
    appointment = book(worker_session, doctor, patient, "2026-08-24T11:00:00", "2026-08-24T11:30:00")

    called = []
    monkeypatch.setattr(send_booking_confirmation_email, "delay", lambda aid: called.append(("email", aid)))
    monkeypatch.setattr(send_booking_confirmation_sms, "delay", lambda aid: called.append(("sms", aid)))

    dispatch_booking_notifications(appointment.id)  # type: ignore[arg-type]

    assert ("email", appointment.id) in called
    assert ("sms", appointment.id) in called


# --------------------------------------------------------------------------
# Booking pipeline wiring (REST endpoint + agent tool)
# --------------------------------------------------------------------------


def test_rest_booking_triggers_notification_dispatch(db_engine, stub_notification_dispatch):
    client = build_client()
    doc_res = client.post("/api/v1/doctors/", json={"name": "Dr. Ana Reis", "specialization": "Cardiology"})
    doctor_id = doc_res.json()["id"]
    pat_res = client.post("/api/v1/patients/", json={"full_name": "Dana Lee", "phone_number": "+1-555-2222"})
    patient_id = pat_res.json()["id"]

    res = client.post(
        "/api/v1/appointments/",
        json={
            "doctor_id": doctor_id,
            "patient_id": patient_id,
            "start_time": "2026-08-25T09:00:00",
            "end_time": "2026-08-25T09:30:00",
        },
    )
    assert res.status_code == 201
    assert stub_notification_dispatch == [res.json()["id"]]


def test_agent_tool_never_double_books_a_slot(db_engine, worker_session: Session, stub_notification_dispatch):
    """Core safety property: the booking tool refuses overlapping slots.

    The LLM is bypassed here on purpose - this verifies the deterministic
    tool-level guarantee that the agent relies on.
    """
    from app.agent.tools import book_appointment_slot

    doctor, _ = seed_doctor_and_patient(worker_session)

    first = book_appointment_slot.invoke(
        {
            "doctor_id": doctor.id,
            "patient_phone": "+1-555-3333",
            "patient_name": "Erin Costa",
            "start_time_iso": "2026-08-26T09:00:00",
            "end_time_iso": "2026-08-26T09:30:00",
        }
    )
    assert "Successfully Confirmed" in first

    second = book_appointment_slot.invoke(
        {
            "doctor_id": doctor.id,
            "patient_phone": "+1-555-4444",
            "patient_name": "Frank Oz",
            "start_time_iso": "2026-08-26T09:15:00",
            "end_time_iso": "2026-08-26T09:45:00",
        }
    )
    assert second.startswith("Conflict:")

    # Exactly one appointment exists despite two booking attempts
    appointments = worker_session.exec(select(Appointment)).all()
    assert len(appointments) == 1
    # And only the successful booking dispatched notifications
    assert len(stub_notification_dispatch) == 1


def test_cancellation_releases_the_slot_for_rebooking(db_engine, worker_session: Session):
    """After cancellation the same slot must be bookable again."""
    from sqlmodel import Session as SqlSession  # noqa: F401

    from app.agent.tools import book_appointment_slot

    doctor, patient = seed_doctor_and_patient(worker_session)
    appointment = book(worker_session, doctor, patient, "2026-08-27T09:00:00", "2026-08-27T09:30:00")

    blocked = book_appointment_slot.invoke(
        {
            "doctor_id": doctor.id,
            "patient_phone": "+1-555-5555",
            "patient_name": "Gil Bates",
            "start_time_iso": "2026-08-27T09:00:00",
            "end_time_iso": "2026-08-27T09:30:00",
        }
    )
    assert blocked.startswith("Conflict:")

    appointment.status = AppointmentStatus.CANCELLED
    worker_session.add(appointment)
    worker_session.commit()

    rebooked = book_appointment_slot.invoke(
        {
            "doctor_id": doctor.id,
            "patient_phone": "+1-555-5555",
            "patient_name": "Gil Bates",
            "start_time_iso": "2026-08-27T09:00:00",
            "end_time_iso": "2026-08-27T09:30:00",
        }
    )
    assert "Successfully Confirmed" in rebooked


# --------------------------------------------------------------------------
# Notification templates
# --------------------------------------------------------------------------


def test_confirmation_email_template_contains_key_details():
    subject, body = build_booking_confirmation_email(
        patient_name="Chris Wong",
        doctor_name="Dr. Maya Patel",
        start_time=datetime(2026, 8, 24, 9, 0),
        end_time=datetime(2026, 8, 24, 9, 30),
        reason="Cleaning",
        appointment_id=42,
    )
    assert "#42" in subject
    for expected in ("Chris Wong", "Dr. Maya Patel", "Monday, August 24, 2026", "09:00 AM", "30 min"):
        assert expected in body
