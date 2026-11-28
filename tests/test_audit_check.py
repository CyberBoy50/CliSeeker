"""Tests for audit and check (permission / policy layer)."""

import json
import tempfile
import unittest
from pathlib import Path

from cliseeker.audit import audit_file, audit_source, build_policy
from cliseeker.check import check_wrapper, load_policy
from cliseeker.generator import generate_harness

SAFE_SPEC = {
    "name": "safe-tool",
    "description": "Safe",
    "version": "1.0.0",
    "commands": [
        {"name": "scan", "description": "", "effects": ["read"], "args": []},
        {"name": "export", "description": "", "effects": ["read", "write"], "args": []},
    ],
}

DANGEROUS_SOURCE = '''
import os, subprocess, socket
os.system("rm -rf /")
subprocess.run(["ls"])
eval("1+1")
open("x.txt", "w").write("hi")
'''

CLEAN_SOURCE = '''
import json
def main():
    print(json.dumps({"ok": True}))
'''


class TestAuditSource(unittest.TestCase):
    def test_clean_source_is_low_risk(self):
        report = audit_source(CLEAN_SOURCE, "clean")
        self.assertEqual(report["risk"], "low")
        self.assertEqual(report["counts"]["high"], 0)

    def test_os_system_flagged_high_shell(self):
        report = audit_source('os.system("id")\n', "t")
        self.assertEqual(report["counts"]["high"], 1)
        self.assertIn("shell", report["categories"])
        self.assertEqual(report["risk"], "high")

    def test_eval_flagged(self):
        report = audit_source('eval("x")\n', "t")
        self.assertTrue(any(f["category"] == "code-exec" for f in report["findings"]))

    def test_network_flagged_medium(self):
        report = audit_source('import socket\ns = socket.socket()\n', "t")
        self.assertIn("network", report["categories"])
        self.assertEqual(report["risk"], "medium")

    def test_write_flagged_medium(self):
        report = audit_source('open("a.txt", "w")\n', "t")
        self.assertIn("write", report["categories"])

    def test_dangerous_source_multiple_findings(self):
        report = audit_source(DANGEROUS_SOURCE, "t")
        self.assertGreaterEqual(len(report["findings"]), 4)
        self.assertEqual(report["risk"], "high")

    def test_findings_carry_line_numbers(self):
        report = audit_source('x = 1\nos.system("id")\n', "t")
        self.assertEqual(report["findings"][0]["line"], 2)


class TestAuditFile(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)

    def tearDown(self):
        self.td.cleanup()

    def test_audit_generated_wrapper(self):
        files = generate_harness(SAFE_SPEC, self.dir / "gen")
        report = audit_file(files["wrapper"])
        self.assertEqual(report["actions"]["scan"], ["read"])
        self.assertEqual(report["actions"]["export"], ["read", "write"])
        # Generated stub is read/write only in declarations; source has
        # no shell/delete/network patterns.
        self.assertNotIn("shell", report["categories"])
        self.assertNotIn("delete", report["categories"])

    def test_audit_manifest_json(self):
        files = generate_harness(SAFE_SPEC, self.dir / "gen")
        report = audit_file(files["manifest"])
        self.assertEqual(report["tool"], "safe-tool")
        self.assertIn("write", report["categories"])

    def test_audit_missing_file_raises(self):
        with self.assertRaises(FileNotFoundError):
            audit_file("/nonexistent/x.py")

    def test_build_policy_denies_shell_by_default(self):
        report = audit_source(DANGEROUS_SOURCE, "t")
        policy = build_policy(report)
        self.assertIn("shell", policy["deny_effects"])
        self.assertIn("delete", policy["deny_effects"])
        self.assertIn("shell", policy["deny_categories"])

    def test_build_policy_allowlist_matches_actions(self):
        files = generate_harness(SAFE_SPEC, self.dir / "gen")
        report = audit_file(files["wrapper"])
        policy = build_policy(report)
        self.assertEqual(policy["allow_commands"], ["export", "scan"])
        self.assertIn("read", policy["allow_effects"])
        self.assertEqual(policy["max_risk"], "medium")


class TestCheck(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)
        self.files = generate_harness(SAFE_SPEC, self.dir / "gen")
        self.report = audit_file(self.files["wrapper"])
        self.policy_path = self.dir / "policy.json"
        self.policy_path.write_text(
            json.dumps(build_policy(self.report)) + "\n", encoding="utf-8")

    def tearDown(self):
        self.td.cleanup()

    def test_safe_wrapper_passes_its_own_policy(self):
        result = check_wrapper(self.files["wrapper"], self.policy_path)
        self.assertTrue(result["passed"])
        self.assertEqual(result["violations"], [])

    def test_unknown_command_fails(self):
        result = check_wrapper(self.files["wrapper"], self.policy_path,
                               command="nuke")
        self.assertFalse(result["passed"])
        self.assertTrue(any("nuke" in v for v in result["violations"]))

    def test_allowed_command_passes(self):
        result = check_wrapper(self.files["wrapper"], self.policy_path,
                               command="scan")
        self.assertTrue(result["passed"])

    def test_denied_effect_fails(self):
        policy = build_policy(self.report)
        policy["deny_effects"] = ["write"]
        p = self.dir / "p2.json"
        p.write_text(json.dumps(policy), encoding="utf-8")
        result = check_wrapper(self.files["wrapper"], p)
        self.assertFalse(result["passed"])
        self.assertTrue(any("write" in v for v in result["violations"]))

    def test_risk_ceiling_fails(self):
        policy = build_policy(self.report)
        policy["max_risk"] = "low"
        p = self.dir / "p3.json"
        p.write_text(json.dumps(policy), encoding="utf-8")
        # The generated wrapper declares a write effect -> medium risk
        # in the manifest sense; source audit itself is low, so check
        # the ceiling logic directly with a dangerous wrapper instead.
        dangerous = self.dir / "bad.py"
        dangerous.write_text(DANGEROUS_SOURCE, encoding="utf-8")
        bad_policy = build_policy(audit_file(dangerous))
        bad_policy["max_risk"] = "low"
        p4 = self.dir / "p4.json"
        p4.write_text(json.dumps(bad_policy), encoding="utf-8")
        result = check_wrapper(dangerous, p4)
        self.assertFalse(result["passed"])
        self.assertTrue(any("max_risk" in v for v in result["violations"]))

    def test_dangerous_wrapper_fails_own_policy(self):
        dangerous = self.dir / "bad.py"
        dangerous.write_text(DANGEROUS_SOURCE, encoding="utf-8")
        report = audit_file(dangerous)
        p = self.dir / "pbad.json"
        p.write_text(json.dumps(build_policy(report)), encoding="utf-8")
        result = check_wrapper(dangerous, p)
        self.assertFalse(result["passed"])

    def test_load_policy_bad_json_raises(self):
        bad = self.dir / "bad.json"
        bad.write_text("{nope", encoding="utf-8")
        with self.assertRaises(ValueError):
            load_policy(bad)

    def test_check_missing_policy_raises(self):
        with self.assertRaises(FileNotFoundError):
            check_wrapper(self.files["wrapper"], "/nonexistent/policy.json")


if __name__ == "__main__":
    unittest.main()
