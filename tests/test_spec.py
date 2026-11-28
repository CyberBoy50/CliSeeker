"""Tests for spec loading / validation."""

import json
import tempfile
import unittest
from pathlib import Path

from cliseeker.spec import SpecError, load_spec, risk_for_effects, validate_spec

GOOD = {
    "name": "notes-tool",
    "description": "Notes CLI",
    "version": "1.0.0",
    "commands": [
        {
            "name": "scan",
            "description": "Scan a folder",
            "effects": ["read"],
            "args": [
                {"name": "target", "type": "str", "required": True},
                {"name": "--quick", "type": "bool"},
            ],
        }
    ],
}


def spec(**overrides):
    import copy
    s = copy.deepcopy(GOOD)
    s.update(overrides)
    return s


class TestValidateSpec(unittest.TestCase):
    def test_valid_spec_has_no_errors(self):
        self.assertEqual(validate_spec(GOOD), [])

    def test_non_dict_is_invalid(self):
        self.assertTrue(validate_spec(["not", "a", "dict"]))

    def test_missing_commands_is_invalid(self):
        self.assertTrue(validate_spec({"name": "x"}))

    def test_empty_commands_is_invalid(self):
        self.assertTrue(validate_spec(spec(commands=[])))

    def test_bad_name_uppercase(self):
        self.assertTrue(validate_spec(spec(name="NotesTool")))

    def test_bad_name_starts_with_digit(self):
        self.assertTrue(validate_spec(spec(name="9tool")))

    def test_duplicate_command_names(self):
        bad = spec(commands=[GOOD["commands"][0], GOOD["commands"][0]])
        self.assertTrue(any("duplicates" in e for e in validate_spec(bad)))

    def test_unknown_effect_rejected(self):
        bad = spec(commands=[{**GOOD["commands"][0], "effects": ["teleport"]}])
        errors = validate_spec(bad)
        self.assertTrue(any("teleport" in e for e in errors))

    def test_unknown_arg_type_rejected(self):
        bad = spec(commands=[{**GOOD["commands"][0], "args": [
            {"name": "target", "type": "dict"}]}])
        self.assertTrue(validate_spec(bad))

    def test_required_flag_rejected(self):
        bad = spec(commands=[{**GOOD["commands"][0], "args": [
            {"name": "--quick", "type": "bool", "required": True}]}])
        self.assertTrue(validate_spec(bad))

    def test_required_with_default_rejected(self):
        bad = spec(commands=[{**GOOD["commands"][0], "args": [
            {"name": "target", "type": "str", "required": True, "default": "x"}]}])
        self.assertTrue(validate_spec(bad))

    def test_duplicate_arg_names(self):
        bad = spec(commands=[{**GOOD["commands"][0], "args": [
            {"name": "target", "type": "str"},
            {"name": "target", "type": "str"}]}])
        self.assertTrue(validate_spec(bad))

    def test_empty_choices_rejected(self):
        bad = spec(commands=[{**GOOD["commands"][0], "args": [
            {"name": "--fmt", "type": "str", "choices": []}]}])
        self.assertTrue(validate_spec(bad))


class TestLoadSpec(unittest.TestCase):
    def test_load_valid_file(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "s.json"
            p.write_text(json.dumps(GOOD), encoding="utf-8")
            loaded = load_spec(p)
            self.assertEqual(loaded["name"], "notes-tool")
            # Defaults are filled in.
            self.assertEqual(loaded["version"], "1.0.0")
            self.assertEqual(loaded["commands"][0]["args"][1]["type"], "bool")

    def test_load_missing_file_raises(self):
        with self.assertRaises(SpecError):
            load_spec("/nonexistent/spec.json")

    def test_load_bad_json_raises(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "s.json"
            p.write_text("{not json", encoding="utf-8")
            with self.assertRaises(SpecError):
                load_spec(p)

    def test_load_invalid_spec_raises(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "s.json"
            p.write_text(json.dumps({"name": "Bad Name"}), encoding="utf-8")
            with self.assertRaises(SpecError):
                load_spec(p)


class TestRisk(unittest.TestCase):
    def test_read_only_is_low(self):
        self.assertEqual(risk_for_effects(["read"]), "low")

    def test_write_is_medium(self):
        self.assertEqual(risk_for_effects(["read", "write"]), "medium")

    def test_network_is_medium(self):
        self.assertEqual(risk_for_effects(["network"]), "medium")

    def test_shell_is_high(self):
        self.assertEqual(risk_for_effects(["shell"]), "high")

    def test_delete_is_high(self):
        self.assertEqual(risk_for_effects(["delete"]), "high")


if __name__ == "__main__":
    unittest.main()
