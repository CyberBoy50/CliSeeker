"""Generate a CLI harness (wrapper + skill manifest + SKILL.md) from a spec.

The generated wrapper is an honest scaffold: it parses arguments
with argparse, validates them, and reports — as structured JSON —
exactly what it was asked to do, with the command's declared
effects. It does NOT pretend to drive the real application: the
handler bodies are clearly marked stubs for the tool author to
fill in with real calls. That is the documented difference from
CLI-Anything, which reverse-engineers real desktop apps through
its 7-phase pipeline; CliSeeker generates wrappers from specs.
"""

from __future__ import annotations

import json
from pathlib import Path

from .spec import risk_for_effects

GENERATOR = "CliSeeker 1.0.0"


def generate_harness(spec: dict, out_dir: str | Path) -> dict[str, Path]:
    """Generate wrapper, manifest and SKILL.md into ``out_dir``.

    Returns a dict of role -> path for the files written.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    name = spec["name"]

    wrapper_path = out / f"{name}.py"
    wrapper_path.write_text(_render_wrapper(spec), encoding="utf-8")
    wrapper_path.chmod(0o755)

    manifest = build_manifest(spec)
    manifest_path = out / f"{name}.skill.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )

    skill_path = out / "SKILL.md"
    skill_path.write_text(_render_skill_md(spec, manifest), encoding="utf-8")

    readme_path = out / "README.md"
    readme_path.write_text(_render_harness_readme(spec), encoding="utf-8")

    return {
        "wrapper": wrapper_path,
        "manifest": manifest_path,
        "skill": skill_path,
        "readme": readme_path,
    }


def build_manifest(spec: dict) -> dict:
    """Build the machine-readable skill manifest for a spec."""
    commands = []
    for cmd in spec["commands"]:
        commands.append(
            {
                "name": cmd["name"],
                "description": cmd.get("description", ""),
                "effects": list(cmd.get("effects", ["read"])),
                "risk": risk_for_effects(cmd.get("effects", ["read"])),
                "args": [
                    {
                        "name": a["name"],
                        "type": a.get("type", "str"),
                        "required": bool(a.get("required", False)),
                        **({"default": a["default"]} if "default" in a else {}),
                        **({"choices": a["choices"]} if "choices" in a else {}),
                        "help": a.get("help", ""),
                    }
                    for a in cmd.get("args", [])
                ],
            }
        )
    return {
        "skill_format_version": "1.0",
        "name": spec["name"],
        "description": spec.get("description", ""),
        "version": spec.get("version", "1.0.0"),
        "generated_by": GENERATOR,
        "generated_from": "spec (not reverse-engineered from a GUI app)",
        "commands": commands,
    }


def _py_literal(value: object) -> str:
    """Render a small Python literal (str/int/float/bool/list) safely."""
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(_py_literal(v) for v in value) + "]"
    return json.dumps(str(value))


def _render_wrapper(spec: dict) -> str:
    name = spec["name"]
    desc = spec.get("description", "").replace('"""', '"')
    version = spec.get("version", "1.0.0")

    # Build the per-command parser setup code.
    setup_lines: list[str] = []
    handler_lines: list[str] = []
    for cmd in spec["commands"]:
        cname = cmd["name"]
        cdesc = cmd.get("description", "").replace('"', '\\"')
        setup_lines.append(f'    p_{cname} = sub.add_parser("{cname}", help="{cdesc}")')
        setup_lines.append(f'    p_{cname}.set_defaults(command="{cname}")')
        # --json / --dry-run must also work AFTER the subcommand.
        setup_lines.append(
            f'    p_{cname}.add_argument("--json", action="store_true", '
            'default=argparse.SUPPRESS, '
            'help="Emit machine-readable JSON output")'
        )
        setup_lines.append(
            f'    p_{cname}.add_argument("--dry-run", action="store_true", '
            'default=argparse.SUPPRESS, '
            'help="Validate arguments and report, without acting")'
        )
        for arg in cmd.get("args", []):
            aname = arg["name"]
            atype = arg.get("type", "str")
            ahelp = arg.get("help", "").replace('"', '\\"')
            kwargs: list[str] = [f'help="{ahelp}"']
            if arg.get("choices"):
                kwargs.append(f"choices={_py_literal(arg['choices'])}")
            if atype == "bool":
                # Boolean flags are store_true; no value is consumed.
                kwargs.append("action=\"store_true\"")
            elif atype == "int":
                kwargs.append("type=int")
            elif atype == "float":
                kwargs.append("type=float")
            elif atype == "path":
                kwargs.append("type=str")
            # else str: default argparse type
            if "default" in arg and atype != "bool":
                kwargs.append(f"default={_py_literal(arg['default'])}")
            if arg.get("required") and aname.startswith("-"):
                kwargs.append("required=True")
            # Positional args are required by argparse by default, so
            # required=True is never emitted for them (argparse rejects it).
            if aname.startswith("-"):
                setup_lines.append(
                    f'    p_{cname}.add_argument("{aname}", {", ".join(kwargs)})'
                )
            else:
                setup_lines.append(
                    f'    p_{cname}.add_argument("{aname}", {", ".join(kwargs)})'
                )
        effects = _py_literal(cmd.get("effects", ["read"]))
        handler_lines.append(
            f'    "{cname}": {effects},'
        )

    setup = "\n".join(setup_lines)
    handlers = "\n".join(handler_lines)

    return f'''#!/usr/bin/env python3
"""Generated CLI harness for {name} — generated by {GENERATOR}.

HONEST SCAFFOLD: argument parsing, validation and structured
(JSON) reporting are real. Each command handler below is a STUB:
it reports what it was asked to do and its declared effects, but
it does NOT drive the real application. Fill in the handler in
``run_command`` with the real implementation, keep the JSON
output shape, and re-run ``cliseeker audit`` afterwards.
"""

import argparse
import json
import sys

TOOL_NAME = "{name}"
TOOL_VERSION = "{version}"
TOOL_DESCRIPTION = """{desc}"""

# command name -> declared effects (from the spec)
COMMAND_EFFECTS = {{
{handlers}
}}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=TOOL_NAME, description=TOOL_DESCRIPTION
    )
    parser.add_argument("--version", action="version",
                        version=f"%(prog)s {{TOOL_VERSION}}")
    parser.add_argument("--json", action="store_true",
                        help="Emit machine-readable JSON output")
    parser.add_argument("--dry-run", action="store_true",
                        help="Validate arguments and report, without acting")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")
    sub.required = True
{setup}
    return parser


def run_command(args: argparse.Namespace) -> dict:
    """Stub handler: report the invocation as structured data."""
    invoked = {{k: v for k, v in vars(args).items()
                if k not in ("json", "dry_run", "command")}}
    return {{
        "tool": TOOL_NAME,
        "version": TOOL_VERSION,
        "command": args.command,
        "args": invoked,
        "effects": COMMAND_EFFECTS.get(args.command, ["read"]),
        "dry_run": bool(args.dry_run),
        "executed": False,
        "status": "ok",
        "note": ("Stub harness: arguments validated, no real action taken. "
                 "Implement run_command() for this command to perform "
                 "the real work, then re-audit."),
    }}


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    result = run_command(args)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"[{{TOOL_NAME}}] command: {{result['command']}}")
        for key, value in result["args"].items():
            print(f"  {{key}}: {{value}}")
        print(f"  effects: {{', '.join(result['effects'])}}")
        print(f"  status: {{result['status']}} (stub — not executed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
'''


