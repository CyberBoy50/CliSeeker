"""Wrap an EXISTING local Python tool as an agent skill.

Introspection is offline and read-only:
1. If the tool is a ``.py`` file, its ``argparse`` calls are parsed
   from the AST (``add_argument`` / ``add_parser``) — no code is
   imported or executed.
2. As a fallback (or supplement), ``<tool> --help`` is run in a
   subprocess with a timeout and no shell, and its option lines
   are parsed with regexes.

The output is a skill manifest (JSON) plus a thin wrapper script
that forwards arguments to the original tool via
``subprocess.run`` (list form, never ``shell=True``). The wrapper
never imports the original tool's code.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from pathlib import Path

from .spec import risk_for_effects

OPTION_RE = re.compile(
    r"^\s*(?P<flags>(?:-[a-zA-Z],\s*)?--[a-z][a-z0-9_-]*"
    r"(?:\s+[A-Z_]+)?|-[a-zA-Z](?:\s+[A-Z_]+)?)\s{2,}(?P<help>.*)$"
)


def parse_help_text(text: str) -> dict:
    """Parse ``--help`` output into {command/option info}.

    Returns {"options": [{"name": "--output", "help": "..."}], "usage": str}.
    """
    options: list[dict] = []
    usage = ""
    for line in text.splitlines():
        if line.strip().lower().startswith("usage:"):
            usage = line.strip()
        m = OPTION_RE.match(line)
        if m:
            flags = m.group("flags").strip()
            # Keep the long flag when present, else the short one.
            long_flags = re.findall(r"--[a-z][a-z0-9_-]*", flags)
            name = long_flags[0] if long_flags else flags.split()[0]
            if name in ("--help", "-h"):
                continue
            options.append({"name": name, "help": m.group("help").strip()})
    return {"usage": usage, "options": options}


def introspect_python_file(path: str | Path) -> dict:
    """Parse argparse definitions from a Python file's AST.

    Returns {"commands": [...], "options": [...]}. Never executes
    or imports the file.
    """
    source = Path(path).read_text(encoding="utf-8")
    tree = ast.parse(source)
    commands: list[str] = []
    options: list[dict] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        attr = getattr(func, "attr", "")
        if attr == "add_parser":
            if node.args and isinstance(node.args[0], ast.Constant):
                commands.append(str(node.args[0].value))
        elif attr == "add_argument":
            names = [
                a.value for a in node.args
                if isinstance(a, ast.Constant) and isinstance(a.value, str)
            ]
            if not names:
                continue
            kwargs = {}
            for kw in node.keywords:
                if isinstance(kw.value, ast.Constant):
                    kwargs[kw.arg] = kw.value.value
            long_names = [n for n in names if n.startswith("--")]
            chosen = long_names[0] if long_names else names[0]
            opt: dict = {
                "name": chosen,
                "help": str(kwargs.get("help", "")),
                "type": "str",
                "required": bool(kwargs.get("required", False)),
            }
            if "default" in kwargs:
                opt["default"] = kwargs["default"]
            options.append(opt)
    # De-duplicate options by name, keeping the first.
    seen: set[str] = set()
    unique: list[dict] = []
    for opt in options:
        if opt["name"] not in seen:
            seen.add(opt["name"])
            unique.append(opt)
    return {"commands": commands, "options": unique}


def run_help(tool_path: str | Path, timeout: int = 10) -> str:
    """Run ``tool --help`` safely (list form, no shell) and return text."""
    tool_path = Path(tool_path)
    if not tool_path.exists():
        return f"--help failed: file not found: {tool_path}"
    cmd = [sys.executable, str(tool_path), "--help"] if tool_path.suffix == ".py" \
        else [str(tool_path), "--help"]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout
        )
        return proc.stdout + proc.stderr
    except (subprocess.TimeoutExpired, OSError) as exc:
        return f"--help failed: {exc}"


def build_wrapped_manifest(
    name: str,
    tool_path: str | Path,
    description: str = "",
    commands: list[str] | None = None,
    options: list[dict] | None = None,
    effects: list[str] | None = None,
) -> dict:
    """Build a skill manifest for a wrapped tool."""
    effects = effects or ["read"]
    wrapped_commands: list[dict] = []
    if commands:
        for c in commands:
            wrapped_commands.append(
                {
                    "name": c,
                    "description": "",
                    "effects": effects,
                    "risk": risk_for_effects(effects),
                    "args": options or [],
                }
            )
    else:
        wrapped_commands.append(
            {
                "name": "run",
                "description": f"Run {name} with its own arguments",
                "effects": effects,
                "risk": risk_for_effects(effects),
                "args": options or [],
            }
        )
    return {
        "skill_format_version": "1.0",
        "name": name,
        "description": description or f"Wrapped skill for {name}",
        "version": "1.0.0",
        "generated_by": "CliSeeker 1.0.0 wrap",
        "generated_from": f"wrapped local tool: {Path(tool_path).name}",
        "wrapped_tool": str(tool_path),
        "commands": wrapped_commands,
    }


def wrap_tool(
    tool_path: str | Path,
    out_dir: str | Path,
    name: str | None = None,
    effects: list[str] | None = None,
) -> dict[str, Path]:
    """Wrap ``tool_path``: introspect it, emit manifest + thin wrapper.

    Returns {"manifest": Path, "wrapper": Path, "skill": Path}.
    """
    tool_path = Path(tool_path)
    if not tool_path.exists():
        raise FileNotFoundError(f"tool not found: {tool_path}")
    name = name or tool_path.stem
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    commands: list[str] = []
    options: list[dict] = []
    description = ""
    if tool_path.suffix == ".py":
        try:
            ast_info = introspect_python_file(tool_path)
            commands = ast_info["commands"]
            options = ast_info["options"]
        except SyntaxError:
            commands, options = [], []
    help_text = run_help(tool_path)
    help_info = parse_help_text(help_text)
    if not options:
        options = [
            {"name": o["name"], "type": "str", "required": False,
             "help": o["help"]}
            for o in help_info["options"]
        ]
    # First non-empty line of --help is a reasonable description.
    for line in help_text.splitlines():
        if line.strip():
            description = line.strip()[:200]
            break

    manifest = build_wrapped_manifest(
        name, tool_path, description, commands, options, effects
    )
    manifest_path = out / f"{name}.skill.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n",
                             encoding="utf-8")

    wrapper_path = out / f"{name}-wrapper.py"
    wrapper_path.write_text(
        _render_thin_wrapper(name, tool_path, manifest), encoding="utf-8"
    )
    wrapper_path.chmod(0o755)

    skill_path = out / "SKILL.md"
    skill_path.write_text(_render_wrap_skill_md(name, manifest, tool_path),
                          encoding="utf-8")
    return {"manifest": manifest_path, "wrapper": wrapper_path,
            "skill": skill_path}


def _render_thin_wrapper(name: str, tool_path: Path, manifest: dict) -> str:
    tool_repr = repr(str(tool_path.resolve()))
    return f'''#!/usr/bin/env python3
"""Thin agent-callable wrapper for {name}.

