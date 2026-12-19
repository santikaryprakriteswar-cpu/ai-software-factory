#!/usr/bin/env python3
"""PostToolUse hook: auto-format the file Claude just edited (ruff for Python). Never fails."""

import json
import os
import subprocess
import sys


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    path = (data.get("tool_input") or {}).get("file_path") or ""
    root = os.environ.get("CLAUDE_PROJECT_DIR", ".")
    if path.endswith(".py"):
        ruff = os.path.join(root, "apps", "api", ".venv", "bin", "ruff")
        if os.path.exists(ruff):
            subprocess.run([ruff, "format", "--quiet", path], timeout=20)
            subprocess.run([ruff, "check", "--fix", "--quiet", path], timeout=20)


if __name__ == "__main__":
    try:
        main()
    finally:
        sys.exit(0)
