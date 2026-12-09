#!/usr/bin/env python3
"""PreToolUse hook: block Bash commands that publish, buy or raise budgets.
Exit code 2 blocks the command and shows the reason to Claude."""
import json, re, sys

data = json.load(sys.stdin)
cmd = (data.get("tool_input") or {}).get("command", "")

BLOCK = [
    (r"\bpublish\b", "publiceren mag alleen Jim"),
    (r"--public\b|privacyStatus[\"'=: ]+public", "publieke upload mag alleen Jim"),
    (r"--approve\b|(topic|script|video)_approved|INSERT\s+INTO\s+approvals", "goedkeuren mag alleen Jim"),
    (r"\b(purchase|subscribe|upgrade|checkout)\b", "aankopen mag alleen Jim"),
    (r"BUDGET_(LIMIT|CAP)\s*=", "budget aanpassen mag alleen Jim"),
]
for pattern, reason in BLOCK:
    if re.search(pattern, cmd, re.IGNORECASE):
        print(f"Geblokkeerd door POLICIES.md: {reason}. Vraag Jim om akkoord.", file=sys.stderr)
        sys.exit(2)
sys.exit(0)
