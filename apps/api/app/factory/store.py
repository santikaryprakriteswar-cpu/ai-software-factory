"""Reads and writes FactoryRun rows (artefacts are one JSON document per run)."""

import json
import threading
from datetime import UTC, datetime
from typing import Any

from app import db as dbmod
from app.models import FactoryRun

_LOCK = threading.Lock()
FINAL = ("succeeded", "failed", "cancelled", "rejected")


def now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def get(run_id: int) -> FactoryRun | None:
    with dbmod.SessionLocal() as db:
        return db.get(FactoryRun, run_id)


def artifacts(run: FactoryRun) -> dict[str, Any]:
    try:
        return json.loads(run.artifacts or "{}")
    except ValueError:
        return {}


def update(run_id: int, art: dict[str, Any] | None = None, **fields: Any) -> None:
    """Set columns and merge top-level artefact keys. Final runs only accept artefact merges."""
    with _LOCK, dbmod.SessionLocal() as db:
        run = db.get(FactoryRun, run_id)
        if run is None:
            return
        if run.status in FINAL and "status" in fields and fields["status"] != run.status:
            fields.pop("status")
        for k, v in fields.items():
            setattr(run, k, v)
        if fields.get("status") in FINAL:
            run.finished_at = now()
        if art:
            cur = artifacts(run)
            cur.update(art)
            run.artifacts = json.dumps(cur, default=str)
        db.commit()


def stage(run_id: int, name: str, status: str, t_ms: int, note: str = "") -> None:
    """Stage clock for the stepper: running -> done | skipped | failed."""
    with _LOCK, dbmod.SessionLocal() as db:
        run = db.get(FactoryRun, run_id)
        if run is None:
            return
        cur = artifacts(run)
        st = cur.setdefault("stages", {})
        row = st.setdefault(name, {})
        if status == "running":
            row.update(status="running", started_at=now().isoformat() + "Z", note=note)
            row["_t0"] = t_ms
            run.stage = name
        else:
            row.update(status=status, note=note or row.get("note", ""))
            row["duration_ms"] = row.get("duration_ms", 0) + max(t_ms - row.pop("_t0", t_ms), 0)
        run.artifacts = json.dumps(cur, default=str)
        db.commit()
