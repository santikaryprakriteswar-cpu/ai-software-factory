"""Golden datasets: versioned JSON files in evals/datasets at the repo root.

Each dataset has fields (what the model must answer) and cases (input + expected answer +
rationale). The content hash is stored on every eval run, so a result always points at the
exact dataset it was graded against.
"""

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.config import REPO_ROOT

DATASET_DIR = Path(REPO_ROOT) / "evals" / "datasets"
FIELD_TYPES = ("binary", "choice", "multilabel")


class DatasetError(ValueError):
    pass


def _validate(d: dict[str, Any]) -> None:
    for key in ("id", "title", "agent", "version", "instructions", "fields", "cases"):
        if key not in d:
            raise DatasetError(f"{d.get('id', '?')}: missing {key}")
    primary = [f for f in d["fields"] if f.get("primary")]
    if len(primary) != 1:
        raise DatasetError(f"{d['id']}: exactly one primary field is required")
    seen = set()
    for c in d["cases"]:
        if c["id"] in seen:
            raise DatasetError(f"{d['id']}: duplicate case {c['id']}")
        seen.add(c["id"])
        for f in d["fields"]:
            if f["type"] not in FIELD_TYPES:
                raise DatasetError(f"{d['id']}: unknown field type {f['type']}")
            labels = labels_for(f, c)
            exp = c["expected"].get(f["name"])
            values = exp if f["type"] == "multilabel" else [exp]
            if not isinstance(values, list) or any(v not in labels for v in values):
                raise DatasetError(f"{d['id']}/{c['id']}: expected {f['name']}={exp} not in labels")
            if f["type"] == "binary" and f.get("positive") not in labels:
                raise DatasetError(f"{d['id']}: positive label missing")


def labels_for(field: dict[str, Any], case: dict[str, Any]) -> list[str]:
    """Allowed answers for a field on a case (some fields take their options from the case)."""
    if field["labels"] == "per_case" or field["name"] in case.get("options", {}):
        return list(case.get("options", {}).get(field["name"], []))
    return list(field["labels"])


@lru_cache(maxsize=1)
def _load_all(stamp: tuple[tuple[str, float], ...]) -> dict[str, dict[str, Any]]:
    out = {}
    for path, _ in stamp:
        raw = Path(path).read_bytes()
        d = json.loads(raw)
        _validate(d)
        d["hash"] = hashlib.sha256(raw).hexdigest()[:12]
        d["file"] = f"evals/datasets/{Path(path).name}"
        out[d["id"]] = d
    return out


def all_datasets() -> dict[str, dict[str, Any]]:
    files = sorted(DATASET_DIR.glob("*.json"))
    return _load_all(tuple((str(p), p.stat().st_mtime) for p in files))


def get(dataset_id: str) -> dict[str, Any]:
    d = all_datasets().get(dataset_id)
    if d is None:
        raise DatasetError(f"unknown dataset {dataset_id}")
    return d


def summary(d: dict[str, Any]) -> dict[str, Any]:
    primary = next(f for f in d["fields"] if f.get("primary"))
    return {
        "id": d["id"],
        "title": d["title"],
        "agent": d["agent"],
        "description": d.get("description", ""),
        "version": d["version"],
        "hash": d["hash"],
        "file": d["file"],
        "cases": len(d["cases"]),
        "task": primary["type"],
        "positive": primary.get("positive"),
        "fields": [
            {k: f.get(k) for k in ("name", "type", "labels", "positive", "primary", "help")}
            | {"scored_when": f.get("scored_when")}
            for f in d["fields"]
        ],
    }
