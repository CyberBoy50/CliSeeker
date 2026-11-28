"""Permission / audit layer for generated wrappers.

Static analysis only — nothing is executed. The auditor scans a
wrapper's source for dangerous capability patterns, lists every
action (command) the wrapper declares, and produces an
allowlist/denylist policy file.

Risk model:
- high:   shell execution, code execution (eval/exec), deletion
- medium: network access, file writes, subprocess use
- low:    file reads, environment reads
"""

from __future__ import annotations

import json
import re
from pathlib import Path

# (regex, category, severity, human-readable description)
PATTERNS: list[tuple[str, str, str, str]] = [
    (r"\bos\.system\s*\(", "shell", "high", "os.system() — shell execution"),
    (r"\bsubprocess\.(run|Popen|call|check_output|check_call)\s*\(",
     "shell", "high", "subprocess call — spawns a process"),
    (r"\beval\s*\(", "code-exec", "high", "eval() — executes code from data"),
    (r"\bexec\s*\(", "code-exec", "high", "exec() — executes code from data"),
    (r"__import__\s*\(", "code-exec", "high", "__import__() — dynamic import"),
    (r"\bcompile\s*\(", "code-exec", "medium", "compile() — dynamic code"),
    (r"\bshutil\.rmtree\s*\(", "delete", "high", "shutil.rmtree() — deletes a tree"),
    (r"\bos\.remove\s*\(|\bos\.unlink\s*\(", "delete", "high",
     "os.remove/unlink() — deletes a file"),
    (r"\bpathlib\.Path\s*\([^)]*\)\s*\.\s*unlink\s*\(", "delete", "high",
     "Path.unlink() — deletes a file"),
    (r"\bsocket\s*\.", "network", "medium", "socket use — network access"),
    (r"\burllib\.request|urllib\.parse|http\.client", "network", "medium",
     "urllib/http.client — network access"),
    (r"\brequests\.(get|post|put|delete|head|request)\s*\(", "network", "medium",
     "requests.*() — network access"),
    (r"\bopen\s*\([^)]*['\"][wa]", "write", "medium",
     "open(..., 'w'/'a') — writes a file"),
    (r"\.write_text\s*\(|\.write_bytes\s*\(", "write", "medium",
     "Path.write_*() — writes a file"),
    (r"\bos\.environ\s*\[", "env", "low", "os.environ read — environment access"),
    (r"\bopen\s*\(", "read", "low", "open() — file access"),
    (r"\binput\s*\(", "input", "low", "input() — reads from stdin"),
]

# Which declared effects map to which audit categories.
EFFECT_CATEGORIES = {
    "read": {"read"},
    "write": {"write"},
    "network": {"network"},
    "shell": {"shell"},
    "delete": {"delete"},
    "execute": {"shell", "code-exec"},
}

# Deny-by-default: these categories are never allowed unless the
# policy explicitly allows them.
DENY_BY_DEFAULT = ["shell", "code-exec", "delete"]


def audit_source(source: str, tool_name: str = "") -> dict:
    """Audit Python source text. Returns a report dict."""
    findings: list[dict] = []
    for lineno, line in enumerate(source.splitlines(), start=1):
        for pattern, category, severity, desc in PATTERNS:
            if re.search(pattern, line):
                findings.append(
                    {
                        "line": lineno,
                        "category": category,
                        "severity": severity,
                        "pattern": pattern,
                        "description": desc,
                        "code": line.strip()[:120],
                    }
                )
    # De-duplicate identical (line, pattern) hits.
    seen: set[tuple[int, str]] = set()
    deduped: list[dict] = []
    for f in findings:
        key = (f["line"], f["pattern"])
        if key not in seen:
            seen.add(key)
            deduped.append(f)
    counts = {"high": 0, "medium": 0, "low": 0}
    for f in deduped:
        counts[f["severity"]] += 1
    if counts["high"]:
        overall = "high"
    elif counts["medium"]:
        overall = "medium"
    else:
        overall = "low"
    categories = sorted({f["category"] for f in deduped})
    return {
        "tool": tool_name,
        "findings": deduped,
        "counts": counts,
        "categories": categories,
        "risk": overall,
    }


