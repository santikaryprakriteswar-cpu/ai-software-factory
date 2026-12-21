# EngineeringPulse — Claude Code

The shared rules for every coding agent (layout, commands, engineering rules, data and
safety, Jira, definition of done) live in AGENTS.md so Claude Code and Codex follow the
same ones:

@AGENTS.md

## Claude Code only
- Skills: `.claude/skills/` (run as `/fix-bug HVM-1418`, `/implement-ticket DP-3`, ...).
  Codex copies of the two delivery skills live in `.agents/skills/`; keep them in step.
- Subagents: `.claude/agents/` (code-reviewer, security-auditor, sre-oncall, test-engineer).
- Hooks (`.claude/settings.json`): protect secrets and lockfiles before edits, format after
  edits, record which skill ran for the Business Value screen.
- MCP: `.mcp.json` (devpulse, atlassian, github). On Windows the devpulse command is
  `apps/api/.venv/Scripts/python.exe`.
