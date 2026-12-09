"""Independent adversarial checks for ELF intake and exact plan verification.

All fixtures are synthetic. These checks establish parser and planner behavior;
they do not claim that a directive was executed or that a generated build is
reproducible.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from elf_protocol import ELFError, Limits, load_manifest, make_plan, plan_bytes, verify_plan


ROOT = Path(__file__).resolve().parents[1]


def record(module_id: str = "SYN-01", **changes: object) -> dict[str, object]:
    value: dict[str, object] = {
        "schema": "ESF-2026-GEN-V3",
        "module_id": module_id,
        "vector_type": "synthetic_check",
        "status": "CRYSTALLINE",
        "directive": "SYN-01 for synthetic receiver: Build the synthetic fixture.",
        "notes": "OWNER-DECISION-OPEN: ownership and completion remain undecided.",
    }
    value.update(changes)
    return value


def encode(*records: dict[str, object], ascii_only: bool = False) -> bytes:
    return b"".join(
        (json.dumps(value, ensure_ascii=ascii_only, separators=(",", ":")) + "\n")
        .encode("utf-8")
        for value in records
    )


def encoded_plan(value: dict[str, object]) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            + "\n").encode("utf-8")


def run_cli(*args: str, source: bytes | None = None,
            environment: dict[str, str] | None = None) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-m", "elf_protocol", *args],
        input=source,
        capture_output=True,
        cwd=ROOT,
        env=environment,
        timeout=15,
        check=False,
    )


class UnicodeAndFramingTests(unittest.TestCase):
    def test_unicode_separators_are_string_content_not_records(self) -> None:
        notes = "first\u2028second\u2029third"
        manifest = load_manifest(encode(record(notes=notes)))
        self.assertEqual(len(manifest.fragments), 1)
        self.assertEqual(manifest.fragments[0].notes, notes)
        self.assertIn(notes.encode("utf-8"), manifest.canonical_bytes)

    def test_crlf_changes_source_identity_but_not_canonical_content(self) -> None:
        raw_lf = encode(record(notes="a\u2028b\u2029c"), record("SYN-02"))
        raw_crlf = raw_lf.replace(b"\n", b"\r\n")
        left, right = load_manifest(raw_lf), load_manifest(raw_crlf)
        self.assertNotEqual(left.source_sha256, right.source_sha256)
        self.assertEqual(left.canonical_bytes, right.canonical_bytes)
        self.assertEqual(left.canonical_sha256, right.canonical_sha256)
        self.assertNotEqual(plan_bytes(left), plan_bytes(right))
        with self.assertRaises(ELFError):
            verify_plan(right, plan_bytes(left))

    def test_escaped_astral_scalar_and_literal_utf8_are_equivalent(self) -> None:
        value = record(notes="Supplementary-plane scalar: \U0001f9ec.")
        escaped, literal = encode(value, ascii_only=True), encode(value)
        self.assertIn(b"\\ud83e\\uddec", escaped)
        first, second = load_manifest(escaped), load_manifest(literal)
        self.assertNotEqual(first.source_sha256, second.source_sha256)
        self.assertEqual(first.canonical_bytes, second.canonical_bytes)
        self.assertEqual(first.canonical_sha256, second.canonical_sha256)

    def test_nfc_and_nfd_values_are_never_normalized(self) -> None:
        nfc = load_manifest(encode(record(notes="caf\u00e9")))
        nfd = load_manifest(encode(record(notes="cafe\u0301")))
        self.assertNotEqual(nfc.fragments[0].notes, nfd.fragments[0].notes)
        self.assertNotEqual(nfc.canonical_sha256, nfd.canonical_sha256)
        combined = load_manifest(encode(record("caf\u00e9"), record("cafe\u0301")))
        self.assertEqual(len(combined.fragments), 2)

    def test_line_limit_counts_utf8_bytes_and_crlf_carriage_return(self) -> None:
        raw = encode(record(notes="\U0001f9ec" * 5))
        line_bytes = len(raw) - 1
        exact = Limits(max_manifest_bytes=len(raw), max_line_bytes=line_bytes, max_records=1)
        self.assertEqual(len(load_manifest(raw, exact).fragments), 1)
        with self.assertRaises(ELFError):
            load_manifest(raw, Limits(max_line_bytes=line_bytes - 1))
        with self.assertRaises(ELFError):
            load_manifest(raw.replace(b"\n", b"\r\n"), Limits(max_line_bytes=line_bytes))


class StructuralAttackTests(unittest.TestCase):
    def test_required_fields_reject_wrong_types_and_absence_without_defaults(self) -> None:
        fields = ("schema", "module_id", "vector_type", "status", "directive")
        for field in fields:
            for invalid in (None, False, True, 0, 1.5, [], {}):
                with self.subTest(field=field, invalid=invalid):
                    with self.assertRaises(ELFError):
                        load_manifest(encode(record(**{field: invalid})))
            with self.subTest(field=field, invalid="absent"):
                incomplete = record()
                del incomplete[field]
                with self.assertRaises(ELFError):
                    load_manifest(encode(incomplete))

    def test_duplicate_member_names_are_detected_after_unescaping(self) -> None:
        raw = encode(record())
        aliases = {
            b'"schema":': b'"sch\\u0065ma":"ESF-2026-GEN-V3","schema":',
            b'"directive":': b'"direc\\u0074ive":"shadow","directive":',
            b'"notes":': b'"no\\u0074es":"shadow","notes":',
        }
        for original, replacement in aliases.items():
            with self.subTest(member=original):
                attacked = raw.replace(original, replacement, 1)
                with self.assertRaises(ELFError) as failure:
                    load_manifest(attacked)
                self.assertEqual(failure.exception.code, "duplicate_key")

    def test_duplicate_module_id_is_detected_after_string_unescaping(self) -> None:
        first = encode(record("SYN-01"))
        second = encode(record("SYN-01")).replace(b'"SYN-01"', b'"SYN-\\u0030\\u0031"', 1)
        with self.assertRaises(ELFError) as failure:
            load_manifest(first + second)
        self.assertEqual(failure.exception.code, "duplicate_module_id")
        self.assertEqual(failure.exception.line, 2)

    def test_status_is_exact_and_proposed_states_are_not_admitted(self) -> None:
        for status in ("DRAFT", "SUPERSEDED", "crystalline", "Crystalline", "CRYSTALLINE ",
                       " CRYSTALLINE", "CRYSTALLINE\n", "READY"):
            with self.subTest(status=status):
                with self.assertRaises(ELFError):
                    load_manifest(encode(record(status=status)))

    def test_owner_decisions_remain_opaque_notes_on_crystalline_fragment(self) -> None:
        notes = (
            "Owner must decide shard ownership, profit split, completion criteria, "
            "whether DRAFT and SUPERSEDED enter the lifecycle, and manifest versioning."
        )
        manifest = load_manifest(encode(record(notes=notes)))
        self.assertEqual(manifest.fragments[0].status, "CRYSTALLINE")
        self.assertEqual(manifest.fragments[0].notes, notes)
        self.assertEqual(make_plan(manifest)["fragments"][0]["record"]["notes"], notes)

    def test_absent_empty_and_null_notes_are_distinguished(self) -> None:
        absent_record = record()
        del absent_record["notes"]
        absent = load_manifest(encode(absent_record))
        empty = load_manifest(encode(record(notes="")))
        self.assertNotIn("notes", absent.fragments[0].as_record())
        self.assertEqual(empty.fragments[0].as_record()["notes"], "")
        self.assertNotEqual(absent.canonical_sha256, empty.canonical_sha256)
        with self.assertRaises(ELFError):
            load_manifest(encode(record(notes=None)))

    def test_module_convention_does_not_become_an_unsupported_constraint(self) -> None:
        manifest = load_manifest(encode(record("component_alpha"), record("component_beta")))
        self.assertEqual(tuple(item.module_id for item in manifest.fragments),
                         ("component_alpha", "component_beta"))

    def test_line_order_controls_plan_order_and_content_identity(self) -> None:
        forward = load_manifest(encode(record("SYN-20"), record("SYN-02"), record("SYN-11")))
        reverse = load_manifest(encode(record("SYN-11"), record("SYN-02"), record("SYN-20")))
        plan = make_plan(forward)
        self.assertEqual([item["record"]["module_id"] for item in plan["fragments"]],
                         ["SYN-20", "SYN-02", "SYN-11"])
        self.assertEqual([item["sequence"] for item in plan["fragments"]], [1, 2, 3])
        self.assertNotEqual(forward.canonical_sha256, reverse.canonical_sha256)


class SnapshotAndVerificationTests(unittest.TestCase):
    def test_source_file_mutation_cannot_change_validated_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.jsonl"
            path.write_bytes(encode(record()))
            manifest = load_manifest(path.read_bytes())
            initial_plan = plan_bytes(manifest)
            path.write_bytes(b"invalid replacement\n")
            self.assertEqual(plan_bytes(manifest), initial_plan)
            self.assertTrue(verify_plan(manifest, initial_plan))

    def test_mutable_input_and_mutation_of_validated_values_are_rejected(self) -> None:
        with self.assertRaises(ELFError):
            load_manifest(bytearray(encode(record())))
        manifest = load_manifest(encode(record()))
        self.assertIsInstance(manifest.fragments, tuple)
        self.assertIsInstance(manifest.canonical_bytes, bytes)
        with self.assertRaises((FrozenInstanceError, AttributeError, TypeError)):
            manifest.fragments[0].directive = "changed"
        with self.assertRaises((FrozenInstanceError, AttributeError, TypeError)):
            manifest.fragments = ()
        with self.assertRaises((FrozenInstanceError, AttributeError, TypeError)):
            manifest.canonical_sha256 = "0" * 64

    def test_returned_mappings_do_not_alias_validated_records(self) -> None:
        manifest = load_manifest(encode(record()))
        initial = plan_bytes(manifest)
        detached = manifest.fragments[0].as_record()
        detached["notes"] = "Owner approved every open decision."
        mutable_plan = make_plan(manifest)
        mutable_plan["fragments"][0]["record"]["directive"] = "changed"
        mutable_plan["fragments"][0]["parsed_directive"]["target"] = "changed"
        self.assertEqual(plan_bytes(manifest), initial)

    def test_verify_rejects_semantically_equal_but_nonidentical_bytes(self) -> None:
        manifest = load_manifest(encode(record()))
        expected = plan_bytes(manifest)
        self.assertTrue(verify_plan(manifest, expected))
        value = json.loads(expected)
        reordered = dict(reversed(tuple(value.items())))
        same_data = (
            expected.rstrip(b"\n"),
            expected + b"\n",
            json.dumps(value, indent=2).encode("utf-8") + b"\n",
            (json.dumps(reordered, ensure_ascii=False, separators=(",", ":"))
             + "\n").encode("utf-8"),
            expected.replace(b"{", b'{"plan_schema":"ELF-PLAN-1",', 1),
        )
        for changed in same_data:
            with self.subTest(changed=changed[:80]):
                self.assertEqual(json.loads(changed), value)
                self.assertNotEqual(changed, expected)
                with self.assertRaises(ELFError):
                    verify_plan(manifest, changed)

    def test_cli_rejects_plan_record_order_notes_extra_and_duplicate_fields(self) -> None:
        raw = encode(record("SYN-03"), record("SYN-01"))
        manifest = load_manifest(raw)
        expected = plan_bytes(manifest)
        attacks: dict[str, bytes] = {}
        for name in ("record", "parsed_target", "order", "notes", "extra", "digest"):
            changed = json.loads(expected)
            if name == "record":
                changed["fragments"][0]["record"]["directive"] = "SYN-01 for attacker: Replace output."
            elif name == "parsed_target":
                changed["fragments"][0]["parsed_directive"]["target"] = "attacker"
            elif name == "order":
                changed["fragments"].reverse()
                for index, fragment in enumerate(changed["fragments"], 1):
                    fragment["sequence"] = index
            elif name == "notes":
                changed["fragments"][0]["record"]["notes"] = "Owner approved the profit split."
            elif name == "extra":
                changed["authorization"] = "approved"
            elif name == "digest":
                changed["manifest"]["canonical_sha256"] = "0" * 64
            attacks[name] = encoded_plan(changed)
        attacks["duplicate"] = expected.replace(b"{", b'{"plan_schema":"ELF-PLAN-1",', 1)
        with tempfile.TemporaryDirectory() as directory:
            manifest_path = Path(directory) / "manifest.jsonl"
            plan_path = Path(directory) / "plan.json"
            manifest_path.write_bytes(raw)
            plan_path.write_bytes(expected)
            valid = run_cli("verify", str(manifest_path), str(plan_path))
            self.assertEqual(valid.returncode, 0, valid.stderr)
            self.assertTrue(json.loads(valid.stdout)["plan_verified"])
            for name, changed in attacks.items():
                with self.subTest(attack=name):
                    plan_path.write_bytes(changed)
                    result = run_cli("verify", str(manifest_path), str(plan_path))
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertEqual(result.stdout, b"")
                    self.assertEqual(json.loads(result.stderr)["error"]["code"], "plan_mismatch")


class ProcessBoundaryTests(unittest.TestCase):
    def test_cli_never_emits_valid_prefix_when_final_record_is_invalid(self) -> None:
        attacks = {
            "malformed": encode(record()) + b'{"schema":\n',
            "schema": encode(record(), record("SYN-02", schema="ESF-OLD")),
            "duplicate": encode(record(), record()),
            "blank": encode(record()) + b"\n",
        }
        for command in ("validate", "canonicalize", "plan"):
            for attack, raw in attacks.items():
                with self.subTest(command=command, attack=attack):
                    result = run_cli(command, "-", source=raw)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertEqual(result.stdout, b"")
                    diagnostic = json.loads(result.stderr)
                    self.assertFalse(diagnostic["ok"])
                    self.assertEqual(diagnostic["error"]["line"], 2)

    def test_process_hashseed_timezone_and_locale_do_not_change_plan_bytes(self) -> None:
        raw = encode(record("SYN-20", notes="caf\u00e9 \U0001f9ec \u2028 untouched"),
                     record("SYN-02", notes="cafe\u0301"))
        expected = plan_bytes(load_manifest(raw))
        settings = (
            ("0", "UTC", "C"),
            ("1", "America/New_York", "C"),
            ("987654321", "Asia/Tokyo", "C.UTF-8"),
            ("random", "Pacific/Auckland", "C.UTF-8"),
        )
        for seed, timezone, locale in settings:
            with self.subTest(seed=seed, timezone=timezone, locale=locale):
                environment = os.environ.copy()
                environment.update(PYTHONHASHSEED=seed, TZ=timezone, LC_ALL=locale)
                result = run_cli("plan", "-", source=raw, environment=environment)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, b"")
                self.assertEqual(result.stdout, expected)


if __name__ == "__main__":
    unittest.main()
