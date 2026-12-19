from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.db import get_db
from app.services.eligibility import is_eligible

router = APIRouter(prefix="/trials", tags=["trials"])


@router.post("", response_model=schemas.TrialOut, status_code=201)
def create_trial(body: schemas.TrialIn, db: Session = Depends(get_db)):
    if body.min_age > body.max_age:
        raise HTTPException(422, "min_age must be <= max_age")
    t = models.Trial(**body.model_dump())
    db.add(t)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "trial code already exists") from None
    return t


@router.get("", response_model=list[schemas.TrialOut])
def list_trials(db: Session = Depends(get_db)):
    return db.scalars(select(models.Trial).order_by(models.Trial.id)).all()


def _enrolled(db: Session, trial_id: int) -> int:
    q = select(func.count()).select_from(models.Subject).where(models.Subject.trial_id == trial_id)
    return db.scalar(q) or 0


def _get_trial(db: Session, trial_id: int) -> models.Trial:
    t = db.get(models.Trial, trial_id)
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "trial not found")
    return t


@router.post("/{trial_id}/enroll", response_model=schemas.SubjectOut, status_code=201)
def enroll(trial_id: int, body: schemas.EnrollIn, db: Session = Depends(get_db)):
    trial = _get_trial(db, trial_id)
    on = body.enrolled_on or date.today()
    ok, reason = is_eligible(trial, body.date_of_birth, on)
    if not ok:
        raise HTTPException(422, reason)

    enrolled = _enrolled(db, trial_id)
    if enrolled >= trial.target_enrollment:
        raise HTTPException(status.HTTP_409_CONFLICT, "trial enrollment is full")

    s = models.Subject(
        trial_id=trial_id,
        subject_code=body.subject_code,
        date_of_birth=body.date_of_birth,
        enrolled_on=on,
    )
    db.add(s)
    db.commit()
    return s


@router.get("/{trial_id}/progress", response_model=schemas.TrialProgress)
def progress(trial_id: int, db: Session = Depends(get_db)):
    trial = _get_trial(db, trial_id)
    enrolled = _enrolled(db, trial_id)
    pct = round(100.0 * enrolled / trial.target_enrollment, 1)
    return schemas.TrialProgress(
        trial_id=trial_id, enrolled=enrolled, target=trial.target_enrollment, percent=pct
    )
