"""Whole-set benchmark controls, evidence scope and privacy tests."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from elf_protocol import notion_snapshot as n
from elf_protocol import notion_capture_set as s

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("benchmark_notion_set", ROOT / "scripts/benchmark_notion_set.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class CaptureSetBenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.value = json.loads((ROOT / "examples/notion-synthetic.snapshot.json").read_bytes())
        self.value["schema"] = s.SOURCE_SCHEMA
        self.raw = n.encode(self.value)

    def test_complete_replay_and_fresh_process_checks(self):
        result = runner.benchmark(self.raw, repetitions=2, warmups=1)
        evidence = result["evidence"]
        self.assertEqual(evidence["result"], "PASS")
        self.assertEqual(evidence["entity_count"], 3)
        self.assertEqual(evidence["fresh_process_index_hash_seeds"], ["0", "1"])
        self.assertEqual(evidence["mutation_control"]["rejection"], "notion_manifest_mismatch")
        self.assertFalse(evidence["model_inference_rerun"])
        self.assertFalse(evidence["coverage"]["full_use_case_publication_ready"])

    def test_observation_noise_does_not_change_evidence_identity(self):
        first = runner.benchmark(self.raw, repetitions=1, warmups=0, fresh_processes=False)
        with patch.object(runner.platform, "python_version", return_value="different-runtime"):
            second = runner.benchmark(self.raw, repetitions=1, warmups=0, fresh_processes=False)
        self.assertEqual(first["evidence"], second["evidence"])
        self.assertEqual(first["evidence_sha256"], second["evidence_sha256"])
        self.assertNotEqual(first["observations"]["runtime"], second["observations"]["runtime"])

    def test_private_source_strings_are_not_emitted(self):
        value = deepcopy(self.value)
        for entity in value["entities"]:
            entity["content"] = "PRIVATE-BODY-SENTINEL"
            entity["title"] = "PRIVATE-TITLE-SENTINEL"
            entity["url"] = "https://example.invalid/PRIVATE-URL-SENTINEL"
            entity["visibility"] = None
        result = runner.benchmark(n.encode(value), repetitions=1, warmups=0, fresh_processes=False)
        rendered = n.encode(result)
        self.assertNotIn(b"PRIVATE-", rendered)
        for entity in value["entities"]:
            self.assertNotIn(entity["id"].encode(), rendered)
        self.assertEqual(result["evidence"]["coverage"]["blocker_counts"]["visibility_unknown"], 3)

    def test_empty_body_mutation_control_is_valid(self):
        value = deepcopy(self.value)
        value["entities"][-1]["content"] = ""
        raw = n.encode(value)
        self.assertEqual(runner._mutation_control(raw, s.build_capture_set(raw)),
                         "notion_manifest_mismatch")

    def test_wrong_process_output_fails_instead_of_becoming_pass_evidence(self):
        completed = subprocess.CompletedProcess([], 0, b"wrong", b"")
        with patch.object(runner.subprocess, "run", return_value=completed):
            with self.assertRaisesRegex(runner.BenchmarkError, "fresh_process_index_mismatch"):
                runner.benchmark(self.raw, repetitions=1, warmups=0)

    def test_disabled_mutation_rejection_is_detected(self):
        with patch.object(runner.snapshot, "verify_snapshot_bundle", return_value=True):
            with self.assertRaisesRegex(runner.BenchmarkError, "mutation_control_failed"):
                runner.benchmark(self.raw, repetitions=1, warmups=0, fresh_processes=False)

    def test_invalid_options_and_source_rejected(self):
        for kwargs in ({"repetitions": 0}, {"repetitions": True}, {"warmups": -1},
                       {"fresh_processes": "yes"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(runner.BenchmarkError):
                runner.benchmark(self.raw, **kwargs)
        with self.assertRaises(runner.BenchmarkError):
            runner.benchmark(b"invalid", repetitions=1)

    def test_cli_invalid_source_emits_no_stdout_or_source_text(self):
        result = subprocess.run(
            [sys.executable, "-B", "scripts/benchmark_notion_set.py", "-", "--repetitions", "1"],
            input=b"PRIVATE-invalid-source", capture_output=True, cwd=ROOT)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")
        self.assertNotIn(b"PRIVATE", result.stderr)


if __name__ == "__main__":
    unittest.main()
