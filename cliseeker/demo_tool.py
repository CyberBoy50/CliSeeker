"""Built-in demo tool for CliSeeker's ``wrap`` command.

A tiny, read-only, offline "seeker"-style scanner used ONLY as a
wrap demo — it stands in for one of Cyber's *Seeker scanners
conceptually, without importing any of their code. It scans a
folder for ``.py`` files and reports simple, deterministic
findings (file count, lines, TODO markers). No network, no
writes, no shell.
"""

import argparse
import json
import sys
from pathlib import Path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="demo-seeker",
        description="Demo seeker: scan a folder for Python files (read-only).",
    )
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")
    sub.required = True
    p_scan = sub.add_parser("scan", help="Scan a folder for Python files")
    p_scan.add_argument("target", help="Folder to scan")
    p_scan.add_argument("--quick", action="store_true",
                        help="Only count files, skip line counts")
    p_scan.add_argument("--output", default="",
                        help="Optional output path (demo: printed, not written)")
    p_info = sub.add_parser("info", help="Show demo tool info")
    p_info.add_argument("--json", action="store_true",
                        help="Emit JSON output")
    return parser


def cmd_scan(args) -> dict:
    target = Path(args.target)
    if not target.is_dir():
        return {"status": "error", "error": f"not a folder: {args.target}"}
    files = sorted(target.rglob("*.py"))
    findings = []
    for f in files:
        text = f.read_text(encoding="utf-8", errors="ignore")
        findings.append({
            "file": str(f),
            "lines": None if args.quick else len(text.splitlines()),
            "todos": text.count("TODO"),
        })
    return {
        "status": "ok",
        "command": "scan",
        "target": str(target),
        "files_found": len(files),
        "findings": findings,
    }


def cmd_info(args) -> dict:
    return {
        "status": "ok",
        "command": "info",
        "tool": "demo-seeker",
        "version": "1.0.0",
        "effects": ["read"],
        "note": "Read-only demo scanner for CliSeeker wrap examples.",
    }


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "scan":
        result = cmd_scan(args)
    else:
        result = cmd_info(args)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
