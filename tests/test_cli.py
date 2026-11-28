"""End-to-end CLI tests (python -m cliseeker ...)."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO_TOOL = ROOT / "cliseeker" / "demo_tool.py"


def run_cli(*args):
    env = {"PYTHONPATH": str(ROOT), "PATH": "/usr/bin:/bin:/usr/local/bin"}
    return subprocess.run(
        [sys.executable, "-m", "cliseeker", *args],
        capture_output=True, text=True, env=env, cwd=str(ROOT))


class TestCli(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)

    def tearDown(self):
        self.td.cleanup()

    def test_version_flag(self):
        proc = run_cli("--version")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("1.0.0", proc.stdout)

    def test_no_args_exits_nonzero(self):
        proc = run_cli()
        self.assertNotEqual(proc.returncode, 0)

    def test_generate_end_to_end(self):
        out = self.dir / "gen"
        proc = run_cli("generate", str(ROOT / "examples" / "notes-tool.json"),
                       "--out", str(out))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue((out / "notes-tool.py").exists())
        self.assertTrue((out / "notes-tool.skill.json").exists())

    def test_generate_invalid_spec_fails(self):
        bad = self.dir / "bad.json"
        bad.write_text('{"name": "Bad"}', encoding="utf-8")
        proc = run_cli("generate", str(bad), "--out", str(self.dir / "o"))
        self.assertNotEqual(proc.returncode, 0)

    def test_generate_missing_spec_fails(self):
        proc = run_cli("generate", "/nonexistent.json",
                       "--out", str(self.dir / "o"))
        self.assertNotEqual(proc.returncode, 0)

    def test_wrap_end_to_end(self):
        out = self.dir / "wrapped"
        proc = run_cli("wrap", str(DEMO_TOOL), "--out", str(out))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue((out / "demo-seeker.skill.json").exists() or
                        (out / "demo_tool.skill.json").exists())

    def test_audit_end_to_end(self):
        out = self.dir / "gen"
        run_cli("generate", str(ROOT / "examples" / "notes-tool.json"),
                "--out", str(out))
        proc = run_cli("audit", str(out / "notes-tool.py"), "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertIn("risk", report)

    def test_audit_with_policy_out(self):
        out = self.dir / "gen"
        run_cli("generate", str(ROOT / "examples" / "notes-tool.json"),
                "--out", str(out))
        policy = self.dir / "policy.json"
        proc = run_cli("audit", str(out / "notes-tool.py"),
                       "--policy-out", str(policy))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(policy.exists())
        data = json.loads(policy.read_text(encoding="utf-8"))
        self.assertIn("deny_effects", data)

    def test_check_passes_after_audit(self):
        out = self.dir / "gen"
        run_cli("generate", str(ROOT / "examples" / "notes-tool.json"),
                "--out", str(out))
        policy = self.dir / "policy.json"
        run_cli("audit", str(out / "notes-tool.py"),
                "--policy-out", str(policy))
        proc = run_cli("check", str(out / "notes-tool.py"),
                       "--policy", str(policy))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)

    def test_check_fails_for_dangerous_tool(self):
        out = self.dir / "gen"
        run_cli("generate", str(ROOT / "examples" / "dangerous-tool.json"),
                "--out", str(out))
        policy = self.dir / "policy.json"
        run_cli("audit", str(out / "dangerous-tool.py"),
                "--policy-out", str(policy))
        proc = run_cli("check", str(out / "dangerous-tool.py"),
                       "--policy", str(policy))
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("FAIL", proc.stdout)

    def test_demo_end_to_end(self):
        out = self.dir / "demo"
        proc = run_cli("demo", "--out", str(out))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue((out / "generated" / "demo-notes.py").exists())
        self.assertTrue((out / "wrapped" / "demo-seeker.skill.json").exists())

    def test_check_missing_policy_fails(self):
        out = self.dir / "gen"
        run_cli("generate", str(ROOT / "examples" / "notes-tool.json"),
                "--out", str(out))
        proc = run_cli("check", str(out / "notes-tool.py"),
                       "--policy", str(self.dir / "nope.json"))
        self.assertNotEqual(proc.returncode, 0)


if __name__ == "__main__":
    unittest.main()
