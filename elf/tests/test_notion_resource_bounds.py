"""Regressions for process-dependent numbers and pre-allocation output budgets."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from elf_protocol import ELFError
from elf_protocol import core
from elf_protocol import notion_capture_set as capture
from elf_protocol import notion_snapshot as snapshot

ROOT = Path(__file__).resolve().parents[1]


class NotionResourceBoundsTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "examples/notion-synthetic.snapshot.json").read_bytes())

    def token_source(self, token: bytes, *, as_set: bool) -> bytes:
        value = deepcopy(self.data)
        value["entities"][0]["unknown_block_count"] = "COUNT_SENTINEL"
        if as_set:
            value["schema"] = capture.SOURCE_SCHEMA
        return snapshot.encode(value).replace(b'"COUNT_SENTINEL"', token)

    def run_profile(self, raw: bytes, *, as_set: bool, digit_limit: int):
        module, command = (("elf_protocol.notion_capture_set", "index") if as_set
                           else ("elf_protocol.notion_snapshot", "validate"))
        return subprocess.run(
            [sys.executable, "-X", f"int_max_str_digits={digit_limit}", "-B",
             "-m", module, command, "-"], input=raw, capture_output=True, cwd=ROOT)

    def test_integer_endpoints_match_across_process_digit_limits(self):
        for as_set in (False, True):
            for token in (b"0", b"9223372036854775807"):
                outputs = []
                for digit_limit in (640, 4300, 0):
                    with self.subTest(as_set=as_set, token=token, digit_limit=digit_limit):
                        run = self.run_profile(self.token_source(token, as_set=as_set),
                                               as_set=as_set, digit_limit=digit_limit)
                        self.assertEqual(run.returncode, 0, run.stderr)
                        self.assertEqual(run.stderr, b"")
                        outputs.append(run.stdout)
                self.assertEqual(len(set(outputs)), 1)

    def test_oversized_integer_diagnostics_match_across_digit_limits(self):
        for as_set in (False, True):
            for token in (b"9223372036854775808", b"1" * 5000, b"-" + b"1" * 5000):
                diagnostics = []
                for digit_limit in (640, 4300, 0):
                    with self.subTest(as_set=as_set, digits=len(token), digit_limit=digit_limit):
                        run = self.run_profile(self.token_source(token, as_set=as_set),
                                               as_set=as_set, digit_limit=digit_limit)
                        self.assertEqual(run.returncode, 2)
                        self.assertEqual(run.stdout, b"")
                        self.assertEqual(json.loads(run.stderr)["error"]["code"],
                                         "notion_integer_range")
                        diagnostics.append(run.stderr)
                self.assertEqual(len(set(diagnostics)), 1)

    def test_negative_and_boolean_counts_remain_invalid(self):
        for as_set in (False, True):
            for token in (b"-1", b"true"):
                loader = capture.build_capture_set if as_set else snapshot.load_snapshot
                with self.subTest(as_set=as_set, token=token), self.assertRaises(ELFError) as error:
                    loader(self.token_source(token, as_set=as_set))
                self.assertEqual(error.exception.code, "notion_unknown_blocks")

    def test_output_guard_precedes_first_partition_materialization(self):
        raw = self.token_source(b"0", as_set=True)
        with patch.object(capture, "MAX_OUTPUT_BYTES", 1), \
                patch.object(snapshot, "load_snapshot") as loader, \
                self.assertRaises(ELFError) as error:
            capture.build_capture_set(raw, max_part_entities=1)
        self.assertEqual(error.exception.code, "notion_set_output_too_large")
        loader.assert_not_called()

    def test_repeated_scope_budget_is_cumulative_and_inclusive(self):
        raw = self.token_source(b"0", as_set=True)
        baseline = capture.build_capture_set(raw, max_part_entities=1)
        exact_two_parts = sum(len(part.canonical_bytes) for part in baseline.parts[:2])
        with patch.object(capture, "MAX_OUTPUT_BYTES", exact_two_parts), \
                patch.object(snapshot, "load_snapshot", wraps=snapshot.load_snapshot) as loader, \
                self.assertRaises(ELFError) as error:
            capture.build_capture_set(raw, max_part_entities=1)
        self.assertEqual(error.exception.code, "notion_set_output_too_large")
        self.assertEqual(loader.call_count, 2)
        self.assertEqual(sum(len(call.args[0]) for call in loader.call_args_list), exact_two_parts)

    def test_plan_cap_counts_utf8_bytes_and_final_lf(self):
        value = deepcopy(self.data)
        value["entities"][0]["url"] = 'https://example.invalid/é/𝄞/"/\\/\t'
        accepted = snapshot.load_snapshot(snapshot.encode(value))
        manifest = snapshot.manifest_bytes(accepted)
        expected = core.plan_bytes(core.load_manifest(manifest))
        self.assertGreater(len(expected), len(expected.decode("utf-8")))
        self.assertTrue(expected.endswith(b"\n"))
        with patch.object(core, "MAX_PLAN_BYTES", len(expected)):
            self.assertEqual(snapshot.snapshot_plan_bytes(accepted), expected)
            self.assertTrue(snapshot.verify_snapshot_bundle(accepted, manifest, expected))
        with patch.object(core, "MAX_PLAN_BYTES", len(expected) - 1):
            with self.assertRaises(ELFError) as generation:
                snapshot.snapshot_plan_bytes(accepted)
            self.assertEqual(generation.exception.code, "notion_plan_too_large")
            with self.assertRaises(ELFError) as verification:
                snapshot.verify_snapshot_bundle(accepted, manifest, expected)
            self.assertEqual(verification.exception.code, "plan_too_large")

    def test_source_expansion_is_bounded_even_when_supplied_plan_is_small(self):
        accepted = snapshot.load_snapshot(snapshot.encode(self.data))
        manifest = snapshot.manifest_bytes(accepted)
        with patch.object(core, "MAX_PLAN_BYTES", 100), self.assertRaises(ELFError) as error:
            snapshot.verify_snapshot_bundle(accepted, manifest, b"{}\n")
        self.assertEqual(error.exception.code, "notion_plan_too_large")


if __name__ == "__main__":
    unittest.main()
