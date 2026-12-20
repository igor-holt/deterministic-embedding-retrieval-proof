# Run ELF from an agent or CI job

ELF v0.1.0 reads ordered JSONL manifests and writes deterministic JSON plans. The bundled offline receiver verifies two declared byte inputs per fragment. Start in a fresh checkout with Python 3.11 or later. Review the [rights notice](../../LICENSE) before use.

```sh
python3 elf/elfctl capabilities
python3 elf/elfctl manifest validate elf/examples/receiver/manifest.jsonl
python3 elf/elfctl manifest plan elf/examples/receiver/manifest.jsonl > plan.json
python3 elf/elfctl manifest verify elf/examples/receiver/manifest.jsonl plan.json
python3 elf/elfctl receiver identity
python3 elf/scripts/benchmark_cli.py
```

The demo plan SHA-256 is `8e8f0a4e3758e587b59ff301db08a18da4a87205a6d255efc3d012ae836952ca`. The benchmark starts a process per trial, checks every plan against the warmup, then verifies the plan, binds both fragments and preflights the bundle. It writes a JSON receipt with individual timing observations.

For Linux execution follow the [journal create, inspect, resume and reconcile commands](RECEIVER_RECOVERY.md). For automation read the [capability inventory](../capabilities.json) and check the exit code before consuming stdout. See the [preview checks](../../VERIFICATION.md) for local results and exclusions.

For typed Notion snapshots, run `python3 elf/elfctl notion identity` and `python3 elf/elfctl notion result --help`. Read the per-fragment verdict after preflight to determine whether coverage is blocked.
