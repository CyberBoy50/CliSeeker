"""Tests for harness generation (generate command core)."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cliseeker.generator import build_manifest, generate_harness  # noqa: E402
from cliseeker.spec import load_spec  # noqa: E402

SPEC = {
    "name": "notes-tool",
    "description": "Notes CLI",
    "version": "1.2.0",
    "commands": [
        {
            "name": "scan",
            "description": "Scan a folder",
            "effects": ["read"],
            "args": [
                {"name": "target", "type": "str", "required": True, "help": "Folder"},
                {"name": "--quick", "type": "bool", "help": "Quick mode"},
                {"name": "--depth", "type": "int", "default": 2, "help": "Depth"},
            ],
        },
        {
            "name": "export",
            "description": "Export notes",
            "effects": ["read", "write"],
            "args": [
                {"name": "--output", "type": "str", "default": "notes.json"},
                {"name": "--format", "type": "str", "choices": ["json", "md"]},
            ],
        },
    ],
}


class TestGenerate(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.out = Path(self.td.name) / "out"

    def tearDown(self):
        self.td.cleanup()

    def test_generate_creates_four_files(self):
        files = generate_harness(SPEC, self.out)
        self.assertEqual(set(files), {"wrapper", "manifest", "skill", "readme"})
        for path in files.values():
            self.assertTrue(path.exists(), f"missing {path}")

    def test_wrapper_is_executable(self):
        files = generate_harness(SPEC, self.out)
        self.assertTrue(files["wrapper"].stat().st_mode & 0o111)

    def test_manifest_contents(self):
        manifest = build_manifest(SPEC)
        self.assertEqual(manifest["name"], "notes-tool")
        self.assertEqual(manifest["version"], "1.2.0")
        self.assertEqual(len(manifest["commands"]), 2)
        scan = manifest["commands"][0]
        self.assertEqual(scan["risk"], "low")
        self.assertEqual(manifest["commands"][1]["risk"], "medium")
        self.assertIn("CliSeeker", manifest["generated_by"])

    def test_manifest_file_is_valid_json(self):
        files = generate_harness(SPEC, self.out)
        data = json.loads(files["manifest"].read_text(encoding="utf-8"))
        self.assertEqual(data["name"], "notes-tool")

    def test_skill_md_lists_commands(self):
        files = generate_harness(SPEC, self.out)
        text = files["skill"].read_text(encoding="utf-8")
        self.assertIn("scan", text)
        self.assertIn("export", text)
        self.assertIn("risk", text)

    def test_generated_wrapper_help_exits_zero(self):
        files = generate_harness(SPEC, self.out)
        proc = subprocess.run([sys.executable, str(files["wrapper"]), "--help"],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("scan", proc.stdout)

    def test_generated_wrapper_scan_json(self):
        files = generate_harness(SPEC, self.out)
        proc = subprocess.run(
            [sys.executable, str(files["wrapper"]), "scan", "somefolder",
             "--quick", "--json"],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0)
        data = json.loads(proc.stdout)
        self.assertEqual(data["command"], "scan")
        self.assertEqual(data["args"]["target"], "somefolder")
        self.assertTrue(data["args"]["quick"])
        self.assertEqual(data["effects"], ["read"])
        self.assertEqual(data["status"], "ok")

    def test_generated_wrapper_human_output(self):
        files = generate_harness(SPEC, self.out)
        proc = subprocess.run(
            [sys.executable, str(files["wrapper"]), "export",
             "--output", "out.json"],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("export", proc.stdout)
        self.assertIn("out.json", proc.stdout)

    def test_generated_wrapper_default_applied(self):
        files = generate_harness(SPEC, self.out)
        proc = subprocess.run(
            [sys.executable, str(files["wrapper"]), "scan", "f", "--json"],
            capture_output=True, text=True)
        data = json.loads(proc.stdout)
        self.assertEqual(data["args"]["depth"], 2)

    def test_generated_wrapper_rejects_bad_choice(self):
        files = generate_harness(SPEC, self.out)
        proc = subprocess.run(
            [sys.executable, str(files["wrapper"]), "export", "--format", "xml"],
            capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)

    def test_generated_wrapper_requires_positional(self):
        files = generate_harness(SPEC, self.out)
        proc = subprocess.run(
            [sys.executable, str(files["wrapper"]), "scan", "--json"],
            capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)

    def test_generated_wrapper_version_flag(self):
        files = generate_harness(SPEC, self.out)
        proc = subprocess.run(
            [sys.executable, str(files["wrapper"]), "--version"],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("1.2.0", proc.stdout)

    def test_generate_from_example_spec_file(self):
        root = Path(__file__).resolve().parents[1]
        spec = load_spec(root / "examples" / "notes-tool.json")
        files = generate_harness(spec, self.out)
        self.assertTrue(files["wrapper"].exists())

    def test_wrapper_marks_itself_a_stub(self):
        files = generate_harness(SPEC, self.out)
        text = files["wrapper"].read_text(encoding="utf-8")
        self.assertIn("Stub", text)
        self.assertIn("COMMAND_EFFECTS", text)


if __name__ == "__main__":
    unittest.main()
