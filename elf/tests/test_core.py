"""Behavioral contract tests using synthetic records, not the Affinity manifest."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from elf_protocol import (
    CANONICAL_DOMAIN, DEFAULT_LIMITS, ELFError, Limits, Manifest,
    load_manifest, make_plan, plan_bytes, verify_plan,
)


ROOT = Path(__file__).resolve().parents[1]


def record(module_id: str = "EXAMPLE-01", **changes: object) -> dict[str, object]:
    result: dict[str, object] = {
        "schema": "ESF-2026-GEN-V3",
        "module_id": module_id,
        "vector_type": "artifact_test",
        "status": "CRYSTALLINE",
        "directive": "TST-01 for Fixture Agent: Build the specified test artifact.",
    }
    result.update(changes)
    return result


def wire(*records: dict[str, object]) -> bytes:
    return b"".join((json.dumps(item, ensure_ascii=False) + "\n").encode("utf-8")
                    for item in records)


class ManifestTests(unittest.TestCase):
    def assert_rejected(self, raw: bytes, code: str | None = None,
                        **kwargs: object) -> ELFError:
        with self.assertRaises(ELFError) as caught:
            load_manifest(raw, **kwargs)
        if code is not None:
            self.assertEqual(caught.exception.code, code)
        return caught.exception

    def test_valid_records_preserve_order_and_original_strings(self) -> None:
        source = wire(record("B", notes="Owner: profit split remains open."), record("A"))
        manifest = load_manifest(source)
        self.assertEqual([fragment.module_id for fragment in manifest.fragments], ["B", "A"])
        first = manifest.fragments[0]
        self.assertEqual(first.notes, "Owner: profit split remains open.")
        self.assertEqual(first.directive_code, "TST-01")
        self.assertEqual(first.target, "Fixture Agent")
        self.assertEqual(first.work, "Build the specified test artifact.")
        self.assertEqual(first.as_record(), record("B", notes=first.notes))

    def test_source_and_domain_separated_content_hashes(self) -> None:
        source = wire(record())
        manifest = load_manifest(source)
        self.assertEqual(manifest.source_sha256, hashlib.sha256(source).hexdigest())
        expected = hashlib.sha256(CANONICAL_DOMAIN + manifest.canonical_bytes).hexdigest()
        self.assertEqual(manifest.canonical_sha256, expected)
        self.assertNotEqual(manifest.source_sha256, manifest.canonical_sha256)

    def test_canonicalization_is_idempotent_and_format_insensitive(self) -> None:
        original = record(notes="é / Ω")
        compact = json.dumps(original, separators=(",", ":"), ensure_ascii=False).encode()
        reversed_keys = dict(reversed(list(original.items())))
        alternate = (json.dumps(reversed_keys, ensure_ascii=True) + "\r\n").encode()
        left, right = load_manifest(compact), load_manifest(alternate)
        self.assertEqual(left.canonical_bytes, right.canonical_bytes)
        self.assertEqual(left.canonical_sha256, right.canonical_sha256)
        self.assertNotEqual(left.source_sha256, right.source_sha256)
        canonical = load_manifest(left.canonical_bytes)
        self.assertEqual(canonical.canonical_bytes, left.canonical_bytes)
        self.assertEqual(canonical.canonical_sha256, left.canonical_sha256)

    def test_unicode_is_preserved_without_normalization(self) -> None:
        composed = load_manifest(wire(record(notes="é \u2028 \u2029 🚀")))
        decomposed = load_manifest(wire(record(notes="e\u0301 \u2028 \u2029 🚀")))
        self.assertNotEqual(composed.canonical_sha256, decomposed.canonical_sha256)
        self.assertEqual(len(composed.fragments), 1)
        self.assertEqual(composed.fragments[0].notes, "é \u2028 \u2029 🚀")

    def test_absent_and_empty_notes_are_distinct(self) -> None:
        absent = load_manifest(wire(record()))
        empty = load_manifest(wire(record(notes="")))
        self.assertIsNone(absent.fragments[0].notes)
        self.assertNotIn("notes", absent.fragments[0].as_record())
        self.assertEqual(empty.fragments[0].notes, "")
        self.assertIn("notes", empty.fragments[0].as_record())
        self.assertNotEqual(absent.canonical_sha256, empty.canonical_sha256)

    def test_module_convention_is_not_a_validation_rule(self) -> None:
        manifest = load_manifest(wire(record("custom/module"), record(" Custom module ")))
        self.assertEqual(manifest.fragments[1].module_id, " Custom module ")

    def test_source_is_not_lazily_read_or_mutable(self) -> None:
        manifest = load_manifest(wire(record()))
        with self.assertRaises(FrozenInstanceError):
            manifest.fragments = ()
        with self.assertRaises(FrozenInstanceError):
            manifest.fragments[0].notes = "changed"
        mapping = manifest.fragments[0].as_record()
        mapping["directive"] = "changed"
        self.assertNotEqual(mapping, manifest.fragments[0].as_record())
        with self.assertRaises(TypeError):
            Manifest()

    def test_rejects_empty_bom_invalid_utf8_and_blank_records(self) -> None:
        for raw, code in (
            (b"", "empty_manifest"), (b"\xef\xbb\xbf" + wire(record()), "utf8_bom"),
            (b"\xff", "invalid_utf8"), (b"\n", "blank_record"),
            (wire(record()) + b"\n", "blank_record"),
            (b" \t\r\n" + wire(record()), "blank_record"),
        ):
            with self.subTest(code=code, raw=raw[:20]):
                self.assert_rejected(raw, code)

    def test_rejects_nonobjects_and_trailing_json(self) -> None:
        for raw in (b"[]", b"null", b"true", b"1", b'"str"'):
            with self.subTest(raw=raw):
                self.assert_rejected(raw, "not_object")
        self.assert_rejected(wire(record()).rstrip() + b" {}", "invalid_json")

    def test_rejects_duplicate_keys_including_escaped_keys(self) -> None:
        raw = wire(record()).replace(b'"schema":', b'"schema":"ignored","schema":')
        self.assert_rejected(raw, "duplicate_key")
        escaped = wire(record()).replace(b'"schema":', b'"sch\\u0065ma":"ignored","schema":')
        self.assert_rejected(escaped, "duplicate_key")

    def test_rejects_nonfinite_numbers(self) -> None:
        for token in (b"NaN", b"Infinity", b"-Infinity"):
            with self.subTest(token=token):
                self.assert_rejected(wire(record()).replace(b'"CRYSTALLINE"', token),
                                     "non_finite_number")

    def test_numeric_rejection_is_independent_of_interpreter_digit_limit(self) -> None:
        token = b"1" * 5000
        base = wire(record()).rstrip(b"\n")[:-1]
        numeric_notes = base + b',"notes":' + token + b'}\n'
        cases = (
            (numeric_notes, "field_type", "notes", 1),
            (base + b',"notes":-' + token + b'}\n', "field_type", "notes", 1),
            (token + b"\n", "not_object", None, 1),
            (base + b',"extra":' + token + b'}\n', "unknown_field", None, 1),
            (b'{"notes":' + token + b'}\n', "missing_field", "schema", 1),
            (base + b',"notes":' + token + b',"notes":"x"}\n',
             "duplicate_key", None, 1),
            (numeric_notes[:-1] + b" {}\n", "invalid_json", None, 1),
            (base + b',"notes":0' + token + b'}\n', "invalid_json", None, 1),
            (base + b',"notes":1e' + token + b'}\n', "field_type", "notes", 1),
            (wire(record("FIRST")) + numeric_notes, "field_type", "notes", 2),
        )
        authored = wire(record(notes=token.decode("ascii")))
        baseline = load_manifest(authored)
        canonical, plan = baseline.canonical_bytes, plan_bytes(baseline)
        original = sys.get_int_max_str_digits()
        try:
            for limit in (640, 4300, 0):
                sys.set_int_max_str_digits(limit)
                for raw, code, field, line in cases:
                    with self.subTest(limit=limit, code=code, field=field, line=line):
                        error = self.assert_rejected(raw, code)
                        self.assertEqual(error.field, field)
                        self.assertEqual(error.line, line)
                # Numeric-looking authored strings remain exact valid data.
                parsed = load_manifest(authored)
                self.assertEqual(parsed.fragments[0].notes, token.decode("ascii"))
                self.assertEqual(parsed.canonical_bytes, canonical)
                self.assertEqual(plan_bytes(parsed), plan)
        finally:
            sys.set_int_max_str_digits(original)

    def test_rejects_missing_unknown_and_wrong_type_fields(self) -> None:
        for field in ("schema", "module_id", "vector_type", "status", "directive"):
            missing = record()
            del missing[field]
            with self.subTest(field=field):
                self.assert_rejected(wire(missing), "missing_field")
            for value in (None, 0, False, [], {}):
                with self.subTest(field=field, value=value):
                    self.assert_rejected(wire(record(**{field: value})))
        self.assert_rejected(wire(record(extra="ignored?")), "unknown_field")
        self.assert_rejected(wire(record(notes=None)), "field_type")

    def test_rejects_blank_required_values(self) -> None:
        for field in ("schema", "module_id", "vector_type", "status", "directive"):
            for value in ("", " \t\r\n"):
                with self.subTest(field=field, value=value):
                    self.assert_rejected(wire(record(**{field: value})), "empty_field")

    def test_rejects_unpaired_surrogates(self) -> None:
        for field in ("module_id", "directive", "notes"):
            raw = (json.dumps(record(**{field: "\ud800"})) + "\n").encode("ascii")
            with self.subTest(field=field):
                self.assert_rejected(raw, "invalid_unicode")

    def test_rejects_schema_and_undefined_statuses(self) -> None:
        self.assert_rejected(wire(record(schema="ESF-2026-GEN-V2")), "schema_mismatch")
        for status in ("DRAFT", "SUPERSEDED", "done", "crystalline", "CRYSTALLINE "):
            with self.subTest(status=status):
                self.assert_rejected(wire(record(status=status)), "unsupported_status")

    def test_rejects_duplicate_module_id_late(self) -> None:
        error = self.assert_rejected(wire(record("A"), record("B"), record("A")),
                                     "duplicate_module_id")
        self.assertEqual(error.line, 3)
        self.assertEqual(error.field, "module_id")

    def test_vector_vocabulary_is_open_but_syntax_is_strict(self) -> None:
        for vector in ("custom_new_type", "x", "model2", "model_2d"):
            with self.subTest(vector=vector):
                self.assertEqual(load_manifest(wire(record(vector_type=vector))).fragments[0].vector_type,
                                 vector)
        for vector in ("Custom", "has-dash", "_type", "trailing_", "two__underscores", "é"):
            with self.subTest(vector=vector):
                self.assert_rejected(wire(record(vector_type=vector)), "vector_type")

    def test_directive_structure_is_validated_without_interpretation(self) -> None:
        for directive in (
            "TST-01 for Fixture Agent: Build x.",
            "TST_A-100 for Agent Ω: Build x; $(do_not_execute).",
        ):
            with self.subTest(directive=directive):
                loaded = load_manifest(wire(record(directive=directive)))
                self.assertEqual(loaded.fragments[0].directive, directive)
        for directive in (
            "Build x.", "TST-1 for Agent: Build x.", "tst-01 for Agent: Build x.",
            "TST-01 for : Build x.", "TST-01 for  Agent: Build x.",
            "TST-01 for Agent : Build x.", "TST-01 for Agent: ",
            "TST-01 for Agent: Build\nx.",
        ):
            with self.subTest(directive=directive):
                self.assert_rejected(wire(record(directive=directive)), "directive_syntax")

    def test_resource_limits_are_explicit_and_inclusive(self) -> None:
        raw = wire(record())
        limit = Limits(max_manifest_bytes=len(raw), max_line_bytes=len(raw)-1, max_records=1)
        self.assertEqual(len(load_manifest(raw, limit).fragments), 1)
        self.assert_rejected(raw, "manifest_too_large",
                             limits=Limits(max_manifest_bytes=len(raw)-1))
        self.assert_rejected(raw, "line_too_large",
                             limits=Limits(max_line_bytes=len(raw)-2))
        self.assert_rejected(wire(record("A"), record("B")), "too_many_records",
                             limits=Limits(max_records=1))
        for field in ("max_manifest_bytes", "max_line_bytes", "max_records"):
            for value in (0, -1, True, 2.5, "2"):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    Limits(**{field: value})
        self.assertGreater(DEFAULT_LIMITS.max_manifest_bytes, 0)

    def test_nested_resource_attack_is_rejected(self) -> None:
        self.assert_rejected(b"[" * 2000 + b"0" + b"]" * 2000, "nested_value")

    def test_nested_tokens_inside_strings_remain_data(self) -> None:
        notes = 'Read {"a": [1]} and escaped quote \\"; preserve \\ and brackets []{}.'
        manifest = load_manifest(wire(record(notes=notes)))
        self.assertEqual(manifest.fragments[0].notes, notes)


class PlanTests(unittest.TestCase):
    def test_plan_is_deterministic_and_preserves_every_record(self) -> None:
        manifest = load_manifest(wire(record("B", notes="Open decision."), record("A")))
        planned = make_plan(manifest)
        self.assertEqual(planned["mode"], "plan_only")
        self.assertEqual(planned["manifest"]["fragment_count"], 2)
        for index, item in enumerate(planned["fragments"], 1):
            self.assertEqual(item["sequence"], index)
            self.assertEqual(item["record"], manifest.fragments[index - 1].as_record())
        self.assertEqual(plan_bytes(manifest), plan_bytes(manifest))
        self.assertTrue(verify_plan(manifest, plan_bytes(manifest)))

    def test_plan_mappings_do_not_mutate_manifest_or_future_plans(self) -> None:
        manifest = load_manifest(wire(record()))
        before = plan_bytes(manifest)
        mutable = make_plan(manifest)
        mutable["fragments"][0]["record"]["directive"] = "changed"
        mutable["fragments"].clear()
        self.assertEqual(plan_bytes(manifest), before)

    def test_plan_verification_checks_complete_exact_bytes(self) -> None:
        manifest = load_manifest(wire(record()))
        expected = plan_bytes(manifest)
        candidates = [expected + b" ", expected.rstrip(b"\n"), b"{}\n",
                      expected.replace(b"Build", b"Erase"), expected.replace(b"plan_only", b"done")]
        for candidate in candidates:
            with self.subTest(candidate=candidate[:30]), self.assertRaises(ELFError) as caught:
                verify_plan(manifest, candidate)
            self.assertEqual(caught.exception.code, "plan_mismatch")

    def test_format_difference_preserves_content_but_invalidates_transfer_plan(self) -> None:
        original = wire(record())
        first = load_manifest(original)
        second = load_manifest(original.replace(b"\n", b"\r\n"))
        self.assertEqual(first.canonical_sha256, second.canonical_sha256)
        with self.assertRaises(ELFError):
            verify_plan(second, plan_bytes(first))


class CLITests(unittest.TestCase):
    def run_cli(self, *args: str, input: bytes | None = None,
                cwd: Path = ROOT) -> subprocess.CompletedProcess[bytes]:
        env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run([sys.executable, "-B", "-m", "elf_protocol", *args],
                              input=input, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              cwd=cwd, env=env, check=False, timeout=10)

    def test_cli_validation_and_plan_from_stdin(self) -> None:
        raw = wire(record())
        validated = self.run_cli("validate", "-", input=raw)
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertTrue(json.loads(validated.stdout)["ok"])
        planned = self.run_cli("plan", "-", input=raw)
        self.assertEqual(planned.returncode, 0, planned.stderr)
        self.assertEqual(planned.stdout, plan_bytes(load_manifest(raw)))
        canonical = self.run_cli("canonicalize", "-", input=raw)
        self.assertEqual(canonical.stdout, load_manifest(raw).canonical_bytes)

    def test_cli_verify_local_files_and_stdin(self) -> None:
        raw = wire(record())
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, plan = root / "manifest.jsonl", root / "plan.json"
            source.write_bytes(raw)
            plan.write_bytes(plan_bytes(load_manifest(raw)))
            success = self.run_cli("verify", str(source), str(plan))
            self.assertEqual(success.returncode, 0, success.stderr)
            self.assertTrue(json.loads(success.stdout)["plan_verified"])
            stdin_plan = self.run_cli("verify", str(source), "-", input=plan.read_bytes())
            self.assertEqual(stdin_plan.returncode, 0, stdin_plan.stderr)
            stdin_source = self.run_cli("verify", "-", str(plan), input=raw)
            self.assertEqual(stdin_source.returncode, 0, stdin_source.stderr)
            invalid = self.run_cli("verify", str(source), "-", input=b"{}")
            self.assertEqual(invalid.returncode, 2)
            self.assertEqual(invalid.stdout, b"")

    def test_cli_late_error_emits_no_partial_stdout(self) -> None:
        for command in ("validate", "canonicalize", "plan"):
            with self.subTest(command=command):
                result = self.run_cli(command, "-", input=wire(record()) + b"broken\n")
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                error = json.loads(result.stderr)
                self.assertFalse(error["ok"])
                self.assertEqual(error["error"]["line"], 2)

    def test_cli_argument_and_io_failures_are_structured(self) -> None:
        ambiguous = self.run_cli("verify", "-", "-")
        self.assertEqual(ambiguous.returncode, 2)
        self.assertEqual(ambiguous.stdout, b"")
        self.assertEqual(json.loads(ambiguous.stderr)["error"]["code"], "arguments")
        invalid = self.run_cli("invalid-command")
        self.assertEqual(invalid.returncode, 2)
        self.assertEqual(json.loads(invalid.stderr)["error"]["code"], "arguments")
        with tempfile.TemporaryDirectory() as directory:
            missing = self.run_cli("validate", str(Path(directory) / "private-path.jsonl"))
        self.assertEqual(missing.returncode, 3)
        self.assertEqual(missing.stdout, b"")
        self.assertNotIn(b"private-path", missing.stderr)
        self.assertEqual(json.loads(missing.stderr)["error"]["code"], "io_error")

    def test_import_does_not_write_or_emit_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1")
            result = subprocess.run([sys.executable, "-B", "-c", "import elf_protocol"],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    cwd=directory, env=env, check=False, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, b"")
            self.assertEqual(result.stderr, b"")
            self.assertEqual(list(Path(directory).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
