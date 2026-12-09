#!/usr/bin/env python3
"""Replay a whole bounded capture set; print only aggregate evidence and hashes."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time
from typing import Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from elf_protocol import ELFError  # noqa: E402
from elf_protocol import notion_capture_set as adapter  # noqa: E402
from elf_protocol import notion_snapshot as snapshot  # noqa: E402

PROFILE = "ELF-NOTION-CAPTURE-SET-REPLAY-1"
DOMAIN = b"ELF-NOTION-CAPTURE-SET-REPLAY-1\x00"
CODE_FILES = ("elf_protocol/core.py", "elf_protocol/notion_snapshot.py",
              "elf_protocol/notion_capture_set.py", "scripts/benchmark_notion_set.py")


class BenchmarkError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _build(raw: bytes) -> adapter.CaptureSet:
    try:
        return adapter.build_capture_set(raw)
    except ELFError as exc:
        raise BenchmarkError("capture_set_rejected") from exc


def _mutation_control(raw: bytes, baseline: adapter.CaptureSet) -> str:
    value = json.loads(raw)
    target = value["entities"][-1]
    content = target["content"]
    target["content"] = ("y" if content.startswith("x") else "x") + content[1:]
    changed = _build(snapshot.encode(value))
    old_sequence, _ = next((i, p) for i, p in enumerate(baseline.parts, 1)
                           if any(e.source_id == target["id"] for e in p.entities))
    new_part = next(p for p in changed.parts if any(e.source_id == target["id"] for e in p.entities))
    files = baseline.file_map()
    prefix = f"part-{old_sequence:05d}"
    try:
        snapshot.verify_snapshot_bundle(new_part, files[prefix + ".manifest.jsonl"],
                                        files[prefix + ".plan.json"])
    except ELFError as exc:
        if exc.code == "notion_manifest_mismatch":
            return exc.code
        raise BenchmarkError("mutation_control_wrong_rejection") from exc
    raise BenchmarkError("mutation_control_failed")


def benchmark(raw: bytes, *, repetitions: int = 30, warmups: int = 2,
              fresh_processes: bool = True) -> dict[str, object]:
    if (type(repetitions) is not int or not 1 <= repetitions <= 10000
            or type(warmups) is not int or not 0 <= warmups <= 100
            or type(fresh_processes) is not bool):
        raise BenchmarkError("invalid_options")
    baseline = _build(raw)
    samples = []
    for trial in range(warmups + repetitions):
        started = time.perf_counter_ns()
        current = _build(raw)
        try:
            adapter.verify_files(baseline, current.file_map())
        except ELFError as exc:
            raise BenchmarkError("whole_set_replay_mismatch") from exc
        elapsed = time.perf_counter_ns() - started
        if trial >= warmups:
            samples.append(elapsed)
    mutation = _mutation_control(raw, baseline)
    seeds: list[str] = []
    if fresh_processes:
        for seed in ("0", "1"):
            result = subprocess.run(
                [sys.executable, "-B", "-m", "elf_protocol.notion_capture_set", "index", "-"],
                input=raw, capture_output=True, cwd=ROOT,
                env={**os.environ, "PYTHONHASHSEED": seed}, check=False)
            if result.returncode != 0 or result.stdout != baseline.index_bytes or result.stderr:
                raise BenchmarkError("fresh_process_index_mismatch")
            seeds.append(seed)
    report = json.loads(baseline.report_bytes)
    file_hashes = [{"path": name, "bytes": len(data), "sha256": snapshot.sha256(data)}
                   for name, data in baseline.files]
    evidence = {
        "profile": PROFILE, "result": "PASS",
        "scope": "complete frozen capture-set byte replay; no source-prose execution",
        "source_sha256": baseline.source_sha256,
        "canonical_source_sha256": baseline.canonical_sha256,
        "index_sha256": snapshot.sha256(baseline.index_bytes),
        "artifact_inventory_sha256": snapshot.sha256(snapshot.encode(file_hashes)),
        "artifacts": file_hashes, "entity_count": baseline.entity_count,
        "part_count": len(baseline.parts), "measured_repetitions": repetitions,
        "warmups": warmups, "fresh_process_index_hash_seeds": seeds,
        "mutation_control": {"result": "PASS", "rejection": mutation},
        "coverage": {
            "expected_entity_count": report["expected_entity_count"],
            "missing_entity_count": len(report["missing_ids"]),
            "undeclared_entity_count": len(report["undeclared_ids"]),
            "dangling_child_count": len(report["dangling_child_ids"]),
            "fragment_outcomes": dict(sorted(Counter(f["status"] for f in report["fragments"]).items())),
            "blocker_counts": dict(sorted(Counter(
                reason for f in report["fragments"] for reason in f["blockers"]).items())),
            "declared_scope_ready": report["declared_scope_ready"],
            "entire_workspace_coverage_verified": False,
            "full_use_case_publication_ready": False},
        "implementation_files": [{"path": name, "sha256": snapshot.sha256((ROOT / name).read_bytes())}
                                 for name in CODE_FILES],
        "model_inference_rerun": False}
    ordered = sorted(samples)
    return {"evidence": evidence,
            "evidence_sha256": hashlib.sha256(DOMAIN + snapshot.encode(evidence)).hexdigest(),
            "observations": {
                "runtime": {"python": platform.python_version(),
                            "implementation": platform.python_implementation(),
                            "system": platform.system(), "machine": platform.machine()},
                "timing_ns": {"median": statistics.median(samples),
                              "p95": ordered[math.ceil(0.95 * len(ordered)) - 1],
                              "minimum": ordered[0], "maximum": ordered[-1]},
                "timing_scope": "validate source, partition, build all artifacts and compare all bytes"}}


class _Parser(argparse.ArgumentParser):
    def error(self, _message: str) -> None:
        raise BenchmarkError("invalid_arguments")


def main(argv: Sequence[str] | None = None) -> int:
    try:
        parser = _Parser(description=__doc__)
        parser.add_argument("source")
        parser.add_argument("--repetitions", type=int, default=30)
        parser.add_argument("--warmups", type=int, default=2)
        args = parser.parse_args(argv)
        raw = snapshot._read(args.source, adapter.MAX_SOURCE_BYTES)
        result = benchmark(raw, repetitions=args.repetitions, warmups=args.warmups)
        sys.stdout.buffer.write(snapshot.encode(result))
        return 0
    except (BenchmarkError, ELFError) as exc:
        code = exc.code if isinstance(exc, BenchmarkError) else "capture_set_rejected"
        sys.stderr.buffer.write(snapshot.encode({"profile": PROFILE, "result": "FAIL",
                                                "error": {"code": code}}))
        return 2
    except OSError:
        sys.stderr.buffer.write(snapshot.encode({"profile": PROFILE, "result": "FAIL",
                                                "error": {"code": "io_error"}}))
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