def _render_skill_md(spec: dict, manifest: dict) -> str:
    lines = [
        f"# {spec['name']} — agent skill",
        "",
        spec.get("description", ""),
        "",
        f"Version: {spec.get('version', '1.0.0')} | Generated by {GENERATOR}",
        "",
        "## Commands",
        "",
    ]
    for cmd in manifest["commands"]:
        lines.append(f"### `{cmd['name']}` — risk: {cmd['risk']}")
        lines.append("")
        if cmd["description"]:
            lines.append(cmd["description"])
            lines.append("")
        lines.append(f"Effects: {', '.join(cmd['effects'])}")
        lines.append("")
        if cmd["args"]:
            lines.append("| Argument | Type | Required | Help |")
            lines.append("|---|---|---|---|")
            for a in cmd["args"]:
                default = f" (default: `{a['default']}`)" if "default" in a else ""
                lines.append(
                    f"| `{a['name']}` | {a['type']} | "
                    f"{'yes' if a['required'] else 'no'} | "
                    f"{a['help']}{default} |"
                )
            lines.append("")
        else:
            lines.append("No arguments.")
            lines.append("")
        lines.append(f"Example: `{spec['name']} {cmd['name']} --help`")
        lines.append("")
    lines.append("## Safety")
    lines.append("")
    lines.append(
        "This harness was generated from a spec, not reverse-engineered "
        "from a GUI application. Before letting an agent run it, run "
        "`cliseeker audit` on the wrapper and `cliseeker check` against "
        "your policy file."
    )
    lines.append("")
    return "\n".join(lines)


def _render_harness_readme(spec: dict) -> str:
    cmds = ", ".join(f"`{c['name']}`" for c in spec["commands"])
    return (
        f"# {spec['name']} (generated harness)\n\n"
        f"{spec.get('description', '')}\n\n"
        f"Generated by {GENERATOR} from a JSON spec. "
        "This is a scaffold harness: argument parsing and JSON "
        "reporting are real; command handlers are stubs to fill in.\n\n"
        "## Commands\n\n"
        f"{cmds}\n\n"
        "## Run\n\n"
        f"```bash\npython3 {spec['name']}.py --help\n"
        f"python3 {spec['name']}.py <command> --help\n"
        f"python3 {spec['name']}.py <command> --json [args...]\n```\n\n"
        "## Audit\n\n"
        "```bash\n"
        f"cliseeker audit {spec['name']}.py\n"
        f"cliseeker audit {spec['name']}.py --policy-out policy.json\n"
        f"cliseeker check {spec['name']}.py --policy policy.json\n"
        "```\n"
    )
