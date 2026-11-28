"""Command-line interface for CliSeeker.

Subcommands:
    generate <spec.json> --out DIR   generate a harness from a spec
    wrap <tool.py> --out DIR         wrap an existing tool as a skill
    audit <wrapper.py|manifest>      audit + optional --policy-out
    check <wrapper.py> --policy P    validate a wrapper vs a policy
    demo --out DIR                   build the bundled demo end-to-end
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .audit import audit_file, build_policy
from .check import check_wrapper
from .generator import generate_harness
from .spec import SpecError, load_spec
from .wrap import wrap_tool


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cliseeker",
        description=(
            "CliSeeker — generate agent-native CLI harnesses from specs, "
            "wrap existing tools as skills, and audit them against policy."
        ),
    )
    parser.add_argument("--version", action="version",
                        version=f"cliseeker {__version__}")
    sub = parser.add_subparsers(dest="subcommand", metavar="COMMAND")
    sub.required = True

    p_gen = sub.add_parser("generate", help="Generate a harness from a spec JSON file")
    p_gen.add_argument("spec", help="Path to the spec JSON file")
    p_gen.add_argument("--out", required=True, help="Output directory")
    p_gen.add_argument("--json", action="store_true", help="Print result as JSON")

    p_wrap = sub.add_parser("wrap", help="Wrap an existing local tool as a skill")
    p_wrap.add_argument("tool", help="Path to the existing tool (.py file or executable)")
    p_wrap.add_argument("--out", required=True, help="Output directory")
    p_wrap.add_argument("--name", help="Skill name (default: tool filename)")
    p_wrap.add_argument("--effect", action="append", default=[],
                        choices=["read", "write", "network", "shell", "delete", "execute"],
                        help="Declared effect (repeatable; default: read)")
    p_wrap.add_argument("--json", action="store_true", help="Print result as JSON")

    p_audit = sub.add_parser("audit", help="Audit a wrapper or manifest")
    p_audit.add_argument("target", help="Wrapper .py file or .skill.json manifest")
    p_audit.add_argument("--policy-out", help="Also write a policy file here")
    p_audit.add_argument("--json", action="store_true", help="Print report as JSON")

    p_check = sub.add_parser("check", help="Validate a wrapper against a policy file")
    p_check.add_argument("wrapper", help="Wrapper .py file or manifest to check")
    p_check.add_argument("--policy", required=True, help="Policy JSON file")
    p_check.add_argument("--command", help="Also check one named command against the allowlist")
    p_check.add_argument("--json", action="store_true", help="Print result as JSON")

    p_demo = sub.add_parser("demo", help="Build the bundled demo end-to-end")
    p_demo.add_argument("--out", required=True, help="Output directory")

    return parser


def _emit(data: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, indent=2))
    else:
        for key, value in data.items():
            if key in ("report", "policy"):
                continue
            print(f"{key}: {value}")


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.subcommand == "generate":
            try:
                spec = load_spec(args.spec)
            except SpecError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 1
            files = generate_harness(spec, args.out)
            result = {
                "status": "ok",
                "tool": spec["name"],
                "commands": [c["name"] for c in spec["commands"]],
                "out": str(Path(args.out).resolve()),
                "wrapper": str(files["wrapper"]),
                "manifest": str(files["manifest"]),
                "skill": str(files["skill"]),
            }
            _emit(result, args.json)
            if not args.json:
                print(f"Generated harness for '{spec['name']}' in {args.out}")
            return 0

        if args.subcommand == "wrap":
            effects = args.effect or ["read"]
            files = wrap_tool(args.tool, args.out, name=args.name, effects=effects)
            result = {
                "status": "ok",
                "tool": Path(args.tool).stem,
                "out": str(Path(args.out).resolve()),
                "wrapper": str(files["wrapper"]),
                "manifest": str(files["manifest"]),
                "skill": str(files["skill"]),
            }
            _emit(result, args.json)
            if not args.json:
                print(f"Wrapped '{args.tool}' -> {args.out}")
            return 0

        if args.subcommand == "audit":
            report = audit_file(args.target)
            if args.policy_out:
                policy = build_policy(report)
                Path(args.policy_out).write_text(
                    json.dumps(policy, indent=2) + "\n", encoding="utf-8"
                )
                print(f"Policy written to {args.policy_out}")
            if args.json:
                print(json.dumps(report, indent=2))
            else:
                print(f"tool: {report.get('tool', '')}")
                print(f"risk: {report['risk']}")
                print(f"categories: {', '.join(report['categories']) or 'none'}")
                print(f"actions: {', '.join(report.get('actions', {})) or 'none'}")
                print(f"findings: {sum(report['counts'].values())} "
                      f"(high={report['counts']['high']}, "
                      f"medium={report['counts']['medium']}, "
                      f"low={report['counts']['low']})")
                for f in report["findings"]:
                    print(f"  [{f['severity']}] line {f['line']}: {f['description']}")
            return 0

        if args.subcommand == "check":
            result = check_wrapper(args.wrapper, args.policy, command=args.command)
            if args.json:
                print(json.dumps(result, indent=2))
            else:
                print(f"check: {'PASS' if result['passed'] else 'FAIL'} "
                      f"(risk: {result['risk']})")
                for v in result["violations"]:
                    print(f"  violation: {v}")
            return 0 if result["passed"] else 1

        if args.subcommand == "demo":
            out = Path(args.out)
            demo_spec = {
                "name": "demo-notes",
                "description": "Demo notes harness generated by CliSeeker",
                "version": "1.0.0",
                "commands": [
                    {
                        "name": "scan",
                        "description": "Scan a folder for notes",
                        "effects": ["read"],
                        "args": [
                            {"name": "target", "type": "str", "required": True,
                             "help": "Folder to scan"},
                            {"name": "--quick", "type": "bool", "required": False,
                             "help": "Skip detailed counts"},
                        ],
                    },
                    {
                        "name": "export",
                        "description": "Export notes to a file",
                        "effects": ["read", "write"],
                        "args": [
                            {"name": "--output", "type": "str", "required": False,
                             "default": "notes.json", "help": "Output file"},
                        ],
                    },
                ],
            }
            gen_dir = out / "generated"
            files = generate_harness(demo_spec, gen_dir)
            demo_tool = Path(__file__).parent / "demo_tool.py"
            wrapped = wrap_tool(demo_tool, out / "wrapped", name="demo-seeker")
            print(f"Demo generated harness: {gen_dir}")
            print(f"  wrapper: {files['wrapper']}")
            print(f"  manifest: {files['manifest']}")
            print(f"Demo wrapped tool: {out / 'wrapped'}")
            print(f"  wrapper: {wrapped['wrapper']}")
            print(f"  manifest: {wrapped['manifest']}")
            print("Next: cliseeker audit <wrapper> --policy-out policy.json")
            return 0

    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 2


def entry() -> None:
    """Console-script entry point (exits with main()'s code)."""
    sys.exit(main())


if __name__ == "__main__":
    sys.exit(main())
