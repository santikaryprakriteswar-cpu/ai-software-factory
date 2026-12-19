from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Telehealth ----------
class ProviderIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    specialty: str = Field(min_length=1, max_length=80)


class ProviderOut(ORM, ProviderIn):
    id: int


class PatientIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    date_of_birth: date


class PatientOut(ORM, PatientIn):
    id: int


class AppointmentIn(BaseModel):
    provider_id: int
    patient_id: int
    start_time: datetime
    end_time: datetime

    @model_validator(mode="after")
    def check_window(self) -> "AppointmentIn":
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        return self


class AppointmentOut(ORM, AppointmentIn):
    id: int
    status: str


# ---------- Clinical trials ----------
class TrialIn(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=1, max_length=200)
    min_age: int = Field(ge=0, le=120)
    max_age: int = Field(ge=0, le=120)
    target_enrollment: int = Field(gt=0)


class TrialOut(ORM, TrialIn):
    id: int


class EnrollIn(BaseModel):
    subject_code: str = Field(min_length=1, max_length=40)
    date_of_birth: date
    enrolled_on: date | None = None


class SubjectOut(ORM):
    id: int
    trial_id: int
    subject_code: str
    date_of_birth: date
    enrolled_on: date


class TrialProgress(BaseModel):
    trial_id: int
    enrolled: int
    target: int
    percent: float


# ---------- Tasks ----------
TaskStatus = Literal["todo", "in_progress", "in_review", "done"]
TaskPriority = Literal["low", "medium", "high", "critical"]
TaskKind = Literal["feature", "bug", "onboarding", "ops"]


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    status: TaskStatus = "todo"
    priority: TaskPriority = "medium"
    assignee: str | None = None
    jira_key: str | None = None
    kind: TaskKind = "feature"
    ai_assisted: bool = False


class TaskPatch(BaseModel):
    title: str | None = None
    description: str | None = None
    status: TaskStatus | None = None
    priority: TaskPriority | None = None
    assignee: str | None = None
    kind: TaskKind | None = None
    ai_assisted: bool | None = None


class TaskOut(ORM, TaskIn):
    id: int
    created_at: datetime
    resolved_at: datetime | None = None
