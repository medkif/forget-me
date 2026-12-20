# CLAUDE.md

The project rules live in [AGENTS.md](AGENTS.md), so every coding agent reads the same file. Claude Code loads it through the import below. Edit `AGENTS.md`, not this file, when a rule changes.

@AGENTS.md

## Claude Code specifics
- Shared Claude Code settings are in `.claude/settings.json` and are committed. Personal overrides go in `.claude/settings.local.json`, which is gitignored.
- `.claude/worktrees/` holds per-session git worktrees and is gitignored.
- `.claude/hooks/privacy_guard.py` is a PreToolUse hook on Bash. It refuses shell commands that touch mail exports or triage data (`.mbox`, `.zip`, `.csv`, `takeout*`, `data/`, `results*`, `triage*.json`), network tools (`curl`, `wget` and similar) and `pip install`. If it blocks something you really need, ask the user to run that command.
