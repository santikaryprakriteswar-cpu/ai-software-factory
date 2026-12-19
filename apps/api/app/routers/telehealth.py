from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models, schemas
from app.db import get_db
from app.services.eligibility import check
from app.services.scheduling import find_conflict

router = APIRouter(prefix="/telehealth", tags=["telehealth"])


@router.post("/providers", response_model=schemas.ProviderOut, status_code=201)
def create_provider(body: schemas.ProviderIn, db: Session = Depends(get_db)):
    p = models.Provider(**body.model_dump())
    db.add(p)
    db.commit()
    return p


@router.get("/providers", response_model=list[schemas.ProviderOut])
def list_providers(db: Session = Depends(get_db)):
    return db.scalars(select(models.Provider).order_by(models.Provider.id)).all()


@router.post("/patients", response_model=schemas.PatientOut, status_code=201)
def create_patient(body: schemas.PatientIn, db: Session = Depends(get_db)):
    p = models.Patient(**body.model_dump())
    db.add(p)
    db.commit()
    return p


@router.get("/patients", response_model=list[schemas.PatientOut])
def list_patients(db: Session = Depends(get_db)):
    return db.scalars(select(models.Patient).order_by(models.Patient.id)).all()


@router.post("/appointments", response_model=schemas.AppointmentOut, status_code=201)
def book_appointment(body: schemas.AppointmentIn, db: Session = Depends(get_db)):
    if db.get(models.Provider, body.provider_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "provider not found")
    if db.get(models.Patient, body.patient_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "patient not found")

    existing = db.scalars(
        select(models.Appointment).where(models.Appointment.provider_id == body.provider_id)
    ).all()
    conflict = find_conflict(body.start_time, body.end_time, existing)
    if conflict:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"provider already booked (appointment {conflict.id})"
        )

    appt = models.Appointment(**body.model_dump())
    db.add(appt)
    db.commit()
    return appt


@router.get("/appointments", response_model=list[schemas.AppointmentOut])
def list_appointments(provider_id: int | None = None, db: Session = Depends(get_db)):
    q = select(models.Appointment).order_by(models.Appointment.start_time)
    if provider_id is not None:
        q = q.where(models.Appointment.provider_id == provider_id)
    return db.scalars(q).all()


@router.post("/appointments/{appt_id}/cancel", response_model=schemas.AppointmentOut)
def cancel_appointment(appt_id: int, db: Session = Depends(get_db)):
    appt = db.get(models.Appointment, appt_id)
    if appt is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "appointment not found")
    appt.status = "cancelled"
    db.commit()
    return appt


@router.post("/eligibility", response_model=schemas.EligibilityOut)
def treatment_eligibility(body: schemas.EligibilityIn):
    """Can this patient be treated for this condition on HelixVM (age rules per treatment)?"""
    ok, reason = check(body.condition, body.date_of_birth, body.on or date.today())
    return {"condition": body.condition, "eligible": ok, "reason": reason}
