"""Run the synthetic unit tests offline and retain their exact report."""
from __future__ import annotations
import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run_experiment import NetworkGuard
from replay import runtime_record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE / "evidence")
    args = parser.parse_args()
    guard = NetworkGuard()
    guard.self_test()
    suite = unittest.defaultTestLoader.discover(str(HERE / "tests"), pattern="test_*.py")
    log = io.StringIO()
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
    guard.enforce()
    report = {
        "schema": "ELF-RETRIEVAL-UNIT-TESTS-1",
        "status": "PASS" if result.wasSuccessful() else "FAIL",
        "tests_run": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skipped": len(result.skipped),
        "expected_failures": len(result.expectedFailures),
        "unexpected_successes": len(result.unexpectedSuccesses),
        "native_rust_tests_executed": False,
        "runtime": runtime_record(),
        "parent_network_guard": guard.record(),
        "test_sources": {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted((HERE / "tests").glob("test_*.py"))
        },
    }
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "unit_tests.log").write_text(log.getvalue(), encoding="utf-8")
    (args.output / "unit_tests.json").write_text(
        json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(log.getvalue(), end="")
    print(json.dumps({"status": report["status"], "tests_run": result.testsRun,
                      "failures": report["failures"], "errors": report["errors"]}))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