def audit_file(path: str | Path) -> dict:
    """Audit a wrapper (.py) or a skill manifest (.json).

    For a .py file: static source scan + declared COMMAND_EFFECTS
    (if present). For a .json manifest: declared commands/effects.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"file not found: {path}")
    if path.suffix == ".json":
        manifest = json.loads(path.read_text(encoding="utf-8"))
        return _audit_manifest(manifest)
    source = path.read_text(encoding="utf-8")
    report = audit_source(source, tool_name=path.stem)
    report["actions"] = _actions_from_source(source)
    report["declared_effects"] = sorted(
        {e for effs in report["actions"].values() for e in effs}
    )
    return report


def _actions_from_source(source: str) -> dict[str, list[str]]:
    """Extract COMMAND_EFFECTS = {"cmd": [...]} from generated source."""
    actions: dict[str, list[str]] = {}
    match = re.search(r"COMMAND_EFFECTS\s*=\s*\{(.*?)\n\}", source, re.S)
    if match:
        body = match.group(1)
        for m in re.finditer(r"""["']([^"']+)["']\s*:\s*\[([^\]]*)\]""", body):
            effects = re.findall(r"""["']([^"']+)["']""", m.group(2))
            actions[m.group(1)] = effects
    return actions


def _audit_manifest(manifest: dict) -> dict:
    actions: dict[str, list[str]] = {}
    categories: set[str] = set()
    for cmd in manifest.get("commands", []):
        effects = list(cmd.get("effects", ["read"]))
        actions[cmd["name"]] = effects
        for eff in effects:
            categories |= EFFECT_CATEGORIES.get(eff, set())
    risk = "low"
    if categories & {"shell", "code-exec", "delete"}:
        risk = "high"
    elif categories & {"network", "write"}:
        risk = "medium"
    return {
        "tool": manifest.get("name", ""),
        "findings": [
            {
                "line": 0,
                "category": cat,
                "severity": "high"
                if cat in ("shell", "code-exec", "delete")
                else "medium"
                if cat in ("network", "write")
                else "low",
                "pattern": f"declared effect -> {cat}",
                "description": f"Command declares an effect in category '{cat}'",
                "code": "",
            }
            for cat in sorted(categories)
        ],
        "counts": {
            "high": sum(1 for c in categories if c in ("shell", "code-exec", "delete")),
            "medium": sum(1 for c in categories if c in ("network", "write")),
            "low": sum(1 for c in categories if c in ("read", "env", "input")),
        },
        "categories": sorted(categories),
        "risk": risk,
        "actions": actions,
        "declared_effects": sorted({e for v in actions.values() for e in v}),
    }


def build_policy(report: dict, allow_effects: list[str] | None = None) -> dict:
    """Build an allowlist/denylist policy from an audit report.

    Deny-by-default for shell / code-exec / delete. Everything the
    audit actually found in a denied category is listed explicitly
    so ``check`` can name the violation.
    """
    allow_effects = allow_effects or []
    deny_effects = [
        e for e in ("shell", "delete", "execute")
        if e not in allow_effects
    ]
    deny_categories = [
        c for c in DENY_BY_DEFAULT if c not in
        {cat for eff in allow_effects for cat in EFFECT_CATEGORIES.get(eff, set())}
    ]
    # Categories actually observed that fall in a denied category.
    deny_patterns = sorted(
        {f["pattern"] for f in report.get("findings", [])
         if f["category"] in deny_categories}
    )
    return {
        "policy_format_version": "1.0",
        "tool": report.get("tool", ""),
        "allow_commands": sorted(report.get("actions", {}).keys()),
        "allow_effects": sorted(
            {e for v in report.get("actions", {}).values() for e in v}
            - set(deny_effects)
        ),
        "deny_effects": deny_effects,
        "deny_categories": deny_categories,
        "deny_patterns": deny_patterns,
        "max_risk": "medium",
        "generated_by": "CliSeeker 1.0.0 audit",
    }
