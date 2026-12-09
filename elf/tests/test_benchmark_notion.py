"""Whole-capture benchmark gates and public aggregate-report privacy checks."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from elf_protocol import ELFError
from scripts import benchmark_notion as bench


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples/notion-synthetic.snapshot.json"
SCRIPT = ROOT / "scripts/benchmark_notion.py"


class NotionBenchmarkTests(unittest.TestCase):
    def setUp(self) -> None:
        self.raw = FIXTURE.read_bytes()

    def run_small(self, raw: bytes | None = None) -> dict[str, object]:
        return bench.benchmark_snapshot(self.raw if raw is None else raw, repetitions=1, warmups=0)

    def test_repeat_evidence_identical_and_observations_separate(self) -> None:
        first, second = self.run_small(), self.run_small()
        self.assertEqual(first["deterministic_evidence"], second["deterministic_evidence"])
        self.assertEqual(first["deterministic_evidence_sha256"], second["deterministic_evidence_sha256"])
        evidence = first["deterministic_evidence"]
        expected = hashlib.sha256(bench.EVIDENCE_DOMAIN + bench._encode(evidence)).hexdigest()
        self.assertEqual(first["deterministic_evidence_sha256"], expected)
        self.assertNotIn("runtime", evidence)
        self.assertNotIn("timing", evidence)
        replay = evidence["replay"]
        self.assertEqual(replay["fresh_cli_processes"], 4)
        self.assertEqual(replay["fresh_cli_hash_seeds"], ["0", "1"])
        self.assertEqual(replay["mismatches"], 0)
        self.assertFalse(evidence["model_inference_rerun"])
        self.assertFalse(evidence["directives_executed"])
        self.assertEqual(first["observations_excluded_from_evidence_digest"]["timing"]["measured_runs"], 1)

    def test_declared_synthetic_ready_does_not_claim_workspace_or_publication(self) -> None:
        result = self.run_small()["deterministic_evidence"]
        scope = result["scope_gates"]
        self.assertTrue(scope["declared_scope_ready"])
        self.assertFalse(scope["entire_workspace_coverage_verified"])
        self.assertFalse(scope["workspace_app_implementation_verified"])
        self.assertFalse(scope["full_use_case_publication_ready"])
        self.assertTrue(scope["publication_blocked"])
        self.assertEqual(scope["workspace_coverage_state"], "unverified")

    def test_private_source_values_never_appear_in_report(self) -> None:
        data = json.loads(self.raw)
        identifiers = {row["id"]: "SECRET-SOURCE-ID-" + str(i) for i, row in enumerate(data["entities"])}
        secrets = ["SECRET-INVENTORY-EVIDENCE", "SECRET-LIMITATION", "SECRET-UNSEEN-ID"]
        data["scope"].update({"kind": "connector_observed_subset", "inventory_complete": False,
                              "inventory_evidence": secrets[0], "limitations": [secrets[1]],
                              "expected_ids": list(identifiers.values()) + [secrets[2]]})
        for i, row in enumerate(data["entities"]):
            row["id"] = identifiers[row["id"]]
            row["child_ids"] = [identifiers[value] for value in row["child_ids"]]
            row.update({"url": f"https://private.invalid/SECRET-URL-{i}", "title": f"SECRET-TITLE-{i}",
                        "content": f"SECRET-CONTENT-{i}", "revision": f"SECRET-REVISION-{i}",
                        "visibility": "private", "truncated": None, "unknown_block_count": None})
            secrets.extend([row["id"], row["url"], row["title"], row["content"], row["revision"]])
        report = self.run_small(bench.adapter.encode(data))
        encoded = bench._encode(report).decode()
        for value in secrets:
            self.assertNotIn(value, encoded)
        evidence = report["deterministic_evidence"]
        self.assertEqual(evidence["aggregate_counts"]["captured_entities"], 3)
        self.assertEqual(evidence["aggregate_counts"]["missing_expected_entities"], 1)
        self.assertFalse(evidence["scope_gates"]["declared_scope_ready"])
        self.assertEqual(evidence["scope_gates"]["declared_capture_state"], "incomplete_or_unverified")
        self.assertFalse(evidence["scope_gates"]["public_content_scope_clear"])

    def test_injected_replay_drift_blocks_success(self) -> None:
        original = bench._one_run
        calls = 0

        def drifting(raw: bytes) -> bench._Bundle:
            nonlocal calls
            calls += 1
            bundle = original(raw)
            return bundle if calls == 1 else replace(bundle, canonical=bundle.canonical + b" ")

        with mock.patch.object(bench, "_one_run", side_effect=drifting):
            with self.assertRaises(bench.BenchmarkError) as caught:
                self.run_small()
        self.assertEqual(caught.exception.code, "replay_drift")

    def test_injected_fresh_process_drift_blocks_success(self) -> None:
        with mock.patch.object(bench, "_fresh_cli", return_value=b"SECRET-CHILD-OUTPUT"):
            with self.assertRaises(bench.BenchmarkError) as caught:
                self.run_small()
        self.assertEqual(caught.exception.code, "fresh_cli_drift")
        self.assertNotIn("SECRET-CHILD-OUTPUT", bench._encode(caught.exception.diagnostic()).decode())

    def test_negative_control_acceptance_blocks_success(self) -> None:
        with mock.patch.object(bench.adapter, "verify_snapshot_bundle", return_value=True):
            with self.assertRaises(bench.BenchmarkError) as caught:
                self.run_small()
        self.assertEqual(caught.exception.code, "negative_control_failed")

    def test_negative_control_requires_the_manifest_rejection(self) -> None:
        baseline = bench._one_run(self.raw)
        with mock.patch.object(bench.adapter, "verify_snapshot_bundle",
                               side_effect=ELFError("notion_json", "SECRET-DIAGNOSTIC")):
            with self.assertRaises(bench.BenchmarkError) as caught:
                bench._negative_control(baseline)
        self.assertEqual(caught.exception.code, "negative_control_wrong_rejection")
        self.assertNotIn("SECRET-DIAGNOSTIC", bench._encode(caught.exception.diagnostic()).decode())

    def test_false_bundle_verification_is_not_success(self) -> None:
        with mock.patch.object(bench.adapter, "verify_snapshot_bundle", return_value=False):
            with self.assertRaises(bench.BenchmarkError) as caught:
                self.run_small()
        self.assertEqual(caught.exception.code, "bundle_verification_failed")

    def test_malformed_snapshot_rejected_before_report(self) -> None:
        for raw in (b"", b"{}", b"\xff", b'{"SECRET-PRIVATE-KEY": true}', self.raw + b"x"):
            with self.subTest(raw_sha256=hashlib.sha256(raw).hexdigest()):
                with self.assertRaises(bench.BenchmarkError) as caught:
                    self.run_small(raw)
                self.assertEqual(caught.exception.code, "snapshot_or_bundle_rejected")
                self.assertNotIn("SECRET-PRIVATE-KEY", bench._encode(caught.exception.diagnostic()).decode())

    def test_immutable_input_and_byte_limit_required(self) -> None:
        with self.assertRaises(bench.BenchmarkError) as caught:
            self.run_small(bytearray(self.raw))
        self.assertEqual(caught.exception.code, "invalid_snapshot_bytes")
        with mock.patch.object(bench.adapter, "MAX_SNAPSHOT_BYTES", 8):
            with self.assertRaises(bench.BenchmarkError) as caught:
                self.run_small(b"x" * 9)
        self.assertEqual(caught.exception.code, "invalid_snapshot_bytes")

    def test_acquisition_is_one_bounded_read(self) -> None:
        opened = mock.mock_open(read_data=self.raw)
        with mock.patch("builtins.open", opened):
            result = bench._read_once("private.capture")
        self.assertEqual(result, self.raw)
        opened.assert_called_once_with("private.capture", "rb")
        opened().read.assert_called_once_with(bench.adapter.MAX_SNAPSHOT_BYTES + 1)

    def test_code_identity_change_blocks_success(self) -> None:
        with mock.patch.object(bench, "_code_hashes", side_effect=[{"code": "a" * 64}, {"code": "b" * 64}]):
            with self.assertRaises(bench.BenchmarkError) as caught:
                self.run_small()
        self.assertEqual(caught.exception.code, "code_changed_during_benchmark")

    def test_cli_input_unchanged_and_report_hashes_only(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "private-source.json"
            source.write_bytes(self.raw)
            result = subprocess.run([sys.executable, "-B", str(SCRIPT), str(source),
                                     "--repetitions", "1", "--warmups", "0"],
                                    capture_output=True, timeout=20, check=False)
            self.assertEqual(source.read_bytes(), self.raw)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        report = json.loads(result.stdout)
        self.assertTrue(report["deterministic_evidence"]["negative_control"]["original_manifest_rejected"])
        self.assertNotIn(b"demo-home", result.stdout)
        self.assertNotIn(b"example.invalid", result.stdout)
        self.assertNotIn(b"Synthetic workspace", result.stdout)

    def test_cli_rejects_input_or_arguments_without_success_prefix(self) -> None:
        cases = [(["-", "--repetitions", "0"], self.raw),
                 (["-", "--warmups", "-1"], self.raw),
                 (["-", "--repetitions", "1", "--warmups", "0"], b'{"SECRET-RAW":true}')]
        for args, raw in cases:
            with self.subTest(args=args):
                result = subprocess.run([sys.executable, "-B", str(SCRIPT), *args], input=raw,
                                        capture_output=True, timeout=20, check=False)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertEqual(json.loads(result.stderr)["result"], "FAIL")
                self.assertNotIn(b"SECRET-RAW", result.stderr)


if __name__ == "__main__":
    unittest.main()