Forwards arguments to the wrapped tool via subprocess (list form,
never shell=True). This wrapper adds no new capabilities: it only
makes the tool callable with a stable entry point and a
``--cliseeker-manifest`` flag that prints the skill manifest.
Generated by CliSeeker 1.0.0 wrap — original tool unchanged.
"""

import json
import subprocess
import sys

TOOL_PATH = {tool_repr}
MANIFEST = {json.dumps(manifest, indent=2)!r}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--cliseeker-manifest" in argv:
        print(json.dumps(json.loads(MANIFEST), indent=2))
        return 0
    cmd = [sys.executable, TOOL_PATH] + argv
    try:
        proc = subprocess.run(cmd, timeout=120)
    except subprocess.TimeoutExpired:
        print("error: wrapped tool timed out after 120s", file=sys.stderr)
        return 124
    except OSError as exc:
        print(f"error: could not run wrapped tool: {{exc}}", file=sys.stderr)
        return 1
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
'''


def _render_wrap_skill_md(name: str, manifest: dict, tool_path: Path) -> str:
    lines = [
        f"# {name} — wrapped agent skill",
        "",
        f"Wrapped local tool: `{tool_path}`",
        "",
        manifest.get("description", ""),
        "",
        "## Commands",
        "",
    ]
    for cmd in manifest["commands"]:
        lines.append(f"### `{cmd['name']}` — risk: {cmd['risk']}")
        lines.append("")
        lines.append(f"Effects: {', '.join(cmd['effects'])}")
        lines.append("")
        for a in cmd.get("args", []):
            lines.append(f"- `{a['name']}` ({a.get('type', 'str')}): {a.get('help', '')}")
        lines.append("")
    lines.append("## Safety")
    lines.append("")
    lines.append(
        "Run `cliseeker audit` on the wrapped tool and on this wrapper "
        "before letting an agent call it, and enforce the policy with "
        "`cliseeker check`."
    )
    lines.append("")
    return "\n".join(lines)
