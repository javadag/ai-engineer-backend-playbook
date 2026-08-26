"""Patient registration via the agent: explicit tool + booking auto-registration."""

from sqlmodel import Session, col, select

from app.agent.tools import book_appointment_slot, register_patient
from app.models.patient import Patient
from tests.test_workers import seed_doctor_and_patient


def count_patients(session: Session, phone: str) -> int:
    return len(
        session.exec(
            select(Patient).where(col(Patient.phone_number) == phone)
        ).all()
    )


# --------------------------------------------------------------------------
# register_patient tool
# --------------------------------------------------------------------------


def test_register_patient_creates_record(db_engine, worker_session: Session):
    result = register_patient.invoke(
        {"full_name": "Nina Torres", "phone_number": "+1-555-6001", "email": "nina@example.com"}
    )
    assert "registered successfully" in result

    patient = worker_session.exec(
        select(Patient).where(col(Patient.phone_number) == "+1-555-6001")
    ).one()
    assert patient.full_name == "Nina Torres"
    assert patient.email == "nina@example.com"


def test_register_patient_is_idempotent(db_engine, worker_session: Session):
    register_patient.invoke({"full_name": "Nina Torres", "phone_number": "+1-555-6002"})
    second = register_patient.invoke(
        {"full_name": "Different Name Same Phone", "phone_number": "+1-555-6002"}
    )

    assert "already registered" in second
    # Still exactly one record, with the ORIGINAL name preserved.
    assert count_patients(worker_session, "+1-555-6002") == 1
    patient = worker_session.exec(
        select(Patient).where(col(Patient.phone_number) == "+1-555-6002")
    ).one()
    assert patient.full_name == "Nina Torres"


def test_register_patient_rejects_bad_date_format(db_engine):
    result = register_patient.invoke(
        {"full_name": "Bad Dob", "phone_number": "+1-555-6003", "date_of_birth": "31-12-1990"}
    )
    assert "Invalid date_of_birth" in result


# --------------------------------------------------------------------------
# Booking path still self-registers unknown callers (pre-existing behavior)
# --------------------------------------------------------------------------


def test_booking_auto_registers_new_patient(db_engine, worker_session: Session):
    doctor, _ = seed_doctor_and_patient(worker_session)

    result = book_appointment_slot.invoke(
        {
            "doctor_id": doctor.id,
            "patient_phone": "+1-555-7001",
            "patient_name": "Omar Reed",
            "start_time_iso": "2026-09-01T09:00:00",
            "end_time_iso": "2026-09-01T09:30:00",
        }
    )
    assert "Successfully Confirmed" in result
    assert count_patients(worker_session, "+1-555-7001") == 1
