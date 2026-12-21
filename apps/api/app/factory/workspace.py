"""The factory's isolated workspace: a git worktree on its own factory/ branch, plus the file and
test tools the agents use inside it. Your own working copy is never touched."""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool, StructuredTool

from app.config import REPO_ROOT, get_settings

# Paths the agents may never read or write in the worktree.
BLOCKED = (".env", ".git/", "secrets", ".pem", ".key")
# Paths the agents may read but never change: CI, repo rules and the factory itself.
READ_ONLY = (".github/", "AGENTS.md", "CLAUDE.md", ".claude/", "apps/api/app/factory/")
SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    "dist",
    "coverage",
    ".factory",
}
TEXT = {".py", ".ts", ".tsx", ".js", ".json", ".md", ".toml", ".yml", ".yaml", ".css", ".txt"}


class WorkspaceError(RuntimeError):
    pass


def git(args: list[str], cwd: Path, timeout: int = 120, check: bool = True) -> str:
    r = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
        stdin=subprocess.DEVNULL,
        encoding="utf-8",
        errors="replace",
    )
    if check and r.returncode != 0:
        raise WorkspaceError(f"git {' '.join(args[:3])}: {(r.stderr or r.stdout).strip()[:600]}")
    return r.stdout.strip()


def slug(text: str, n: int = 40) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:n].strip("-") or "change"


