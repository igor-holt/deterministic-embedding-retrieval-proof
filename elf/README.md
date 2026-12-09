# ELF deterministic assurance integration

Reviewable implementation and benchmarks for **draft ELF v0.1.0**, record schema **ESF-2026-GEN-V3**. This extension adds strict whole-manifest validation, deterministic canonicalization and non-executing plans, an independent Go implementation, a Notion capture adapter, and pinned Hugging Face archive verification.

This repository is the benchmark integration home. It is not represented as the original ELF reference project's source repository. Existing benchmark artifacts and historical reports remain unchanged.

## What is implemented

| Component | Contract |
| --- | --- |
| Python core | Standard library only; bounded immutable input; reject the whole manifest on any invalid record |
| `ELF-STRICT-1` | Required fields, exact schema, unique IDs and JSON keys, CRYSTALLINE-only intake, explicit directive structure |
| `ELF-C14N-1` | Exact strings, preserved fragment order, compact sorted-key UTF-8 JSONL, separate source and content hashes |
| `ELF-PLAN-1` | Full original records and parsed directives, no clock/random values, complete-byte verification |
| Independent Go core | Matching validation/canonicalization/planning plus cross-language corpus checks |
| Notion adapter | Frozen connector-visible content and metadata bound into deterministic verification manifests; explicit coverage and privacy gates |
| Replay benchmark | Golden/adversarial/Unicode/1,000-fragment workloads, repeated trials and new-process hash-seed checks |
| HF archive verifier | Pinned file hashes, bounded pickle-free NPZ decoding, exact saved-vector equality and fresh retrieval/permutation checks |

The core does not dispatch agents or execute source prose. A hash proves byte identity, not author authentication, semantic adequacy, or reproducible model output. The only owner-defined fragment lifecycle state is `CRYSTALLINE`; proposed statuses and open owner decisions remain unresolved.

## Run

From this directory:

```bash
python3 -B -m elf_protocol validate examples/conformance.jsonl
python3 -B -m elf_protocol plan examples/conformance.jsonl
python3 -B -m elf_protocol verify examples/conformance.jsonl tests/golden/conformance.plan.json
python3 -B -m unittest discover -s tests -v
python3 -B scripts/check_golden.py
python3 -B scripts/benchmark_replay.py > replay-benchmark.json
```

CLI exit codes are 0 for success, 2 for validation/argument/mismatch failures, and 3 for I/O failures. Invalid manifests produce no stdout. Check the exit code before consuming a redirected output file.

### Notion sample

```bash
python3 -B -m elf_protocol.notion_snapshot validate examples/notion-synthetic.snapshot.json
python3 -B -m elf_protocol.notion_snapshot report examples/notion-synthetic.snapshot.json
python3 -B scripts/benchmark_notion.py examples/notion-synthetic.snapshot.json
```

The public sample is synthetic. Actual workspace captures and source-level reports remain private. This is a corpus capture and verification use case, not an assertion that every specification in a workspace has been implemented. See [the complete adapter contract](docs/NOTION_USE_CASE.md).

### Archived retrieval

```bash
python3 -B scripts/verify_hf_archive.py /path/to/pinned-public-npz-files
```

The optional offline runner uses NumPy. Its source contract pins [HF revision 2de315744e118112187bab768a1859b239c49cf8](https://huggingface.co/datasets/igorholt/deterministic-embedding-retrieval-proof/tree/2de315744e118112187bab768a1859b239c49cf8), four NPZ files, their exact sizes and SHA-256 hashes, model revision and engine commit. It performs 25 retrieval replays and 10 corpus permutations by default. It never downloads files, runs a model, or uses credentials. Numeric unit tests explicitly skip when NumPy is absent.

## Evidence and release boundary

Local executed evidence is recorded under `evidence/`; runtime and trial counts accompany each result. The current resource-hardening receipt records 160 passing tests on each of native CPython 3.12.16 and 3.13.5, including fresh-process decimal-limit checks. Earlier receipts remain historical results at their pinned code identities; see `resource-bounds-verification.json` and the `capture-set-hardened-python-*` reports for the latest adapter checks. Timings and environment metadata are separate from the deterministic evidence digest. The compatibility workflow must be assessed from actual job results at the tested commit.

The Notion adapter cannot infer unseen workspace pages, absent block metadata, or public permissions. Full workspace coverage, uploaded-file coverage, fresh model inference, actual Podman execution, authenticated bridges and final use-case publication have separate acceptance criteria. See [release gates](docs/RELEASE_GATES.md).

This extension does not upgrade historical two-pass model artifacts to the planned 10,000 fresh-inference result. The separate Gemini archive is explicitly synthetic and is not live API evidence.

## Documentation

- [Core conformance profiles](docs/CONFORMANCE.md)
- [Notion source bindings and coverage](docs/NOTION_USE_CASE.md)
- [Release gates and claim boundaries](docs/RELEASE_GATES.md)
- [Podman-only packaging](docs/PODMAN.md)
- [Independent Go implementation](go/README.md)

`CODEOWNERS` attributes the integration to `@igor-holt`. No new license grant or private-corpus redistribution permission is added by this extension; the repository's existing notice remains as published.

## Captures larger than one snapshot

Use the separately named capture-source and capture-set profiles in [NOTION_CAPTURE_SETS.md](docs/NOTION_CAPTURE_SETS.md). They retain the per-snapshot resource limits, preserve observed block entities, validate every part before writing, and bind the complete artifact inventory. The whole-set benchmark is scripts/benchmark_notion_set.py.
