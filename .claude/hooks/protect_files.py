#!/usr/bin/env python3
"""PreToolUse hook: block edits to secrets and generated files. Exit 2 = block, stderr -> Claude."""

import json
import os
import sys

PROTECTED_NAMES = {".env", "package-lock.json"}
PROTECTED_PREFIXES = (".git/",)


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    path = (data.get("tool_input") or {}).get("file_path") or ""
    root = os.environ.get("CLAUDE_PROJECT_DIR", "")
    rel = os.path.relpath(path, root) if root and os.path.isabs(path) else path
    name = os.path.basename(rel)
    if name in PROTECTED_NAMES or name.startswith(".env.") and name != ".env.example":
        print(f"Blocked: {rel} is protected (secrets / generated). Ask the user.", file=sys.stderr)
        return 2
    if rel.startswith(PROTECTED_PREFIXES):
        print(f"Blocked: {rel} is inside .git/.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
