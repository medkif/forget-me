#!/usr/bin/env python3
"""PreToolUse hook for Bash: block commands that touch real mail data or the network.

Claude Code pipes the tool call as JSON on stdin. If the command matches a rule,
this prints a "deny" decision and Claude Code refuses to run it. Otherwise it
prints nothing and the normal permission checks apply.

The Read deny rules in settings.json only cover the Read tool. This hook covers
shell commands such as `cat export.mbox` or `curl ...`, which those rules miss.
"""
import json
import re
import sys

# Characters that can sit right before a path in a shell command.
_START = r"(?:^|(?<=[\s'\"=:(<>|;&`]))"

RULES = [
    # Mail exports and anything derived from them (mirrors .gitignore).
    (re.compile(r"[^\s'\"]*\.mbox\b", re.I), "mail export (.mbox)"),
    (re.compile(r"[^\s'\"]*\.zip\b", re.I), "archive (.zip), possibly a Takeout export"),
    (re.compile(r"[^\s'\"]*\.csv\b", re.I), "CSV output, possibly results"),
    (re.compile(_START + r"(?:\./)?takeout[^\s'\"]*", re.I), "Takeout folder"),
    (re.compile(_START + r"(?:\./)?data/"), "data/ folder (triage state)"),
    (re.compile(_START + r"(?:\./)?results[^\s'\"/]*"), "results file"),
    (re.compile(r"triage[^\s'\"/]*\.json\b"), "triage state file"),
    # Network access. The project must stay local.
    (re.compile(r"(?:^|[\s;&|(`])(?:curl|wget|nc|ncat|telnet|ftp|scp|sftp|rsync)\b"), "network tool"),
    (re.compile(r"(?:^|[\s;&|(`])(?:pip3?|python3? -m pip)\s+install\b"), "pip install (no new dependencies)"),
]


def main():
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    if payload.get("tool_name") != "Bash":
        return 0
    command = (payload.get("tool_input") or {}).get("command") or ""

    for pattern, label in RULES:
        match = pattern.search(command)
        if match:
            reason = (
                "Blocked by the Forget Me privacy hook: the command touches a %s "
                "(matched %r). Real mail and triage data must not be read, copied or "
                "sent, and the project must stay offline. If this is intended, ask "
                "the user to run it themselves." % (label, match.group(0).strip())
            )
            json.dump(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": reason,
                    }
                },
                sys.stdout,
            )
            return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
