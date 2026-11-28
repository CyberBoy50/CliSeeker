# CliSeeker

**An agent-native CLI harness generator — Python, stdlib only, offline.**

CliSeeker generates CLI harnesses from simple JSON specs, wraps
existing local Python tools as agent skills, and audits / policy-checks
the wrappers it produces — so an AI agent can call a tool safely,
with a machine-readable manifest of what the tool can do and a
policy that says what it may not do.

## What it does

| Command | What it does |
|---|---|
| `cliseeker generate <spec.json> --out DIR` | From a JSON spec, generate a working `argparse` CLI wrapper, a skill manifest (`*.skill.json`), a `SKILL.md`, and a harness README. |
| `cliseeker wrap <tool.py> --out DIR` | Wrap an existing local Python tool as a skill: introspect its `argparse` definitions (AST, never executed) and `--help` output, emit a skill manifest + a thin agent-callable wrapper that forwards args via `subprocess` (list form, never `shell=True`). |
| `cliseeker audit <wrapper.py\|manifest>` | Static audit: list every action the wrapper can perform, flag dangerous ones (shell, code execution, deletion, network, file writes), report a risk tier. `--policy-out policy.json` writes an allowlist/denylist policy. |
| `cliseeker check <wrapper.py> --policy policy.json` | Validate a wrapper against a policy before it runs. Exit 0 = PASS, 1 = FAIL with named violations. |
| `cliseeker demo --out DIR` | Build the bundled demo end-to-end (a generated harness + a wrapped demo tool). |

## Install

Requires Python 3.9+. No third-party dependencies.

```bash
git clone https://github.com/CyberBoy50/CliSeeker
cd CliSeeker
pip install -e .
# or, without installing:
python3 -m cliseeker --help
```

## Usage

### 1. Generate a harness from a spec

Write a spec (`examples/notes-tool.json`):

```json
{
  "name": "notes-tool",
  "description": "Example: an offline notes CLI",
  "version": "1.0.0",
  "commands": [
    {
      "name": "scan",
      "description": "Scan a folder for notes",
      "effects": ["read"],
      "args": [
        {"name": "target", "type": "str", "required": true,
         "help": "Folder to scan"},
        {"name": "--quick", "type": "bool", "help": "Skip detailed counts"}
      ]
    },
    {
      "name": "export",
      "description": "Export notes to a file",
      "effects": ["read", "write"],
      "args": [
        {"name": "--output", "type": "str", "default": "notes.json"}
      ]
    }
  ]
}
```

```bash
cliseeker generate examples/notes-tool.json --out ./notes-harness
./notes-harness/notes-tool.py scan myfolder --json
./notes-harness/notes-tool.py export --output notes.json
```

Effects use a closed vocabulary — `read`, `write`, `network`,
`shell`, `delete`, `execute` — so audit and check can reason
about them. Unknown effects are rejected at spec-validation time.
Arg types: `str`, `int`, `float`, `bool`, `path`.

### 2. Wrap an existing tool as a skill

```bash
# Wrap the bundled read-only demo scanner (stands in for a *Seeker tool)
cliseeker wrap cliseeker/demo_tool.py --out ./wrapped-demo
./wrapped-demo/demo-seeker-wrapper.py scan ./some-folder
./wrapped-demo/demo-seeker-wrapper.py --cliseeker-manifest
```

`wrap` never imports the original tool's code. For `.py` files it
parses `argparse` calls from the AST; it also runs `<tool> --help`
in a subprocess (no shell, 10 s timeout) and parses the option lines.
The emitted wrapper only forwards arguments to the original tool.

### 3. Audit and enforce a policy

```bash
cliseeker audit ./notes-harness/notes-tool.py --policy-out policy.json
cliseeker check ./notes-harness/notes-tool.py --policy policy.json
# check: PASS (risk: low)

# A tool that declares shell + delete effects fails its own policy:
cliseeker generate examples/dangerous-tool.json --out ./danger
cliseeker audit ./danger/dangerous-tool.py --policy-out danger-policy.json
cliseeker check ./danger/dangerous-tool.py --policy danger-policy.json
# check: FAIL (risk: low)
#   violation: command 'clean' uses denied effect 'shell'
#   violation: command 'clean' uses denied effect 'delete'
```

Policies deny `shell`, `code-exec` and `delete` by default, cap
overall risk at `medium`, and allowlist exactly the commands the
audit found. Edit the policy JSON to allow an effect explicitly —
`check` then enforces your edited policy, not the default.

### 4. Demo

```bash
cliseeker demo --out ./demo
```

## Honest scope — read this first

- **CliSeeker generates wrappers from specs.** It does **not**
  reverse-engineer GUI applications. The generated wrapper is an
  honest scaffold: argument parsing, validation and structured
  (JSON) reporting are real; each command handler is a clearly
  marked stub that reports what it was asked to do and its
  declared effects, but does not drive a real application. Fill
  in `run_command()` with the real implementation, keep the JSON
  output shape, and re-run `cliseeker audit` afterwards.
- `wrap` introspects a tool's *declared* interface (`argparse` /
  `--help`). It cannot discover behaviour the tool does not declare.
- `audit` is static analysis. It finds known dangerous patterns in
  source and declared effects in manifests; it cannot prove a tool
  is safe, and it does not execute anything.
- Only scan / test systems you own or have written permission to test.

## Tests

```bash
python3 -m unittest discover -s tests
# 84 tests, all passing (stdlib unittest, no extra dependencies)
```

## Project layout

```
cliseeker/
  cliseeker/
    __init__.py     public API + version
    __main__.py     python -m cliseeker
    cli.py          subcommands: generate / wrap / audit / check / demo
    spec.py         spec loading, validation, risk tiers
    generator.py    wrapper + manifest + SKILL.md generation
    wrap.py         AST + --help introspection, thin wrapper
    audit.py        static audit, policy generation
    check.py        wrapper-vs-policy validation
    demo_tool.py    built-in read-only demo scanner (wrap demo only)
  examples/
    notes-tool.json      read/write notes CLI spec
    seeker-scan.json     read-only scanner-style spec
    dangerous-tool.json  shell+delete spec (audit/check test)
  tests/            84 unittest tests
  pyproject.toml
  README.md
  LICENSE           Apache License 2.0
```

## Original concept — credit

CliSeeker is original code, written from the concept of
**[HKUDS/CLI-Anything](https://github.com/HKUDS/CLI-Anything)** —
*"CLI-Anything: Making ALL Software Agent-Native"* (Apache License
2.0), by the HKUDS team. CLI-Anything is a fully automated 7-phase
pipeline that generates a CLI harness for desktop software such as
Blender, FreeCAD, GIMP, QGIS, Obsidian, LibreOffice, Audacity and
Godot. CliSeeker takes the *idea* — make software agent-native with
a generated CLI + skill manifest + safety layer — and implements a
smaller, spec-driven, stdlib-only version of it. No code was copied
from CLI-Anything.

## License

Apache License 2.0 — see [LICENSE](LICENSE).

Copyright 2026 CyberBoy50 (Jahanzaib Yousaf).
