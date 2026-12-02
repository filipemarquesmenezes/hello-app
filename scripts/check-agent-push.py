#!/usr/bin/env python3
"""Codex PreToolUse guard for shell Git pushes; never executes the command."""
import json
import re
import shlex
import sys


def denial(command):
    # Shell quoting and backslash-newlines can split the spelling of "push".
    normalized = command.replace("\\\n", "")
    try:
        words = shlex.split(normalized)
    except ValueError:
        return "Cannot safely inspect this push command."
    if not (re.search(r"\b(push|send-pack)\b", normalized)
            or any(word in ("push", "send-pack") for word in words)):
        return None
    # Require a standalone, literal push so shell expansion cannot hide its target.
    if any(char in normalized for char in "\n;|&`$<>()"):
        return "Run pushes as a standalone command with literal branch names."
    # Mentioning a push in text or searching documentation does not execute it.
    if words and words[0] in ("echo", "printf", "cat", "rg"):
        return None
    if "send-pack" in words:
        return "Use git push with an explicit feature-branch destination."
    if "push" not in words:
        return "Use a standalone git push; wrapped push commands are blocked."
    index = words.index("push")
    if index != 1 or words[0] not in ("git", "/usr/bin/git", "/opt/homebrew/bin/git"):
        return "Use a standalone git push with an explicit feature-branch destination."
    arguments = words[2:]
    if arguments in (["--help"], ["-h"]):
        return None
    positional = []
    options_done = False
    for argument in arguments:
        if argument == "--" and not options_done:
            options_done = True
        elif argument.startswith("-") and not options_done:
            if argument not in ("-u", "--set-upstream", "-f", "--force", "--force-with-lease",
                                "-n", "--dry-run", "--delete", "-d", "--verbose", "-v"):
                return "Use explicit refspecs; broad pushes and unrecognized options are blocked."
        else:
            positional.append(argument)
    if len(positional) < 2:
        return "Specify the remote and feature branch explicitly; implicit push destinations are blocked."
    for refspec in positional[1:]:
        destination = refspec.lstrip("+").rsplit(":", 1)[-1]
        if destination in ("main", "refs/heads/main"):
            return "Direct pushes to main are blocked. Push a feature branch and open a pull request."
        if (not destination or destination in ("HEAD", "@")
                or any(char in destination for char in "*?[]~^{}")
                or destination.startswith("-")):
            return "Use a literal feature-branch destination."
    return None


def main():
    event = json.load(sys.stdin)
    arguments = event.get("tool_input", {})
    command = arguments.get("command", arguments.get("cmd", ""))
    reason = denial(command)
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }}))


if __name__ == "__main__":
    main()
