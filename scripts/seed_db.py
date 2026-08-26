"""Seed script to populate database with realistic sample clinic data."""
from datetime import date, datetime, timedelta, timezone
from sqlmodel import Session, select
from app.core.database import engine, init_db
from app.models.appointment import Appointment, AppointmentStatus
from app.models.doctor import Doctor
from app.models.patient import Patient


def seed_database():
    init_db()
    with Session(engine) as session:
        # Check if doctors already seeded
        if session.exec(select(Doctor)).first():
            print("Database already contains data, skipping seed.")
            return

        print("Seeding Doctors...")
        doctor1 = Doctor(
            name="Dr. Gregory House",
            specialization="Diagnostic & Internal Medicine",
            email="house@princetonplainsboro.com",
            phone="+1-555-0199",
            bio="Specialist in infectious diseases, nephrology, and complex diagnostic puzzles.",
            work_start_time="09:00",
            work_end_time="17:00",
            working_days="1,2,3,4,5",
            slot_duration_minutes=30,
            is_active=True,
        )
        doctor2 = Doctor(
            name="Dr. Allison Cameron",
            specialization="Immunology & Allergy",
            email="cameron@princetonplainsboro.com",
            phone="+1-555-0198",
            bio="Board-certified immunologist specializing in allergy management and auto-immune conditions.",
            work_start_time="08:30",
            work_end_time="16:30",
            working_days="1,2,3,4,5",
            slot_duration_minutes=30,
            is_active=True,
        )
        doctor3 = Doctor(
            name="Dr. Robert Chase",
            specialization="Cardiology & Intensive Care",
            email="chase@princetonplainsboro.com",
            phone="+1-555-0197",
            bio="Expert in cardiovascular health, preventative cardiology, and intensive care.",
            work_start_time="10:00",
            work_end_time="18:00",
            working_days="1,2,3,4,6",  # Mon-Thu + Sat
            slot_duration_minutes=45,
            is_active=True,
        )
        session.add_all([doctor1, doctor2, doctor3])
        session.commit()
        session.refresh(doctor1)
        session.refresh(doctor2)
        session.refresh(doctor3)

        print("Seeding Patients...")
        patient1 = Patient(
            full_name="John Doe",
            phone_number="+1-555-111-2233",
            email="johndoe@gmail.com",
            date_of_birth=date(1988, 4, 12),
            notes="History of seasonal allergies and mild asthma.",
        )
        patient2 = Patient(
            full_name="Jane Smith",
            phone_number="+1-555-222-3344",
            email="janesmith@yahoo.com",
            date_of_birth=date(1995, 11, 23),
            notes="Annual wellness checkup and routine blood tests.",
        )
        session.add_all([patient1, patient2])
        session.commit()
        session.refresh(patient1)
        session.refresh(patient2)

        print("Seeding Appointments...")
        today = date.today()
        # Seed an appointment for tomorrow at 10:00 AM
        tomorrow = today + timedelta(days=1)
        appt1 = Appointment(
            doctor_id=doctor1.id,  # type: ignore
            patient_id=patient1.id,  # type: ignore
            start_time=datetime.combine(tomorrow, datetime.min.time()).replace(hour=10, minute=0),
            end_time=datetime.combine(tomorrow, datetime.min.time()).replace(hour=10, minute=30),
            status=AppointmentStatus.CONFIRMED,
            reason="Persistent coughing and unexplained fatigue",
            notes="Booked via AI Receptionist",
        )
        session.add(appt1)
        session.commit()

        print("Database seeded successfully with demo clinic data!")


if __name__ == "__main__":
    seed_database()
