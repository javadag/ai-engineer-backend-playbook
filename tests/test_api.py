import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from app.api.deps import get_session
from app.models.appointment import AppointmentStatus
from main import app


@pytest.fixture(name="session")
def session_fixture():
    # Use in-memory SQLite for clean isolated tests
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture(name="client")
def client_fixture(session: Session):
    def get_session_override():
        return session

    app.dependency_overrides[get_session] = get_session_override
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


def test_root_endpoint(client: TestClient):
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["api_v1"] == "/api/v1"


def test_doctor_crud_and_availability(client: TestClient):
    # 1. Create a doctor (Mon-Fri 09:00 - 12:00, 30m slots)
    doctor_payload = {
        "name": "Dr. Sarah Jenkins",
        "specialization": "Dermatology",
        "email": "sarah.jenkins@clinic.com",
        "phone": "+1-555-0101",
        "bio": "Board certified dermatologist with 10 years experience.",
        "work_start_time": "09:00",
        "work_end_time": "12:00",
        "working_days": "1,2,3,4,5",
        "slot_duration_minutes": 30,
        "is_active": True,
    }
    create_res = client.post("/api/v1/doctors/", json=doctor_payload)
    assert create_res.status_code == 201
    doctor = create_res.json()
    doctor_id = doctor["id"]
    assert doctor["name"] == "Dr. Sarah Jenkins"
    assert doctor["slot_duration_minutes"] == 30

    # 2. Get doctor details
    get_res = client.get(f"/api/v1/doctors/{doctor_id}")
    assert get_res.status_code == 200
    assert get_res.json()["specialization"] == "Dermatology"

    # 3. List doctors with filter
    list_res = client.get("/api/v1/doctors/?specialization=derma")
    assert list_res.status_code == 200
    assert len(list_res.json()) == 1

    # 4. Check available slots on a Monday (2026-08-24 is a Monday)
    monday_date = "2026-08-24"
    avail_res = client.get(f"/api/v1/doctors/{doctor_id}/availability?date={monday_date}")
    assert avail_res.status_code == 200
    avail_data = avail_res.json()
    assert avail_data["is_working_day"] is True
    assert avail_data["total_slots"] == 6  # 09:00-09:30, 09:30-10:00, 10:00-10:30, 10:30-11:00, 11:00-11:30, 11:30-12:00
    assert avail_data["available_slots_count"] == 6

    # 5. Check slots on Sunday (non-working day)
    sunday_date = "2026-08-30"
    sunday_res = client.get(f"/api/v1/doctors/{doctor_id}/availability?date={sunday_date}")
    assert sunday_res.status_code == 200
    assert sunday_res.json()["is_working_day"] is False
    assert sunday_res.json()["total_slots"] == 0


def test_patient_crud_and_lookup(client: TestClient):
    patient_payload = {
        "full_name": "Alice Johnson",
        "phone_number": "+1-555-9876",
        "email": "alice@example.com",
        "date_of_birth": "1990-05-15",
        "notes": "Allergic to penicillin",
    }
    create_res = client.post("/api/v1/patients/", json=patient_payload)
    assert create_res.status_code == 201
    patient = create_res.json()
    assert patient["phone_number"] == "+1-555-9876"

    # Duplicate phone should be rejected with 409
    dup_res = client.post("/api/v1/patients/", json=patient_payload)
    assert dup_res.status_code == 409

    # Lookup by phone
    phone_res = client.get("/api/v1/patients/by-phone/+1-555-9876")
    assert phone_res.status_code == 200
    assert phone_res.json()["full_name"] == "Alice Johnson"

    # Search patients
    search_res = client.get("/api/v1/patients/?query=alice")
    assert search_res.status_code == 200
    assert len(search_res.json()) == 1


def test_appointment_booking_and_conflict_prevention(client: TestClient):
    # Setup Doctor
    doc_res = client.post(
        "/api/v1/doctors/",
        json={
            "name": "Dr. Mark Sloan",
            "specialization": "Cardiology",
            "work_start_time": "08:00",
            "work_end_time": "12:00",
            "working_days": "1,2,3,4,5",
            "slot_duration_minutes": 30,
        },
    )
    doctor_id = doc_res.json()["id"]

    # Setup Patient
    pat_res = client.post(
        "/api/v1/patients/",
        json={
            "full_name": "Bob Miller",
            "phone_number": "+1-555-4321",
        },
    )
    patient_id = pat_res.json()["id"]

    # Book appointment: 2026-08-24 09:00 to 09:30
    appt_payload = {
        "doctor_id": doctor_id,
        "patient_id": patient_id,
        "start_time": "2026-08-24T09:00:00",
        "end_time": "2026-08-24T09:30:00",
        "reason": "Routine heart checkup",
    }
    book_res = client.post("/api/v1/appointments/", json=appt_payload)
    assert book_res.status_code == 201
    appt = book_res.json()
    appt_id = appt["id"]
    assert appt["status"] == "confirmed"

    # Verify doctor availability now shows 1 slot booked
    avail_res = client.get(f"/api/v1/doctors/{doctor_id}/availability?date=2026-08-24")
    avail_data = avail_res.json()
    assert avail_data["available_slots_count"] == avail_data["total_slots"] - 1
    first_slot = avail_data["slots"][2]  # 08:00, 08:30, 09:00
    assert first_slot["start_time"].startswith("2026-08-24T09:00:00")
    assert first_slot["is_available"] is False

    # Attempt to double-book overlapping slot -> should return 409 Conflict
    conflict_res = client.post(
        "/api/v1/appointments/",
        json={
            "doctor_id": doctor_id,
            "patient_id": patient_id,
            "start_time": "2026-08-24T09:15:00",
            "end_time": "2026-08-24T09:45:00",
            "reason": "Second booking attempt",
        },
    )
    assert conflict_res.status_code == 409

    # Cancel appointment
    cancel_res = client.patch(
        f"/api/v1/appointments/{appt_id}/status",
        json={"status": "cancelled", "notes": "Patient had an emergency"},
    )
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "cancelled"

    # Now that it's cancelled, the slot should be available again
    avail_after_cancel = client.get(f"/api/v1/doctors/{doctor_id}/availability?date=2026-08-24")
    assert avail_after_cancel.json()["available_slots_count"] == avail_data["total_slots"]


def test_clinic_knowledge_base(client: TestClient):
    # Create knowledge entries
    k1 = {
        "category": "insurance",
        "title": "Accepted Health Insurance Plans",
        "content": "We accept BlueCross BlueShield, Aetna, Cigna, Medicare, and UnitedHealthcare.",
        "tags": "insurance,payment,coverage,aetna,cigna,medicare",
    }
    k2 = {
        "category": "location",
        "title": "Clinic Address & Parking",
        "content": "123 Medical Center Way, Suite 400. Free underground parking in Garage B.",
        "tags": "address,parking,directions,location",
    }
    res1 = client.post("/api/v1/knowledge/", json=k1)
    res2 = client.post("/api/v1/knowledge/", json=k2)
    assert res1.status_code == 201
    assert res2.status_code == 201

    # Search knowledge by category
    cat_res = client.get("/api/v1/knowledge/?category=insurance")
    assert cat_res.status_code == 200
    assert len(cat_res.json()) == 1
    assert "BlueCross" in cat_res.json()[0]["content"]

    # Search knowledge by query keyword
    query_res = client.get("/api/v1/knowledge/?query=parking")
    assert query_res.status_code == 200
    assert len(query_res.json()) == 1
    assert "Garage B" in query_res.json()[0]["content"]
