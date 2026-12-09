#!/usr/bin/env python3
"""Benchmark bounded ELF intake and replay; do not execute manifest directives.

Only hashes, byte counts, synthetic case labels and aggregate measurements leave
this process. Timings and environment metadata are outside the deterministic
evidence digest. A pass is an observed replay result, not a model-output proof.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import statistics
import subprocess
import sys
import time
from typing import Sequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from elf_protocol import (  # noqa: E402
    CANONICALIZATION, DEFAULT_LIMITS, PLAN_SCHEMA, PROFILE,
    ELFError, load_manifest, plan_bytes, verify_plan,
)

REPORT_SCHEMA = "ELF-REPLAY-BENCHMARK-1"
EVIDENCE_DOMAIN = b"ELF-REPLAY-EVIDENCE-1\x00"
CORPUS_DOMAIN = b"ELF-REPLAY-CORPUS-1\x00"


class BenchmarkFailure(ValueError):
    """A safe diagnostic: never include raw source strings or user paths."""

    def __init__(self, code: str, case: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.case = case


@dataclass(frozen=True)
class Case:
    label: str
    source: bytes
    expected_error: str | None = None
    expected_canonical: bytes | None = None
    expected_plan: bytes | None = None

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", self.label):
            raise ValueError("case labels must be bounded ASCII identifiers")
        if type(self.source) is not bytes:
            raise TypeError("case source must be immutable bytes")
        if (self.expected_canonical is None) != (self.expected_plan is None):
            raise ValueError("fixed expectations must include both output artifacts")
        if self.expected_error is not None and self.expected_plan is not None:
            raise ValueError("a rejected case cannot have output expectations")


def json_bytes(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _record(module_id: str, **changes: str) -> dict[str, str]:
    result = {"schema": "ESF-2026-GEN-V3", "module_id": module_id,
              "vector_type": "benchmark_fixture", "status": "CRYSTALLINE",
              "directive": "BENCH-01 for Fixture Agent: Verify this synthetic artifact."}
    result.update(changes)
    return result


def default_cases() -> tuple[Case, ...]:
    """Fixed golden, adversarial text, scaling input and malformed-tail corpus."""
    fixed = ROOT / "tests" / "golden"
    simple = json_bytes(_record("SYNTHETIC-01"))
    unicode_record = _record("SYNTHETIC-02", notes='é e\u0301 Ω 🚀 \u2028 \u2029 <>& / " \\ \t\n')
    literal = json_bytes(unicode_record)
    escaped = (json.dumps(dict(reversed(list(unicode_record.items()))),
                          ensure_ascii=True) + "\r\n").encode("ascii")
    invalid = (
        ("bad-final-json", simple + b'{"schema":'),
        ("duplicate-module", simple + simple),
        ("duplicate-key", simple.replace(b'"schema":', b'"schema":"ignored","schema":')),
        ("escaped-duplicate-key", simple.replace(b'"schema":', b'"sch\\u0065ma":"ignored","schema":')),
        ("blank-final-record", simple + b"\n"),
        ("invalid-utf8-tail", simple + b"\xff"),
        ("unsupported-status", simple.replace(b"CRYSTALLINE", b"DRAFT")),
        ("missing-directive", json_bytes({k: v for k, v in _record("SYNTHETIC-01").items() if k != "directive"})),
        ("non-finite-field", simple.replace(b'"CRYSTALLINE"', b"NaN")),
        ("nested-field", simple.replace(b'"CRYSTALLINE"', b"{}")),
        ("lone-surrogate", simple.replace(b'"CRYSTALLINE"', b'"\\ud800"')),
        ("unknown-field", simple.replace(b"{", b'{"unexpected":"value",', 1)),
    )
    error_codes = (
        "invalid_json", "duplicate_module_id", "duplicate_key", "duplicate_key",
        "blank_record", "invalid_utf8", "unsupported_status", "missing_field",
        "non_finite_number", "nested_value", "invalid_unicode", "unknown_field",
    )
    valid = (
        Case("fixed-conformance", (ROOT / "examples" / "conformance.jsonl").read_bytes(),
             expected_canonical=(fixed / "conformance.canonical.jsonl").read_bytes(),
             expected_plan=(fixed / "conformance.plan.json").read_bytes()),
        Case("unicode-literal", literal),
        Case("unicode-escaped-crlf", escaped),
        Case("no-final-lf", simple.rstrip(b"\n")),
        Case("empty-notes", json_bytes(_record("SYNTHETIC-03", notes=""))),
        Case("bulk-1000", b"".join(json_bytes(_record(f"SYNTHETIC-{i:04d}")) for i in range(1000))),
    )
    return valid + tuple(Case(label, raw, code) for (label, raw), code in zip(invalid, error_codes))


def _capture(case: Case) -> tuple[bytes, bytes, dict[str, object], dict[str, int]]:
    start = time.perf_counter_ns()
    manifest = load_manifest(case.source)
    parsed = time.perf_counter_ns()
    plan = plan_bytes(manifest)
    planned = time.perf_counter_ns()
    if verify_plan(manifest, plan) is not True:
        raise BenchmarkFailure("plan_verification_failed", case.label)
    verified = time.perf_counter_ns()
    identity = {"label": case.label, "source_bytes": len(case.source),
                "source_sha256": sha256(case.source),
                "canonical_bytes": len(manifest.canonical_bytes),
                "canonical_sha256": manifest.canonical_sha256,
                "plan_bytes": len(plan), "plan_sha256": sha256(plan),
                "fragment_count": len(manifest.fragments)}
    timings = {"validate_canonicalize_ns": parsed - start,
               "plan_ns": planned - parsed, "verify_plan_ns": verified - planned,
               "total_ns": verified - start}
    return manifest.canonical_bytes, plan, identity, timings


def _require_rejection(case: Case) -> dict[str, object]:
    try:
        load_manifest(case.source)
    except ELFError as exc:
        if exc.code != case.expected_error:
            raise BenchmarkFailure("rejection_code_changed", case.label) from exc
        return exc.as_dict()
    raise BenchmarkFailure("invalid_case_accepted", case.label)


def _cli_check(case: Case, canonical: bytes | None, plan: bytes | None) -> int:
    checks = 0
    for seed in ("0", "1"):
        environment = dict(os.environ, PYTHONHASHSEED=seed, PYTHONUTF8="1",
                           PYTHONDONTWRITEBYTECODE="1")
        for command, expected in (("canonicalize", canonical), ("plan", plan)):
            result = subprocess.run(
                [sys.executable, "-B", "-m", "elf_protocol", command, "-"],
                input=case.source, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                cwd=ROOT, env=environment, timeout=30, check=False,
            )
            if case.expected_error is None:
                if result.returncode != 0 or result.stderr or result.stdout != expected:
                    raise BenchmarkFailure("fresh_process_mismatch", case.label)
            else:
                if result.returncode != 2 or result.stdout:
                    raise BenchmarkFailure("invalid_cli_exposed_output", case.label)
                try:
                    error = json.loads(result.stderr)["error"]["code"]
                except (ValueError, KeyError, TypeError) as exc:
                    raise BenchmarkFailure("invalid_cli_diagnostic", case.label) from exc
                if error != case.expected_error:
                    raise BenchmarkFailure("invalid_cli_error_changed", case.label)
            checks += 1
    return checks


def _measurement(samples: list[int]) -> dict[str, object]:
    ordered = sorted(samples)
    median = statistics.median(ordered)
    return {"samples": len(samples), "min_ns": ordered[0], "p50_ns": median,
            "p95_ns": ordered[math.ceil(len(ordered) * 0.95) - 1],
            "mad_ns": statistics.median(abs(v - median) for v in ordered),
            "samples_ns": samples}


def run_benchmark(cases: Sequence[Case], *, trials: int = 30, warmup: int = 2,
                  check_cli: bool = True) -> dict[str, object]:
    """Return a report only after all complete snapshots and rejection checks pass."""
    if type(trials) is not int or not 1 <= trials <= 10000:
        raise ValueError("trials must be an integer from 1 through 10000")
    if type(warmup) is not int or not 0 <= warmup <= 100:
        raise ValueError("warmup must be an integer from 0 through 100")
    cases = tuple(cases)
    if not cases or len({case.label for case in cases}) != len(cases):
        raise ValueError("cases must be nonempty with unique labels")
    corpus = [{"label": c.label, "source_sha256": sha256(c.source),
               "expected_error": c.expected_error} for c in cases]
    accepted: list[dict[str, object]] = []
    rejected: list[dict[str, object]] = []
    measurements: list[dict[str, object]] = []
    process_checks = 0
    for case in cases:
        if case.expected_error is not None:
            diagnostic = _require_rejection(case)
            for _ in range(warmup + trials):
                if _require_rejection(case) != diagnostic:
                    raise BenchmarkFailure("rejection_diagnostic_changed", case.label)
            if check_cli:
                process_checks += _cli_check(case, None, None)
            rejected.append({"label": case.label, "source_bytes": len(case.source),
                             "source_sha256": sha256(case.source),
                             "error_code": case.expected_error,
                             "api_rejections": 1 + warmup + trials,
                             "cli_no_prefix_checks": 4 if check_cli else 0})
            continue
        canonical, plan, identity, _ = _capture(case)
        if case.expected_canonical is not None and (
            canonical != case.expected_canonical or plan != case.expected_plan
        ):
            raise BenchmarkFailure("fixed_vector_changed", case.label)
        samples: dict[str, list[int]] = {}
        for index in range(warmup + trials):
            next_canonical, next_plan, next_identity, timings = _capture(case)
            if (next_canonical, next_plan, next_identity) != (canonical, plan, identity):
                raise BenchmarkFailure("replay_mismatch", case.label)
            if index >= warmup:
                for key, value in timings.items():
                    samples.setdefault(key, []).append(value)
        if check_cli:
            process_checks += _cli_check(case, canonical, plan)
        accepted.append({**identity, "api_replays": warmup + trials,
                         "fixed_vector_checked": case.expected_plan is not None,
                         "fresh_process_output_checks": 4 if check_cli else 0})
        measurements.append({"label": case.label,
                             "phases": {k: _measurement(v) for k, v in samples.items()}})
    code_hashes = {path: sha256((ROOT / path).read_bytes()) for path in (
        "elf_protocol/core.py", "elf_protocol/__main__.py", "scripts/benchmark_replay.py")}
    evidence = {"schema": REPORT_SCHEMA, "validation_profile": PROFILE,
                "canonicalization": CANONICALIZATION, "plan_schema": PLAN_SCHEMA,
                "source_code_sha256": code_hashes, "trials": trials, "warmup": warmup,
                "corpus_sha256": sha256(CORPUS_DOMAIN + json_bytes(corpus)),
                "accepted": accepted, "rejected": rejected,
                "fresh_process_checks": process_checks,
                "hash_seeds_checked": [0, 1] if check_cli else [],
                "verdict": "PASS"}
    return {"report_schema": REPORT_SCHEMA,
            "claim": "Observed deterministic ELF intake, canonicalization and non-executing plan replay.",
            "excluded_claims": ["model_inference_replay", "generated_artifact_reproducibility",
                                "cross_hardware_replay", "source_authentication"],
            "deterministic_evidence": evidence,
            "deterministic_evidence_sha256": sha256(EVIDENCE_DOMAIN + json_bytes(evidence)),
            "environment": {"python_version": platform.python_version(),
                            "python_implementation": platform.python_implementation(),
                            "system": platform.system(), "release": platform.release(),
                            "machine": platform.machine()},
            "measurement_notes": {"clock": "perf_counter_ns",
                                  "p95": "nearest-rank", "mad": "median absolute deviation",
                                  "timings_in_evidence_digest": False,
                                  "environment_in_evidence_digest": False,
                                  "performance_threshold_enforced": False},
            "measurements": measurements}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=30)
    parser.add_argument("--warmup", type=int, default=2)
    parser.add_argument("--manifest", action="append", default=[],
                        help="Append a manifest snapshot; report only ordinal label, hashes and sizes.")
    args = parser.parse_args(argv)
    try:
        cases = list(default_cases())
        for index, filename in enumerate(args.manifest, 1):
            with open(filename, "rb") as stream:
                raw = stream.read(DEFAULT_LIMITS.max_manifest_bytes + 1)
            if len(raw) > DEFAULT_LIMITS.max_manifest_bytes:
                raise BenchmarkFailure("input_too_large", f"external-{index:04d}")
            cases.append(Case(f"external-{index:04d}", raw))
        report = run_benchmark(cases, trials=args.trials, warmup=args.warmup)
        sys.stdout.buffer.write(json_bytes(report))
        return 0
    except (BenchmarkFailure, ELFError) as exc:
        sys.stderr.buffer.write(json_bytes({"ok": False, "error": exc.code,
                                           "case": getattr(exc, "case", None)}))
        return 2
    except (OSError, ValueError, subprocess.SubprocessError):
        sys.stderr.buffer.write(json_bytes({"ok": False, "error": "benchmark_failed"}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
