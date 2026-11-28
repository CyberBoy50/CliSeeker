"""Spec loading and validation for CliSeeker.

A spec is a plain JSON document describing one app/tool:

    {
      "name": "noteseeker",
      "description": "Offline meeting-notes CLI",
      "version": "1.0.0",
      "commands": [
        {
          "name": "scan",
          "description": "Scan a folder for notes",
          "effects": ["read"],
          "args": [
            {"name": "target", "type": "str", "required": true,
             "help": "Folder to scan"},
            {"name": "--output", "type": "str", "required": false,
             "default": "notes.json", "help": "Where to write results"}
          ]
        }
      ]
    }

Effects are a closed vocabulary so audit/check can reason about
them. Anything outside the vocabulary is rejected, not guessed.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ALLOWED_EFFECTS = {"read", "write", "network", "shell", "delete", "execute"}
ALLOWED_ARG_TYPES = {"str", "int", "float", "bool", "path"}

_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]*$")
_CMD_RE = re.compile(r"^[a-z][a-z0-9_-]*$")
_ARG_RE = re.compile(r"^(--?[a-z][a-z0-9_-]*|[a-z][a-z0-9_]*)$")


class SpecError(ValueError):
    """Raised when a spec file is unreadable or fails validation."""


def load_spec(path: str | Path) -> dict:
    """Load a spec JSON file and return the validated spec dict."""
    path = Path(path)
    if not path.exists():
        raise SpecError(f"spec file not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SpecError(f"spec file is not valid JSON: {exc}") from exc
    errors = validate_spec(data)
    if errors:
        raise SpecError("invalid spec:\n- " + "\n- ".join(errors))
    return _normalise(data)


def validate_spec(data: object) -> list[str]:
    """Return a list of validation errors (empty list = valid)."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["spec must be a JSON object"]
    name = data.get("name")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        errors.append(
            "name must be a lowercase slug (letters, digits, '-' or '_', "
            "starting with a letter), e.g. 'mytool'"
        )
    if "description" in data and not isinstance(data["description"], str):
        errors.append("description must be a string")
    if "version" in data and not isinstance(data["version"], str):
        errors.append("version must be a string")
    commands = data.get("commands")
    if not isinstance(commands, list) or not commands:
        errors.append("commands must be a non-empty list")
        return errors
    seen: set[str] = set()
    for i, cmd in enumerate(commands):
        where = f"commands[{i}]"
        if not isinstance(cmd, dict):
            errors.append(f"{where} must be an object")
            continue
        cname = cmd.get("name")
        if not isinstance(cname, str) or not _CMD_RE.match(cname):
            errors.append(f"{where}.name must be a lowercase slug")
            continue
        if cname in seen:
            errors.append(f"{where}.name duplicates command '{cname}'")
        seen.add(cname)
        if "description" in cmd and not isinstance(cmd["description"], str):
            errors.append(f"{where}.description must be a string")
        effects = cmd.get("effects", ["read"])
        if not isinstance(effects, list) or not effects:
            errors.append(f"{where}.effects must be a non-empty list")
        else:
            for eff in effects:
                if eff not in ALLOWED_EFFECTS:
                    errors.append(
                        f"{where}.effects has unknown effect '{eff}' "
                        f"(allowed: {sorted(ALLOWED_EFFECTS)})"
                    )
        args = cmd.get("args", [])
        if not isinstance(args, list):
            errors.append(f"{where}.args must be a list")
            continue
        arg_names: set[str] = set()
        for j, arg in enumerate(args):
            awhere = f"{where}.args[{j}]"
            if not isinstance(arg, dict):
                errors.append(f"{awhere} must be an object")
                continue
            aname = arg.get("name")
            if not isinstance(aname, str) or not _ARG_RE.match(aname):
                errors.append(
                    f"{awhere}.name must be a positional name or a "
                    "flag like '--output'"
                )
                continue
            if aname in arg_names:
                errors.append(f"{awhere}.name duplicates argument '{aname}'")
            arg_names.add(aname)
            atype = arg.get("type", "str")
            if atype not in ALLOWED_ARG_TYPES:
                errors.append(
                    f"{awhere}.type must be one of "
                    f"{sorted(ALLOWED_ARG_TYPES)}, got '{atype}'"
                )
            if "required" in arg and not isinstance(arg["required"], bool):
                errors.append(f"{awhere}.required must be true/false")
            if "choices" in arg:
                if not isinstance(arg["choices"], list) or not arg["choices"]:
                    errors.append(f"{awhere}.choices must be a non-empty list")
            if "default" in arg and "required" in arg and arg["required"]:
                errors.append(
                    f"{awhere} cannot have both required=true and a default"
                )
            if aname.startswith("-") and arg.get("required"):
                errors.append(
                    f"{awhere}: optional flags (starting with '-') cannot "
                    "be required; make it positional or drop required"
                )
    return errors


def _normalise(data: dict) -> dict:
    """Fill defaults so downstream code never has to guess."""
    out = dict(data)
    out.setdefault("description", "")
    out.setdefault("version", "1.0.0")
    commands = []
    for cmd in out["commands"]:
        c = dict(cmd)
        c.setdefault("description", "")
        c.setdefault("effects", ["read"])
        c.setdefault("args", [])
        args = []
        for arg in c["args"]:
            a = dict(arg)
            a.setdefault("type", "str")
            a.setdefault("required", False)
            a.setdefault("help", "")
            args.append(a)
        c["args"] = args
        commands.append(c)
    out["commands"] = commands
    return out


def risk_for_effects(effects: list[str]) -> str:
    """Risk tier for a command from its declared effects."""
    eff = set(effects)
    if eff & {"shell", "delete", "execute"}:
        return "high"
    if eff & {"network", "write"}:
        return "medium"
    return "low"