class Workspace:
    def __init__(self, run_id: int, path: Path, branch: str, base_sha: str, repo: Path) -> None:
        self.run_id, self.path, self.branch, self.base_sha, self.repo = (
            run_id,
            path,
            branch,
            base_sha,
            repo,
        )
        self._tests_lock = threading.Lock()

    # ------------------------------------------------------------------ lifecycle
    @classmethod
    def create(
        cls, run_id: int, key: str, summary: str, fetch: bool, repo: Path | None = None
    ) -> "Workspace":
        repo = repo or Path(REPO_ROOT)
        s = get_settings()
        if not (repo / ".git").exists():
            raise WorkspaceError(f"{repo} is not a git repository (see Step 14)")
        base = s.factory_base_branch
        ref = base
        if fetch:
            try:
                git(["fetch", s.factory_git_remote, base], repo, timeout=120)
                ref = f"{s.factory_git_remote}/{base}"
            except (WorkspaceError, subprocess.TimeoutExpired):
                ref = base
        if not git(["rev-parse", "--verify", "--quiet", ref], repo, check=False):
            ref = "HEAD"
        base_sha = git(["rev-parse", ref], repo)
        branch = f"factory/{key}-{slug(summary)}"
        path = repo / ".factory" / "worktrees" / f"run-{run_id}"
        if path.exists():
            git(["worktree", "remove", "--force", str(path)], repo, check=False)
            shutil.rmtree(path, ignore_errors=True)
        git(["worktree", "prune"], repo, check=False)
        # Drop older factory worktrees that still hold this branch (re-run of the same story).
        listing = git(["worktree", "list", "--porcelain"], repo, check=False)
        for block in listing.split("\n\n"):
            if f"branch refs/heads/{branch}" in block:
                wt = block.splitlines()[0].removeprefix("worktree ").strip()
                git(["worktree", "remove", "--force", wt], repo, check=False)
        path.parent.mkdir(parents=True, exist_ok=True)
        git(["worktree", "add", "-B", branch, str(path), base_sha], repo)
        return cls(run_id, path, branch, base_sha, repo)

    @classmethod
    def attach(cls, run_id: int, path: str, branch: str, base_sha: str) -> "Workspace":
        p = Path(path)
        if not p.exists():
            raise WorkspaceError(f"the run's worktree {p} no longer exists; start a new run")
        return cls(run_id, p, branch, base_sha, Path(REPO_ROOT))

    # ------------------------------------------------------------------ git
    def diff(self) -> str:
        git(["add", "-A"], self.path)
        return git(["diff", "--cached", "--stat", "--patch", self.base_sha], self.path)

    def changed_files(self) -> list[str]:
        git(["add", "-A"], self.path)
        out = git(["diff", "--cached", "--name-only", self.base_sha], self.path)
        return [f for f in out.splitlines() if f]

    def commit(self, message: str) -> str:
        git(["add", "-A"], self.path)
        if not git(["diff", "--cached", "--name-only"], self.path):
            return git(["rev-parse", "HEAD"], self.path)
        ident: list[str] = []
        if not git(["config", "user.email"], self.path, check=False):
            ident = [
                "-c",
                "user.name=EngineeringPulse factory",
                "-c",
                "user.email=factory@engineeringpulse.local",
            ]
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".txt", encoding="utf-8") as f:
            f.write(message)
        try:
            git([*ident, "commit", "-q", "-F", f.name], self.path)
        finally:
            Path(f.name).unlink(missing_ok=True)
        return git(["rev-parse", "HEAD"], self.path)

    def push(self) -> None:
        if not self.branch.startswith("factory/"):
            raise WorkspaceError("the factory only pushes factory/ branches")
        remote = get_settings().factory_git_remote
        # The branch belongs to the factory; a re-run replaces it.
        git(
            ["push", "--force", "-u", remote, f"HEAD:refs/heads/{self.branch}"],
            self.path,
            timeout=180,
        )

    # ------------------------------------------------------------------ path guard
    def _safe(self, rel: str, write: bool = False) -> Path:
        rel = rel.replace("\\", "/").strip()
        while rel.startswith("./"):
            rel = rel[2:]
        rel = "" if rel == "." else rel.lstrip("/")
        p = (self.path / rel).resolve()
        try:
            r = p.relative_to(self.path.resolve()).as_posix()
        except ValueError as exc:
            raise WorkspaceError("path must be inside the repository") from exc
        if any(b in r for b in BLOCKED):
            raise WorkspaceError(f"{r} is off limits for agents")
        if write and any(r.startswith(x) or r == x for x in READ_ONLY):
            raise WorkspaceError(f"{r} is read-only for agents (CI, repo rules, the factory)")
        return p

    # ------------------------------------------------------------------ tools
    def list_files(self, directory: str = ".", pattern: str = "*") -> list[str]:
        base = self._safe(directory)
        out = []
        for f in sorted(base.rglob(pattern)):
            parts = f.relative_to(self.path).parts
            if any(p in SKIP_DIRS for p in parts) or not f.is_file():
                continue
            out.append("/".join(parts))
            if len(out) >= 300:
                break
        return out

    def read_file(self, path: str, start_line: int = 1, max_lines: int = 400) -> str:
        lines = self._safe(path).read_text(encoding="utf-8").splitlines()
        chunk = lines[start_line - 1 : start_line - 1 + max_lines]
        more = len(lines) - (start_line - 1 + len(chunk))
        body = "\n".join(f"{i + start_line:4d}  {ln}" for i, ln in enumerate(chunk))
        return body + (f"\n… {more} more lines" if more > 0 else "")

    def search_code(self, pattern: str, directory: str = ".") -> list[str]:
        rx = re.compile(pattern, re.IGNORECASE)
        out: list[str] = []
        for rel in self.list_files(directory):
            if Path(rel).suffix not in TEXT or any(b in rel for b in BLOCKED):
                continue
            text = (self.path / rel).read_text(encoding="utf-8", errors="ignore")
            for n, line in enumerate(text.splitlines(), 1):
                if rx.search(line):
                    out.append(f"{rel}:{n}: {line.strip()[:160]}")
                    if len(out) >= 60:
                        return out
        return out

    def write_file(self, path: str, content: str) -> str:
        p = self._safe(path, write=True)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content if content.endswith("\n") else content + "\n", encoding="utf-8")
        return f"wrote {path} ({len(content.splitlines())} lines)"

    def edit_file(self, path: str, old_text: str, new_text: str) -> str:
        p = self._safe(path, write=True)
        src = p.read_text(encoding="utf-8")
        n = src.count(old_text)
        if n != 1:
            raise WorkspaceError(
                f"old_text must appear exactly once in {path}; found {n}. Read the file again "
                "and copy the exact text, with more surrounding lines."
            )
        p.write_text(src.replace(old_text, new_text), encoding="utf-8")
        return f"edited {path}"

    def _api(self) -> Path:
        return self.path / "apps" / "api"

    def _run(self, cmd: list[str], timeout: int) -> tuple[int, str]:
        r = subprocess.run(
            cmd,
            cwd=self._api(),
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            encoding="utf-8",
            errors="replace",
        )
        return r.returncode, (r.stdout + r.stderr).strip()

    def run_tests(self, keyword: str | None = None) -> dict[str, Any]:
        """pytest in the worktree's apps/api. Counts come from the JUnit report, not the model."""
        with self._tests_lock, tempfile.TemporaryDirectory() as tmp:
            junit = Path(tmp) / "junit.xml"
            cmd = [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "--no-header",
                "-p",
                "no:cacheprovider",
                f"--junitxml={junit}",
            ]
            if keyword:
                cmd += ["-k", keyword]
            try:
                code, out = self._run(cmd, 600)
            except subprocess.TimeoutExpired:
                return {
                    "exit_code": -1,
                    "passed": 0,
                    "failed": 0,
                    "errors": 1,
                    "summary": "pytest took longer than 600 s",
                    "output_tail": "",
                }
            counts = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
            failing: list[str] = []
            if junit.exists():
                root = ET.parse(junit).getroot()
                for suite in root.iter("testsuite"):
                    for k in counts:
                        counts[k] += int(suite.get(k, 0))
                for case in root.iter("testcase"):
                    if case.find("failure") is not None or case.find("error") is not None:
                        failing.append(f"{case.get('classname')}::{case.get('name')}")
            tail = out.splitlines()[-40:]
            failed = counts["failures"] + counts["errors"]
            passed = counts["tests"] - failed - counts["skipped"]
            summary = (
                f"{passed} passed, {counts['failures']} failed, {counts['errors']} errors"
                if junit.exists()
                else f"pytest exit code {code}"
            )
            return {
                "exit_code": code,
                "tests": counts["tests"],
                "passed": passed,
                "failed": counts["failures"],
                "errors": counts["errors"],
                "skipped": counts["skipped"],
                "failing": failing[:20],
                "summary": summary,
                "output_tail": "\n".join(tail),
            }

    def run_lint(self) -> dict[str, Any]:
        """Same checks as CI for the API: ruff (auto-fix and format first), then mypy."""
        py = sys.executable
        self._run([py, "-m", "ruff", "check", "--fix", "-q", "."], 180)
        self._run([py, "-m", "ruff", "format", "-q", "."], 180)
        rc1, out1 = self._run([py, "-m", "ruff", "check", "."], 180)
        rc2, out2 = self._run([py, "-m", "ruff", "format", "--check", "."], 180)
        try:
            rc3, out3 = self._run([py, "-m", "mypy", "app"], 600)
        except subprocess.TimeoutExpired:
            rc3, out3 = 1, "mypy took longer than 600 s"
        return {
            "ok": rc1 == 0 and rc2 == 0 and rc3 == 0,
            "ruff": "ok" if rc1 == 0 else out1[-3000:],
            "format": "ok" if rc2 == 0 else out2[-1500:],
            "mypy": "ok" if rc3 == 0 else out3[-3000:],
        }

    def tools(self, names: tuple[str, ...]) -> list[BaseTool]:
        """LangChain tools bound to this worktree, limited to the names given."""

        def as_text(v: Any) -> str:
            return v if isinstance(v, str) else json.dumps(v, indent=1)

        def wrap(fn: Any) -> Any:
            def call(**kw: Any) -> str:
                try:
                    return as_text(fn(**kw))
                except (WorkspaceError, OSError, re.error, UnicodeDecodeError) as exc:
                    return f"ERROR: {exc}"

            return call

        specs = {
            "list_files": (
                self.list_files,
                "List files under a directory of the repository (glob pattern).",
            ),
            "read_file": (
                self.read_file,
                "Read a file with line numbers, e.g. apps/api/app/routers/telehealth.py",
            ),
            "search_code": (self.search_code, "Regex search; returns 'path:line: text'."),
            "write_file": (
                self.write_file,
                "Create or overwrite a file with the full new content.",
            ),
            "edit_file": (
                self.edit_file,
                "Replace old_text (must appear exactly once) with new_text in a file.",
            ),
            "run_tests": (
                self.run_tests,
                "Run the API pytest suite in this branch; keyword = pytest -k filter.",
            ),
            "run_lint": (
                self.run_lint,
                "Auto-format, then run ruff and mypy on the API like CI does.",
            ),
        }
        out: list[BaseTool] = []
        for n in names:
            fn, desc = specs[n]
            out.append(
                StructuredTool.from_function(
                    func=wrap(fn), name=n, description=desc, args_schema=_schema(fn)
                )
            )
        return out


def _schema(fn: Any) -> Any:
    """A pydantic args model from the method signature (StructuredTool needs one for **kw)."""
    import inspect

    from pydantic import create_model

    fields: dict[str, Any] = {}
    for name, p in inspect.signature(fn).parameters.items():
        default = ... if p.default is inspect.Parameter.empty else p.default
        fields[name] = (p.annotation, default)
    return create_model(f"{fn.__name__}_args", **fields)
