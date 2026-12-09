"""Benchmark gates must fail on changed bytes, accepted bad tails and prefixes."""

from __future__ import annotations

from dataclasses import replace
import json
import subprocess
import unittest
from unittest.mock import patch

from scripts import benchmark_replay as benchmark


class ReplayBenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = benchmark.default_cases()
        cls.valid = cls.cases[0]
        cls.invalid = next(c for c in cls.cases if c.label == "bad-final-json")

    def test_full_corpus_rejects_malformed_inputs_and_matches_fixed_vector(self) -> None:
        report = benchmark.run_benchmark(self.cases, trials=1, warmup=0)
        evidence = report["deterministic_evidence"]
        self.assertEqual(len(evidence["accepted"]), 6)
        self.assertEqual(len(evidence["rejected"]), 12)
        self.assertEqual(evidence["fresh_process_checks"], 72)
        self.assertTrue(evidence["accepted"][0]["fixed_vector_checked"])
        self.assertEqual(evidence["hash_seeds_checked"], [0, 1])
        unicode_cases = evidence["accepted"][1:3]
        self.assertEqual(unicode_cases[0]["canonical_sha256"], unicode_cases[1]["canonical_sha256"])
        self.assertNotEqual(unicode_cases[0]["source_sha256"], unicode_cases[1]["source_sha256"])
        self.assertNotEqual(unicode_cases[0]["plan_sha256"], unicode_cases[1]["plan_sha256"])

    def test_replay_byte_mutation_cannot_return_pass(self) -> None:
        capture = benchmark._capture
        calls = 0

        def mutated(case):
            nonlocal calls
            calls += 1
            canonical, plan, identity, timing = capture(case)
            if calls > 1:
                plan += b" "
            return canonical, plan, identity, timing

        with patch.object(benchmark, "_capture", side_effect=mutated):
            with self.assertRaises(benchmark.BenchmarkFailure) as caught:
                benchmark.run_benchmark([self.valid], trials=1, warmup=0, check_cli=False)
        self.assertEqual(caught.exception.code, "replay_mismatch")

    def test_changed_fixed_vector_rejected_before_measurement(self) -> None:
        changed = replace(self.valid, expected_plan=self.valid.expected_plan + b" ")
        with self.assertRaises(benchmark.BenchmarkFailure) as caught:
            benchmark.run_benchmark([changed], trials=1, warmup=0, check_cli=False)
        self.assertEqual(caught.exception.code, "fixed_vector_changed")

    def test_invalid_acceptance_is_a_failure(self) -> None:
        with patch.object(benchmark, "load_manifest", return_value=object()):
            with self.assertRaises(benchmark.BenchmarkFailure) as caught:
                benchmark.run_benchmark([self.invalid], trials=1, warmup=0, check_cli=False)
        self.assertEqual(caught.exception.code, "invalid_case_accepted")

    def test_invalid_cli_prefix_is_a_failure_even_with_rejection_status(self) -> None:
        result = subprocess.CompletedProcess([], 2, b"accepted-prefix", b'{"error":{"code":"invalid_json"}}')
        with patch.object(benchmark.subprocess, "run", return_value=result):
            with self.assertRaises(benchmark.BenchmarkFailure) as caught:
                benchmark.run_benchmark([self.invalid], trials=1, warmup=0)
        self.assertEqual(caught.exception.code, "invalid_cli_exposed_output")

    def test_fresh_process_different_output_is_a_failure(self) -> None:
        result = subprocess.CompletedProcess([], 0, b"wrong canonical output", b"")
        with patch.object(benchmark.subprocess, "run", return_value=result):
            with self.assertRaises(benchmark.BenchmarkFailure) as caught:
                benchmark.run_benchmark([self.valid], trials=1, warmup=0)
        self.assertEqual(caught.exception.code, "fresh_process_mismatch")

    def test_time_and_environment_do_not_change_evidence_identity(self) -> None:
        reports = []
        for multiplier, system in ((1, "system-a"), (1000, "system-b")):
            ticks = iter(range(0, 1000000, multiplier))
            with patch.object(benchmark.time, "perf_counter_ns", side_effect=lambda: next(ticks)):
                with patch.object(benchmark.platform, "system", return_value=system):
                    reports.append(benchmark.run_benchmark([self.valid], trials=2, warmup=0, check_cli=False))
        self.assertEqual(reports[0]["deterministic_evidence_sha256"], reports[1]["deterministic_evidence_sha256"])
        self.assertNotEqual(reports[0]["measurements"], reports[1]["measurements"])
        self.assertNotEqual(reports[0]["environment"], reports[1]["environment"])

    def test_reports_omit_source_text_and_user_paths(self) -> None:
        record = benchmark._record("private-id", notes="private-marker-6c47f9")
        case = benchmark.Case("external-0001", benchmark.json_bytes(record))
        report = benchmark.run_benchmark([case], trials=1, warmup=0, check_cli=False)
        serialized = json.dumps(report)
        self.assertNotIn("private-marker-6c47f9", serialized)
        self.assertNotIn("private-id", serialized)
        self.assertNotIn(str(benchmark.ROOT), serialized)
        self.assertEqual(report["deterministic_evidence"]["fresh_process_checks"], 0)

    def test_corpus_changes_change_identity_and_trial_bounds_fail(self) -> None:
        original = benchmark.run_benchmark([self.valid], trials=1, warmup=0, check_cli=False)
        extra = benchmark.Case("additional", benchmark.json_bytes(benchmark._record("SYNTHETIC-99")))
        changed = benchmark.run_benchmark([self.valid, extra], trials=1, warmup=0, check_cli=False)
        self.assertNotEqual(original["deterministic_evidence"]["corpus_sha256"],
                            changed["deterministic_evidence"]["corpus_sha256"])
        for trials in (0, True, 10001):
            with self.assertRaises(ValueError):
                benchmark.run_benchmark([self.valid], trials=trials)
        with self.assertRaises(ValueError):
            benchmark.run_benchmark([self.valid, self.valid])


if __name__ == "__main__":
    unittest.main()
