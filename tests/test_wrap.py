"""Tests for wrap: AST introspection, --help parsing, thin wrapper."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cliseeker.wrap import (  # noqa: E402
    build_wrapped_manifest,
    introspect_python_file,
    parse_help_text,
    run_help,
    wrap_tool,
)

ROOT = Path(__file__).resolve().parents[1]
DEMO_TOOL = ROOT / "cliseeker" / "demo_tool.py"


class TestParseHelp(unittest.TestCase):
    def test_parses_long_options(self):
        text = (
            "usage: demo [--help]\n\n"
            "options:\n"
            "  -h, --help            show help\n"
            "  --output FILE         output file\n"
            "  --quick               quick mode\n"
        )
        info = parse_help_text(text)
        names = [o["name"] for o in info["options"]]
        self.assertIn("--output", names)
        self.assertIn("--quick", names)
        self.assertNotIn("--help", names)

    def test_parses_usage_line(self):
        info = parse_help_text("usage: foo bar\n")
        self.assertIn("foo", info["usage"])

    def test_empty_help(self):
        info = parse_help_text("")
        self.assertEqual(info["options"], [])


class TestIntrospect(unittest.TestCase):
    def test_demo_tool_commands_found(self):
        info = introspect_python_file(DEMO_TOOL)
        self.assertIn("scan", info["commands"])
        self.assertIn("info", info["commands"])

    def test_demo_tool_options_found(self):
        info = introspect_python_file(DEMO_TOOL)
        names = [o["name"] for o in info["options"]]
        self.assertIn("--quick", names)
        self.assertIn("--output", names)

    def test_no_duplicate_options(self):
        info = introspect_python_file(DEMO_TOOL)
        names = [o["name"] for o in info["options"]]
        self.assertEqual(len(names), len(set(names)))

    def test_syntax_error_file_does_not_crash_wrap(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad.py"
            bad.write_text("def broken(:\n", encoding="utf-8")
            out = Path(td) / "out"
            files = wrap_tool(bad, out, name="bad")
            self.assertTrue(files["manifest"].exists())


class TestRunHelp(unittest.TestCase):
    def test_demo_tool_help_runs(self):
        text = run_help(DEMO_TOOL)
        self.assertIn("scan", text)

    def test_missing_tool_help_returns_message(self):
        text = run_help("/nonexistent/tool.py")
        self.assertIn("failed", text.lower())


class TestWrapTool(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.out = Path(self.td.name) / "wrapped"

    def tearDown(self):
        self.td.cleanup()

    def test_wrap_creates_files(self):
        files = wrap_tool(DEMO_TOOL, self.out, name="demo-seeker")
        self.assertTrue(files["manifest"].exists())
        self.assertTrue(files["wrapper"].exists())
        self.assertTrue(files["skill"].exists())

    def test_wrap_manifest_lists_scan_command(self):
        files = wrap_tool(DEMO_TOOL, self.out, name="demo-seeker")
        manifest = json.loads(files["manifest"].read_text(encoding="utf-8"))
        names = [c["name"] for c in manifest["commands"]]
        self.assertIn("scan", names)
        self.assertEqual(manifest["wrapped_tool"], str(DEMO_TOOL))

    def test_wrap_missing_tool_raises(self):
        with self.assertRaises(FileNotFoundError):
            wrap_tool("/nonexistent/tool.py", self.out)

    def test_thin_wrapper_forwards_to_demo_tool(self):
        files = wrap_tool(DEMO_TOOL, self.out, name="demo-seeker")
        # Create a folder with one .py file to scan.
        target = Path(self.td.name) / "code"
        target.mkdir()
        (target / "a.py").write_text("# TODO fix\nprint(1)\n", encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(files["wrapper"]), "scan", str(target)],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0)
        data = json.loads(proc.stdout)
        self.assertEqual(data["files_found"], 1)
        self.assertEqual(data["findings"][0]["todos"], 1)

    def test_thin_wrapper_manifest_flag(self):
        files = wrap_tool(DEMO_TOOL, self.out, name="demo-seeker")
        proc = subprocess.run(
            [sys.executable, str(files["wrapper"]), "--cliseeker-manifest"],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0)
        data = json.loads(proc.stdout)
        self.assertEqual(data["name"], "demo-seeker")


class TestBuildWrappedManifest(unittest.TestCase):
    def test_no_commands_becomes_run(self):
        m = build_wrapped_manifest("x", "/tmp/x.py", commands=[], options=[])
        self.assertEqual(m["commands"][0]["name"], "run")

    def test_effects_set_risk(self):
        m = build_wrapped_manifest("x", "/tmp/x.py", commands=["scan"],
                                   effects=["network"])
        self.assertEqual(m["commands"][0]["risk"], "medium")


if __name__ == "__main__":
    unittest.main()
