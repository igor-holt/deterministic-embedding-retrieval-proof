"""Benchmark the public CLI, including process startup, on the bundled two-fragment fixture."""
import hashlib
import json
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import tempfile
import time

root = Path(__file__).resolve().parents[1]
manifest = root / "examples/receiver/manifest.jsonl"


def run(*args):
    return subprocess.check_output([sys.executable, "-B", root / "elfctl", *args])


def main():
    run("capabilities")
    baseline = run("manifest", "plan", manifest)
    times = []
    for _ in range(30):
        start = time.perf_counter_ns()
        output = run("manifest", "plan", manifest)
        times.append(time.perf_counter_ns() - start)
        if output != baseline:
            raise RuntimeError("plan changed")
    with tempfile.TemporaryDirectory() as tmp:
        plan = Path(tmp) / "plan.json"
        plan.write_bytes(output)
        run("manifest", "verify", manifest, plan)
        inputs = ["--input", f"artifact={manifest.parent}/artifact.txt",
                  "--input", f"expected={manifest.parent}/expected.txt"]
        bindings = Path(tmp) / "bindings.json"
        bindings.write_bytes(run("receiver", "bind", manifest, plan, *inputs,
                                 "--fragment", "ART-01=expected,artifact",
                                 "--fragment", "ART-02=expected,artifact"))
        preflight = json.loads(run("receiver", "preflight", manifest, plan, bindings, *inputs))
    print(json.dumps({"python": platform.python_version(), "platform": platform.platform(),
                      "samples_ns": times, "median_ns": statistics.median(times),
                      "warmups": 1, "plan_sha256": hashlib.sha256(output).hexdigest(),
                      "preflight": preflight, "workload": "two-fragment plan including CLI startup"}))


if __name__ == "__main__":
    main()
