from fastapi import APIRouter, HTTPException, Query, status
from sqlmodel import col, or_, select

from app.api.deps import SessionDep
from app.models.patient import (
    Patient,
    PatientCreate,
    PatientRead,
    PatientUpdate,
)

router = APIRouter(prefix="/patients", tags=["Patients"])


@router.post("/", response_model=PatientRead, status_code=status.HTTP_201_CREATED)
def create_patient(patient_in: PatientCreate, session: SessionDep):
    """Register a new patient into the clinic system."""
    # Check if patient with this phone already exists
    existing = session.exec(
        select(Patient).where(Patient.phone_number == patient_in.phone_number)
    ).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Patient with phone number '{patient_in.phone_number}' already exists",
        )
        
    patient = Patient.model_validate(patient_in)
    session.add(patient)
    session.commit()
    session.refresh(patient)
    return patient


@router.get("/", response_model=list[PatientRead])
def list_patients(
    session: SessionDep,
    query: str | None = Query(default=None, description="Search by name, phone, or email"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
):
    """List patients with optional search filtering."""
    statement = select(Patient)
    if query:
        search_pattern = f"%{query}%"
        statement = statement.where(
            or_(
                col(Patient.full_name).ilike(search_pattern),
                col(Patient.phone_number).ilike(search_pattern),
                col(Patient.email).ilike(search_pattern),
            )
        )
    statement = statement.offset(offset).limit(limit)
    return session.exec(statement).all()


@router.get("/by-phone/{phone_number}", response_model=PatientRead)
def get_patient_by_phone(phone_number: str, session: SessionDep):
    """Lookup a patient record by their phone number (ideal for caller ID / voice agent)."""
    patient = session.exec(
        select(Patient).where(Patient.phone_number == phone_number)
    ).first()
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient with phone number '{phone_number}' not found",
        )
    return patient


@router.get("/{patient_id}", response_model=PatientRead)
def get_patient(patient_id: int, session: SessionDep):
    """Fetch patient details by ID."""
    patient = session.get(Patient, patient_id)
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient with ID {patient_id} not found",
        )
    return patient


@router.patch("/{patient_id}", response_model=PatientRead)
def update_patient(patient_id: int, patient_update: PatientUpdate, session: SessionDep):
    """Update patient demographic or contact information."""
    patient = session.get(Patient, patient_id)
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient with ID {patient_id} not found",
        )

    # Check unique phone conflict if phone is being changed
    if patient_update.phone_number and patient_update.phone_number != patient.phone_number:
        existing = session.exec(
            select(Patient).where(
                Patient.phone_number == patient_update.phone_number,
                Patient.id != patient_id,
            )
        ).first()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Another patient with phone number '{patient_update.phone_number}' already exists",
            )

    update_data = patient_update.model_dump(exclude_unset=True)
    patient.sqlmodel_update(update_data)
    session.add(patient)
    session.commit()
    session.refresh(patient)
    return patient
