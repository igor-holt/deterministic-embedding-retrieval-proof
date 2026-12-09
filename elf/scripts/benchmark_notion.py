#!/usr/bin/env python3
"""Benchmark exact replay of one immutable Notion capture; emit hashes and counts.

No source content is written or printed. Timing and runtime observations are
separate from the deterministic evidence digest. The workload validates captured
bytes and produces non-executing ELF plans; it does not implement source prose,
run a model, prove workspace coverage, or authorize publication of source content.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
from typing import Any, Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from elf_protocol import ELFError  # noqa: E402
from elf_protocol import notion_snapshot as adapter  # noqa: E402


PROFILE = "ELF-NOTION-REPLAY-BENCHMARK-1"
EVIDENCE_DOMAIN = b"ELF-NOTION-REPLAY-BENCHMARK-1\x00"
CODE_FILES = ("elf_protocol/__init__.py", "elf_protocol/core.py",
              "elf_protocol/notion_snapshot.py", "scripts/benchmark_notion.py")
HASH_SEEDS = ("0", "1")
CLI_MODES = ("manifest", "plan")
BLOCKER_CODES = frozenset({"capture_truncated", "truncation_unknown", "unknown_blocks",
                           "block_coverage_unknown", "revision_unknown", "visibility_unknown"})


class BenchmarkError(Exception):
    """A fixed diagnostic code; never carries source text or child-process output."""
    def __init__(self, code: str, *, exit_code: int = 2):
        super().__init__(code)
        self.code, self.exit_code = code, exit_code

    def diagnostic(self) -> dict[str, object]:
        return {"result": "FAIL", "profile": PROFILE, "error": {"code": self.code}}


@dataclass(frozen=True)
class _Bundle:
    snapshot: adapter.Snapshot
    canonical: bytes
    manifest: bytes
    plan: bytes


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _encode(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode("utf-8")


def _validate_options(repetitions: int, warmups: int) -> None:
    if type(repetitions) is not int or not 1 <= repetitions <= 10000:
        raise BenchmarkError("invalid_repetitions")
    if type(warmups) is not int or not 0 <= warmups <= 100:
        raise BenchmarkError("invalid_warmups")


def _read_once(path: str) -> bytes:
    try:
        if path == "-":
            raw = sys.stdin.buffer.read(adapter.MAX_SNAPSHOT_BYTES + 1)
        else:
            with open(path, "rb") as source:
                raw = source.read(adapter.MAX_SNAPSHOT_BYTES + 1)
    except OSError as exc:
        raise BenchmarkError("input_io_error", exit_code=3) from exc
    if len(raw) > adapter.MAX_SNAPSHOT_BYTES:
        raise BenchmarkError("snapshot_too_large")
    return raw


def _one_run(raw: bytes) -> _Bundle:
    try:
        snapshot = adapter.load_snapshot(raw)
        manifest = adapter.manifest_bytes(snapshot)
        plan = adapter.snapshot_plan_bytes(snapshot)
        if adapter.verify_snapshot_bundle(snapshot, manifest, plan) is not True:
            raise BenchmarkError("bundle_verification_failed")
        return _Bundle(snapshot, snapshot.canonical_bytes, manifest, plan)
    except ELFError as exc:
        # Do not forward diagnostics that might later acquire source identifiers.
        raise BenchmarkError("snapshot_or_bundle_rejected") from exc


def _same_bytes(left: _Bundle, right: _Bundle) -> None:
    if not (left.canonical == right.canonical and left.manifest == right.manifest
            and left.plan == right.plan):
        raise BenchmarkError("replay_drift")


def _code_hashes() -> dict[str, str]:
    try:
        return {name: _sha((ROOT / name).read_bytes()) for name in CODE_FILES}
    except OSError as exc:
        raise BenchmarkError("code_identity_unavailable", exit_code=3) from exc


def _fresh_cli(raw: bytes, mode: str, hash_seed: str) -> bytes:
    if mode not in CLI_MODES or hash_seed not in HASH_SEEDS:
        raise BenchmarkError("invalid_child_configuration")
    environment = os.environ.copy()
    environment["PYTHONHASHSEED"] = hash_seed
    environment["PYTHONPATH"] = str(ROOT)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        result = subprocess.run(
            [sys.executable, "-B", "-m", "elf_protocol.notion_snapshot", mode, "-"],
            input=raw, capture_output=True, cwd=ROOT, env=environment, timeout=120,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BenchmarkError("fresh_cli_unavailable", exit_code=3) from exc
    if result.returncode != 0 or result.stderr:
        raise BenchmarkError("fresh_cli_failed")
    # Both adapter outputs have an explicit 64 MiB ceiling.
    if len(result.stdout) > adapter.MAX_SNAPSHOT_BYTES:
        raise BenchmarkError("fresh_cli_output_too_large")
    return result.stdout


def _negative_control(baseline: _Bundle) -> None:
    # Change a captured body only in memory. Replacing its first character also
    # keeps a maximum-length nonempty body within the existing byte limit.
    data = json.loads(baseline.canonical)
    content = data["entities"][0]["content"]
    data["entities"][0]["content"] = (("B" if content.startswith("A") else "A")
                                        + content[1:]) if content else "A"
    try:
        changed = adapter.load_snapshot(adapter.encode(data))
    except ELFError as exc:
        raise BenchmarkError("negative_control_invalid") from exc
    if (changed.canonical_bytes == baseline.canonical
            or changed.canonical_sha256 == baseline.snapshot.canonical_sha256):
        raise BenchmarkError("negative_control_unchanged")
    try:
        adapter.verify_snapshot_bundle(changed, baseline.manifest, baseline.plan)
    except ELFError as exc:
        if exc.code == "notion_manifest_mismatch":
            return
        raise BenchmarkError("negative_control_wrong_rejection") from exc
    raise BenchmarkError("negative_control_failed")


def _scope_counts(snapshot: adapter.Snapshot) -> tuple[dict[str, object], dict[str, object]]:
    capture = adapter.capture_report(snapshot)
    boolean_keys = (
        "inventory_matches", "inventory_complete_asserted", "capture_metadata_complete",
        "declared_scope_ready", "entire_workspace_coverage_verified",
        "public_content_scope_clear", "full_use_case_publication_ready",
    )
    if any(type(capture.get(key)) is not bool for key in boolean_keys):
        raise BenchmarkError("scope_gate_invalid")
    # This benchmark cannot elevate a future adapter's coverage assertion into
    # independent workspace verification or a publication approval.
    if (capture["entire_workspace_coverage_verified"] is not False
            or capture["full_use_case_publication_ready"] is not False):
        raise BenchmarkError("unsupported_scope_assertion")
    blockers: Counter[str] = Counter()
    for fragment in capture["fragments"]:
        for reason in fragment["blockers"]:
            if reason not in BLOCKER_CODES:
                raise BenchmarkError("scope_gate_invalid")
            blockers[reason] += 1
    counts: dict[str, object] = {
        "captured_entities": len(snapshot.entities), "expected_entities": len(snapshot.expected_ids),
        "captured_content_utf8_bytes": sum(len(e.content.encode("utf-8")) for e in snapshot.entities),
        "entity_kinds": dict(sorted(Counter(e.kind for e in snapshot.entities).items())),
        "visibility_categories": dict(sorted(Counter(e.visibility or "unknown" for e in snapshot.entities).items())),
        "missing_expected_entities": len(capture["missing_ids"]),
        "undeclared_entities": len(capture["undeclared_ids"]),
        "dangling_child_ids": len(capture["dangling_child_ids"]),
        "capture_limitations": len(snapshot.limitations),
        "capture_blocker_counts": dict(sorted(blockers.items())),
    }
    scope: dict[str, object] = {key: capture[key] for key in boolean_keys}
    scope.update({
        "scope_kind": snapshot.scope_kind,
        "declared_capture_state": "ready" if capture["declared_scope_ready"] else "incomplete_or_unverified",
        "workspace_coverage_state": "unverified",
        "publication_state": "blocked", "publication_blocked": True,
        "workspace_app_implementation_verified": False,
    })
    return counts, scope


def _timings(samples: list[int], source_bytes: int) -> dict[str, object]:
    ordered = sorted(samples)
    count, total = len(samples), sum(samples)
    median = ordered[count // 2] if count % 2 else (ordered[count // 2 - 1] + ordered[count // 2]) // 2
    return {
        "unit": "nanoseconds", "measured_runs": count, "samples": samples,
        "total": total, "minimum": ordered[0], "maximum": ordered[-1],
        "median_floor": median, "mean_floor": total // count,
        "p95_nearest_rank": ordered[(95 * count + 99) // 100 - 1],
        "input_bytes_per_second_floor": source_bytes * count * 1_000_000_000 // total if total else None,
    }


def benchmark_snapshot(raw: bytes, *, repetitions: int = 30, warmups: int = 2) -> dict[str, object]:
    """Replay one immutable byte snapshot; return only aggregate and hash evidence."""
    _validate_options(repetitions, warmups)
    if type(raw) is not bytes or len(raw) > adapter.MAX_SNAPSHOT_BYTES:
        raise BenchmarkError("invalid_snapshot_bytes")
    code_hashes = _code_hashes()
    baseline = _one_run(raw)
    counts, scope = _scope_counts(baseline.snapshot)
    for _ in range(warmups):
        _same_bytes(baseline, _one_run(raw))
    samples: list[int] = []
    for _ in range(repetitions):
        start = time.perf_counter_ns()
        current = _one_run(raw)
        elapsed = time.perf_counter_ns() - start
        _same_bytes(baseline, current)
        samples.append(elapsed)
    for seed in HASH_SEEDS:
        for mode in CLI_MODES:
            expected = baseline.manifest if mode == "manifest" else baseline.plan
            if _fresh_cli(raw, mode, seed) != expected:
                raise BenchmarkError("fresh_cli_drift")
    _negative_control(baseline)
    if _code_hashes() != code_hashes:
        raise BenchmarkError("code_changed_during_benchmark")
    evidence: dict[str, object] = {
        "profile": PROFILE, "result": "PASS", "workload": "captured_snapshot_to_verified_nonexecuting_bundle",
        "input": {"bytes": len(raw), "sha256": _sha(raw)},
        "outputs": {
            "canonical_snapshot": {"bytes": len(baseline.canonical), "sha256": _sha(baseline.canonical),
                                   "profile_domain_sha256": baseline.snapshot.canonical_sha256},
            "manifest": {"bytes": len(baseline.manifest), "sha256": _sha(baseline.manifest)},
            "plan": {"bytes": len(baseline.plan), "sha256": _sha(baseline.plan)},
        },
        "code_files_sha256": code_hashes,
        "code_identity_scope": "source_files_observed_before_and_after_run",
        "replay": {"baseline_runs": 1, "warmup_runs": warmups, "measured_runs": repetitions,
                   "compared_streams": ["canonical_snapshot", "manifest", "plan"], "mismatches": 0,
                   "fresh_cli_processes": len(HASH_SEEDS) * len(CLI_MODES),
                   "fresh_cli_hash_seeds": list(HASH_SEEDS), "fresh_cli_compared_streams": list(CLI_MODES)},
        "negative_control": {"captured_body_modified_in_memory": True, "original_manifest_rejected": True,
                             "rejection_code": "notion_manifest_mismatch", "source_written": False},
        "aggregate_counts": counts, "scope_gates": scope,
        "model_inference_rerun": False, "directives_executed": False,
    }
    return {
        "deterministic_evidence": evidence,
        "deterministic_evidence_sha256": _sha(EVIDENCE_DOMAIN + _encode(evidence)),
        "observations_excluded_from_evidence_digest": {
            "timing": _timings(samples, len(raw)),
            "runtime": {"python": platform.python_version(), "implementation": platform.python_implementation(),
                        "system": platform.system(), "machine": platform.machine()},
        },
    }


class _Parser(argparse.ArgumentParser):
    def error(self, _message: str) -> None:
        raise BenchmarkError("invalid_arguments")


def main(argv: Sequence[str] | None = None) -> int:
    parser = _Parser(description=__doc__)
    parser.add_argument("snapshot", help="bounded snapshot file, or - for stdin; never written")
    parser.add_argument("--repetitions", type=int, default=30)
    parser.add_argument("--warmups", type=int, default=2)
    try:
        args = parser.parse_args(argv)
        _validate_options(args.repetitions, args.warmups)
        raw = _read_once(args.snapshot)
        result = benchmark_snapshot(raw, repetitions=args.repetitions, warmups=args.warmups)
        sys.stdout.buffer.write(_encode(result))
        sys.stdout.buffer.flush()
        return 0
    except BenchmarkError as exc:
        sys.stderr.buffer.write(_encode(exc.diagnostic()))
        return exc.exit_code
    except OSError:
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
