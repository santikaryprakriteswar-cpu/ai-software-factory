"""Tiny .env loader (no dependency). Real environment variables win over the file."""

import os
from pathlib import Path


def load_env(path: str | Path = Path(__file__).resolve().parents[1] / ".env") -> None:
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def require(*names: str) -> dict[str, str]:
    missing = [n for n in names if not os.environ.get(n)]
    if missing:
        raise SystemExit(f"Missing env vars: {', '.join(missing)} (set them in .env)")
    return {n: os.environ[n] for n in names}
