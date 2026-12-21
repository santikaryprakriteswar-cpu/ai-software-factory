"""Inbound Jira webhook: mirrors Jira issues into EngineeringPulse tasks.

Configure in Jira: Settings -> System -> WebHooks
  URL:    https://<api-host>/integrations/jira/webhook
  Events: Issue created, Issue updated, Issue deleted
  Header: X-Webhook-Secret = JIRA_WEBHOOK_SECRET
"""

import hmac
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.config import get_settings
from app.db import get_db

router = APIRouter(prefix="/integrations/jira", tags=["integrations"])

# Jira status category key -> EngineeringPulse task status
STATUS_MAP = {"new": "todo", "indeterminate": "in_progress", "done": "done"}
# Jira priority name -> EngineeringPulse priority
PRIORITY_MAP = {
    "highest": "critical",
    "high": "high",
    "medium": "medium",
    "low": "low",
    "lowest": "low",
}


def _verify(secret_header: str | None) -> None:
    expected = get_settings().jira_webhook_secret
    if not expected:
        return  # verification disabled (local dev)
    if not secret_header or not hmac.compare_digest(secret_header, expected):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid webhook secret")


# Labels that mark sustaining engineering on an existing product (not a defect, not new scope).
SUSTAINING_LABELS = {"upgrade", "tech-debt", "security", "dependency", "sustaining", "legacy"}


def _to_task_fields(issue: dict) -> dict:
    f = issue.get("fields", {}) or {}
    status_cat = ((f.get("status") or {}).get("statusCategory") or {}).get("key", "new")
    priority = ((f.get("priority") or {}).get("name") or "medium").lower()
    assignee = (f.get("assignee") or {}).get("displayName")
    desc = f.get("description")
    labels = [lbl.lower() for lbl in (f.get("labels") or [])]
    issue_type = ((f.get("issuetype") or {}).get("name") or "").lower()
    if "onboarding" in labels:
        kind = "onboarding"
    elif issue_type == "bug":
        kind = "bug"
    elif SUSTAINING_LABELS & set(labels):
        kind = "upgrade"
    elif "ops" in labels or "sre" in labels:
        kind = "ops"
    else:
        kind = "feature"
    fields = {
        "title": (f.get("summary") or issue.get("key", "Untitled"))[:200],
        "description": desc if isinstance(desc, str) else "",
        "status": STATUS_MAP.get(status_cat, "todo"),
        "priority": PRIORITY_MAP.get(priority, "medium"),
        "assignee": assignee,
        "kind": kind,
        "effort_hours": round(f["timespent"] / 3600, 2) if f.get("timespent") else None,
        "ai_assisted": "ai-assisted" in labels,
        "resolved_at": _jira_time(f.get("resolutiondate")),
    }
    created = _jira_time(f.get("created"))
    if created:
        fields["created_at"] = created
    return fields


def _jira_time(value: str | None) -> datetime | None:
    """Jira sends e.g. 2026-12-01T10:15:30.000+0000; store naive UTC."""
    if not value:
        return None
    try:
        dt = datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%f%z")
    except ValueError:
        return None
    return dt.astimezone(UTC).replace(tzinfo=None)


@router.post("/webhook")
def jira_webhook(
    payload: dict,
    db: Session = Depends(get_db),
    x_webhook_secret: str | None = Header(default=None),
):
    _verify(x_webhook_secret)
    event = payload.get("webhookEvent", "")
    issue = payload.get("issue") or {}
    key = issue.get("key")
    if not key:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "payload has no issue key")

    task = db.scalar(select(models.Task).where(models.Task.jira_key == key))

    if event == "jira:issue_deleted":
        if task:
            db.delete(task)
            db.commit()
        return {"action": "deleted", "jira_key": key}

    fields = _to_task_fields(issue)
    if task is None:
        task = models.Task(jira_key=key, **fields)
        db.add(task)
        action = "created"
    else:
        for k, v in fields.items():
            setattr(task, k, v)
        action = "updated"
    db.commit()
    return {"action": action, "jira_key": key, "task_id": task.id}
