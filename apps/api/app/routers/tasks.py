from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models, schemas
from app.db import get_db
from app.models import _now

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.post("", response_model=schemas.TaskOut, status_code=201)
def create_task(body: schemas.TaskIn, db: Session = Depends(get_db)):
    t = models.Task(**body.model_dump())
    db.add(t)
    db.commit()
    return t


@router.get("", response_model=list[schemas.TaskOut])
def list_tasks(
    status_: schemas.TaskStatus | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    # Backlog board: live work only (history rows feed the delivery metrics, not the board).
    q = select(models.Task).where(models.Task.is_backfill.is_(False)).order_by(models.Task.id)
    if status_:
        q = q.where(models.Task.status == status_)
    offset = (page - 1) * size
    return db.scalars(q.offset(offset).limit(size)).all()


def _get(db: Session, task_id: int) -> models.Task:
    t = db.get(models.Task, task_id)
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "task not found")
    return t


@router.get("/{task_id}", response_model=schemas.TaskOut)
def get_task(task_id: int, db: Session = Depends(get_db)):
    return _get(db, task_id)


@router.patch("/{task_id}", response_model=schemas.TaskOut)
def update_task(task_id: int, body: schemas.TaskPatch, db: Session = Depends(get_db)):
    t = _get(db, task_id)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(t, k, v)
    if "status" in changes:
        t.resolved_at = _now() if t.status == "done" else None
    db.commit()
    return t


@router.delete("/{task_id}", status_code=204)
def delete_task(task_id: int, db: Session = Depends(get_db)):
    db.delete(_get(db, task_id))
    db.commit()
