from datetime import date, datetime
from langchain_core.tools import tool
from sqlmodel import Session, col, select

from app.core.database import engine
from app.models.appointment import Appointment, AppointmentStatus
from app.models.doctor import Doctor
from app.models.knowledge import ClinicKnowledge
from app.models.patient import Patient
from app.services.embeddings import get_embedding
from app.services.knowledge_service import semantic_search
from app.services.schedule_service import check_appointment_conflict, get_doctor_availability_for_date
from app.workers.tasks import dispatch_booking_notifications


@tool
def search_clinic_knowledge(query: str) -> str:
    """
    Search clinic policies, hours, pricing, accepted insurance, cancellations, and FAQs.
    Use this whenever the patient asks general questions about the clinic.
    """
    with Session(engine) as session:
        query_vector = get_embedding(query)
        hits = semantic_search(session, query_vector, limit=3)

        if not hits:
            return "No specific clinic policy found for this question."

        snippets = [f"[{h.item.title}]: {h.item.content}" for h in hits]

        return "\n\n".join(snippets)


@tool
def list_doctors(specialization: str | None = None) -> str:
    """
    List all active doctors in the clinic and their specialties.
    Optional parameter: specialization (e.g. 'Dermatology', 'Cardiology', 'Dental').
    """
    with Session(engine) as session:
        statement = select(Doctor).where(col(Doctor.is_active).is_(True))

        if specialization:
            statement = statement.where(col(Doctor.specialization).ilike(f"%{specialization}%"))
        doctors = session.exec(statement).all()

        if not doctors:
            return "No doctors found matching that criteria."

        return "\n".join([
            f"ID: {d.id} | Name: {d.name} | Specialty: {d.specialization} | Hours: {d.work_start_time}-{d.work_end_time}" for d in doctors
        ])


@tool
def check_doctor_availability(doctor_id: int, target_date_str: str) -> str:
    """
    Check all available appointment slots for a doctor on a specific date.
    target_date_str must be in format 'YYYY-MM-DD' (e.g. '2026-08-25').
    """
    try:
        target_date = date.fromisoformat(target_date_str)
    except ValueError:
        return f"Invalid date format '{target_date_str}'. Please use YYYY-MM-DD."

    with Session(engine) as session:
        doctor = session.get(Doctor, doctor_id)
        if not doctor or not doctor.is_active:
            return f"Doctor with ID {doctor_id} not found or inactive."

        availability = get_doctor_availability_for_date(session, doctor, target_date)
        if not availability.is_working_day:
            return f"{doctor.name} does not work on {target_date.strftime('%A, %Y-%m-%d')}."

        free_slots = [s.start_time.strftime("%H:%M") for s in availability.slots if s.is_available]
        if not free_slots:
            return f"No available slots for {doctor.name} on {target_date_str}. All slots are booked."

        return f"Available slots for {doctor.name} on {target_date_str}: {', '.join(free_slots)}"


@tool
def lookup_patient_by_phone(phone_number: str) -> str:
    """
    Look up an existing patient record by phone number.
    """
    with Session(engine) as session:
        statement = select(Patient).where(col(Patient.phone_number) == phone_number.strip())

        patient = session.exec(statement).first()
        if not patient:
            return f"No patient record found with phone number {phone_number}."
        return f"Found Patient: ID={patient.id}, Name={patient.full_name}, Phone={patient.phone_number}"


@tool
def register_patient(
    full_name: str,
    phone_number: str,
    email: str | None = None,
    date_of_birth: str | None = None,
) -> str:
    """
    Register a NEW patient with the clinic (or return their existing record).
    Use when a caller wants to sign up, or before booking if no patient record
    was found for their phone number.
    - date_of_birth is optional, format 'YYYY-MM-DD'.
    If a patient with this phone number already exists, their record is
    returned unchanged - no duplicate is created.
    """
    with Session(engine) as session:
        existing = session.exec(select(Patient).where(col(Patient.phone_number) == phone_number.strip())).first()
        if existing:
            return (f"Patient already registered: ID={existing.id}, Name={existing.full_name}, "
                    f"Phone={existing.phone_number}")

        dob = None
        if date_of_birth:
            try:
                dob = date.fromisoformat(date_of_birth)
            except ValueError:
                return f"Invalid date_of_birth '{date_of_birth}'. Please use YYYY-MM-DD."

        patient = Patient(
            full_name=full_name.strip(),
            phone_number=phone_number.strip(),
            email=email,
            date_of_birth=dob,
        )
        session.add(patient)
        session.commit()
        session.refresh(patient)
        return (f"✅ Patient registered successfully!\n"
                f"Patient ID: {patient.id}\n"
                f"Name: {patient.full_name} ({patient.phone_number})")


@tool
def book_appointment_slot(
    doctor_id: int,
    patient_phone: str,
    patient_name: str,
    start_time_iso: str,
    end_time_iso: str,
    reason: str = "General Consultation",
) -> str:
    """
    Book a confirmed appointment.
    - start_time_iso: 'YYYY-MM-DDTHH:MM:SS' (e.g. '2026-08-25T09:00:00')
    - end_time_iso: 'YYYY-MM-DDTHH:MM:SS' (e.g. '2026-08-25T09:30:00')
    """
    try:
        start_dt = datetime.fromisoformat(start_time_iso)
        end_dt = datetime.fromisoformat(end_time_iso)
    except ValueError:
        return "Invalid datetime format. Please use ISO format: 'YYYY-MM-DDTHH:MM:SS'."

    with Session(engine) as session:
        # 1. Verify doctor
        doctor = session.get(Doctor, doctor_id)
        if not doctor:
            return f"Error: Doctor ID {doctor_id} does not exist."

        # 2. Conflict check
        if check_appointment_conflict(session, doctor_id, start_dt, end_dt):
            return f"Conflict: {doctor.name} already has an appointment booked at {start_dt.strftime('%H:%M')} on {start_dt.strftime('%Y-%m-%d')}."

        # 3. Find or create patient (auto-registration for unknown callers)
        statement = select(Patient).where(col(Patient.phone_number) == patient_phone.strip())
        patient = session.exec(statement).first()
        if not patient:
            patient = Patient(full_name=patient_name.strip(), phone_number=patient_phone.strip())
            session.add(patient)
            session.commit()
            session.refresh(patient)

        # 4. Create appointment
        appointment = Appointment(
            doctor_id=doctor_id,
            patient_id=patient.id,  # type: ignore
            start_time=start_dt,
            end_time=end_dt,
            reason=reason,
            status=AppointmentStatus.CONFIRMED,
        )

        session.add(appointment)
        session.commit()
        session.refresh(appointment)

        dispatch_booking_notifications(appointment.id)  # type: ignore[arg-type]

        return (f"✅ Appointment Successfully Confirmed!\n"
                f"Appointment ID: {appointment.id}\n"
                f"Doctor: {doctor.name}\n"
                f"Patient: {patient.full_name} ({patient.phone_number})\n"
                f"Date & Time: {start_dt.strftime('%A, %B %d, %Y at %I:%M %p')}")
