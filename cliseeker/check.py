"""Validate a wrapper against a policy file before it runs.

``check`` re-audits the wrapper and compares the result with the
policy: denied effects / categories / patterns, commands outside
the allowlist, and overall risk above the policy's ``max_risk``.

Exit semantics (for the CLI): pass -> 0, fail -> 1.
"""

from __future__ import annotations

import json
from pathlib import Path

from .audit import audit_file

RISK_ORDER = {"low": 0, "medium": 1, "high": 2}


def load_policy(path: str | Path) -> dict:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"policy file not found: {path}")
    try:
        policy = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"policy file is not valid JSON: {exc}") from exc
    if not isinstance(policy, dict):
        raise ValueError("policy file must be a JSON object")
    return policy


def check_wrapper(
    wrapper_path: str | Path,
    policy_path: str | Path,
    command: str | None = None,
) -> dict:
    """Check ``wrapper_path`` against ``policy_path``.

    Returns {"passed": bool, "violations": [...], "report": {...},
    "policy": {...}}.
    """
    policy = load_policy(policy_path)
    report = audit_file(wrapper_path)
    violations: list[str] = []

    # 1. Command allowlist (only when a command is named, or when
    #    the wrapper declares actions outside the allowlist).
    allowed = set(policy.get("allow_commands", []))
    if allowed:
        if command is not None and command not in allowed:
            violations.append(
                f"command '{command}' is not in the policy allowlist"
            )
        for action in report.get("actions", {}):
            if action not in allowed:
                violations.append(
                    f"wrapper declares command '{action}' which is not "
                    "in the policy allowlist"
                )

    # 2. Denied effects.
    deny_effects = set(policy.get("deny_effects", []))
    for action, effects in report.get("actions", {}).items():
        for eff in effects:
            if eff in deny_effects:
                violations.append(
                    f"command '{action}' uses denied effect '{eff}'"
                )

    # 3. Denied categories / patterns found in source.
    deny_categories = set(policy.get("deny_categories", []))
    deny_patterns = set(policy.get("deny_patterns", []))
    for finding in report.get("findings", []):
        if finding["category"] in deny_categories:
            violations.append(
                f"line {finding['line']}: {finding['description']} "
                f"(category '{finding['category']}' is denied)"
            )
        if finding["pattern"] in deny_patterns:
            violations.append(
                f"line {finding['line']}: denied pattern "
                f"'{finding['pattern']}' — {finding['description']}"
            )

    # 4. Overall risk ceiling.
    max_risk = policy.get("max_risk")
    if max_risk in RISK_ORDER:
        if RISK_ORDER[report["risk"]] > RISK_ORDER[max_risk]:
            violations.append(
                f"wrapper risk '{report['risk']}' exceeds policy "
                f"max_risk '{max_risk}'"
            )

    # De-duplicate while keeping order.
    seen: set[str] = set()
    unique: list[str] = []
    for v in violations:
        if v not in seen:
            seen.add(v)
            unique.append(v)

    return {
        "passed": not unique,
        "violations": unique,
        "wrapper": str(wrapper_path),
        "policy": str(policy_path),
        "risk": report["risk"],
        "report": report,
    }
