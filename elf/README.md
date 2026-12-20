# ELF deterministic assurance integration

[ELF agent integration guide](docs/AGENT_QUICKSTART.md) · [Machine-readable CLI capabilities](capabilities.json) · [Receiver quickstart](docs/RECEIVER_RECOVERY.md)

Reviewable implementation and benchmarks for **draft ELF v0.1.0**, record schema **ESF-2026-GEN-V3**. This extension adds strict whole-manifest validation, deterministic canonicalization and non-executing plans, an independent Go implementation, a Notion capture adapter, pinned Hugging Face archive verification, and a pinned fresh integer-inference replay.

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
| Fresh inference verifier | Immutable pinned engine/model/corpus inputs, local-only model resolution, exact row-order restoration and full vector-byte comparison |
| Local receiver and recovery | Whole-context byte bindings, explicit trusted adapter identities, Linux locks/fsync and an independent committed-state anchor |
| Typed Notion receiver | Complete source/generated-artifact preflight, fixed per-entity verification outcomes and exact-result durable reconciliation |
| Podman receiver adapter | Fixed offline CLI routes, complete host admission, individual read-only inputs and separate private journal/anchor parents; actual container execution remains unverified |

The core does not dispatch agents or execute source prose. A hash proves byte identity, not author authentication, semantic adequacy, or reproducible model output. The only owner-defined fragment lifecycle state is `CRYSTALLINE`; proposed statuses and open owner decisions remain unresolved.

The current numeric-admission update removes Python integer-digit-setting
dependencies from manifest rejection and native Podman-info parsing. Its
combined suite passes **309 tests with zero skips per runtime**, and the
independent Go comparison passes all **297 exact canonical/plan/diagnostic
cases per runtime**. A new-core comparison preserves every byte of the saved
19,414-entity capture set. Accepted manifest bytes and authored order are
unchanged; receiver source identities change because the core's installed
bytes change. See [the complete evidence and journal compatibility boundary](docs/NUMERIC_ADMISSION.md).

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

### Fresh integer inference

The separate `scripts/verify_fresh_embeddings.py` runner executes the pinned integer engine on all 693 public corpus rows. Every engine, table, model, vocabulary, corpus and archive file must match its exact byte count and SHA-256 before engine execution. Inputs are captured into immutable bytes and private local copies; model resolution has no download fallback. See [the input pins, commands and execution boundary](docs/FRESH_INFERENCE.md).

Two complete Linux runs passed: CPython 3.12.16 / NumPy 2.3.5 with batch 32 in forward order, and CPython 3.13.5 / NumPy 2.2.4 with batch 16 in reverse order. Both reproduced all 693 × 384 int16 vector values and complete vector bytes. Their full deterministic evidence objects match. The application-level local resolver is not OS network isolation or a completed Podman deployment gate.

## Local receiver and recovery

`scripts/elf_receiver.py` provides explicit binding, preflight, create, resume,
inspect and reconciliation operations. The included adapter serves only the
exact `ELF Offline Artifact Verifier` target and compares explicitly bound
artifact bytes. All manifest, plan, external-input and implementation bindings
must validate before any callback. A pending intent blocks further dispatch;
reconciliation records an explicit terminal resolution without retrying it.

The local Linux journal uses permanent filesystem locks, a per-session operation
lock, `fsync`, and a separately retained committed-length/count/head anchor.
Completed resume makes zero repeated callbacks. Coordinated rollback of every
trusted state component cannot be detected without external monotonic state;
there is no general exactly-once or OS-confinement claim. See the complete
[receiver and recovery profile](docs/RECEIVER_RECOVERY.md), including runnable
synthetic examples, failure states and bounds.

The generic receiver checkpoint at `d21c7eef4494c88f48dbab2e57de0249dc318758`,
including 52 receiver and recovery tests, passed 229 tests with zero skips on
each of native CPython 3.12.16 and 3.13.5. The
synthetic offline example produces identical deterministic evidence across
both runtimes; completed resume returns the original complete receipt without
repeated callbacks. See `evidence/receiver-recovery-verification.json` for the
exact source, test and receipt bindings.

## Typed Notion verification

The separate `scripts/elf_notion_receiver.py` CLI executes the existing generated
**ELF Notion snapshot verifier** target through the durable journal. It validates
the complete immutable snapshot, exact generated manifest/full plan and every
ordered entity/source/code binding before journal creation or callbacks. Its
fixed typed outcomes preserve the existing capture-report blockers and unknowns.

Completed resume repeats no callbacks. Explicit reconciliation must equal the
exact recomputed typed outcome; a supplied `done` cannot override missing
metadata. The typed wrapper also rejects contradictory results stored through
generic reconciliation before it dispatches more work. Validation and dispatch
share the same session operation lock.

This profile handles one bounded snapshot or explicit part per journal. It
retains the 16 MiB input, 8 MiB manifest and other generic limits. It does not
silently repartition sources or create a transaction across multiple journals.
Full workspace coverage and publication readiness remain false. See the
[typed contract and runnable example](docs/NOTION_RECEIVER.md) and
`evidence/notion-receiver-verification.json` for the typed checkpoint's executed evidence.

The typed checkpoint published at
`84f62226beed752bd8ad148a8a3441f8946e41c6` passed **267 tests with zero skips**
on each of CPython 3.12.16 and 3.13.5, including 38 typed preparation, journal
and CLI controls. Its source/documentation bindings and test counts remain
historical at that revision.
The complete and metadata-blocked synthetic cases each produce identical full
deterministic receipt objects across those runtimes with different hash seeds
and integer-digit settings. Inspect and completed resume preserve complete
receipt bytes and journal/anchor bytes within each instance. Reproduce these
two public cases with `python3 -B scripts/check_notion_receiver.py`.

## Podman receiver deployment adapter

The container recipe now includes both unchanged receiver scripts at the exact
paths used by their source inventories. `scripts/podman.py receiver` accepts
only the fixed `artifact` and `notion` profiles. It validates the entire bounded
source context before any engine probe and invokes the unchanged CLI for a
second preflight. Each input gets its own read-only mount. State operations,
including inspection, use separate caller-owned private journal and anchor
parents with an exact inventory and no nested mounts.

The runner preserves local rootless, no-network, no-pull and read-only-root
controls. Every receiver invocation requires an explicit bounded memory choice;
the runner does not claim that all legal inputs fit that budget. It forwards
receiver exits 4 and 5, preserves failure state, and never retries, repairs,
deletes or reinitializes a journal automatically. Exact-result reconciliation
requires separate explicit result and evidence files.

The new [deployment contract](docs/PODMAN_RECEIVER.md) documents the allowlist,
mount and resource restrictions, public-fixture commands and recovery boundary.
The source-bound aggregate at `evidence/podman-receiver-verification.json`
records the new native suites and preserves all 49 preceding evidence files.
Native staged-file checks and mocked engine calls do not establish an actual
Podman build, container run or cgroup-enforcement result.

## Evidence and release boundary

Local executed evidence is recorded under `evidence/`; runtime and trial counts accompany each result. The preceding fresh-inference and capture-reuse integration passed 177 tests per runtime at its recorded code identity; see `fresh-reuse-verification.json`, the `fresh-inference-python-*` receipts and `capture-reuse-comparison.json`. Earlier receipts remain historical results at their pinned code identities. Timings and environment metadata are separate from deterministic evidence. The compatibility workflow must be assessed from actual job results at the tested commit.

The capture-set builder now constructs one validated manifest and one bounded plan per part. Complete artifacts match the previous implementation for single-part, two-part, 10,001-entity synthetic and private frozen 3,177-entity sources. Caller-supplied artifacts still undergo complete-byte verification. The measured performance comparison is host-specific and does not introduce a timing assertion.

The Notion adapter cannot infer unseen workspace pages, absent block metadata, or public permissions. Full workspace coverage, uploaded-file coverage, the declared scope of fresh model inference, actual Podman execution, authenticated bridges and final use-case publication have separate acceptance criteria. See [release gates](docs/RELEASE_GATES.md).

This extension does not upgrade historical two-pass model artifacts to the planned 10,000 fresh-inference result. The separate Gemini archive is explicitly synthetic and is not live API evidence.

## Documentation

- [Core conformance profiles](docs/CONFORMANCE.md)
- [Numeric admission, evidence and source-identity compatibility](docs/NUMERIC_ADMISSION.md)
- [Notion source bindings and coverage](docs/NOTION_USE_CASE.md)
- [Pinned fresh inference and its claim boundary](docs/FRESH_INFERENCE.md)
- [Local receiver bindings and durable recovery](docs/RECEIVER_RECOVERY.md)
- [Typed Notion receiver and exact-result reconciliation](docs/NOTION_RECEIVER.md)
- [Release gates and claim boundaries](docs/RELEASE_GATES.md)
- [Podman-only packaging](docs/PODMAN.md)
- [Fixed Podman receiver routes and state mounts](docs/PODMAN_RECEIVER.md)
- [Independent Go implementation](go/README.md)

## Rights and attribution

`CODEOWNERS` attributes the integration to `@igor-holt`. The project reserves rights in original ELF integration material. Commercial use requires a separate written agreement. The original embedding proof package retains its CC BY 4.0 notice. No permission to redistribute private captures or third-party material is granted here. See [LICENSE](../LICENSE) and [NOTICE](../NOTICE).

## Captures larger than one snapshot

Use the separately named capture-source and capture-set profiles in [NOTION_CAPTURE_SETS.md](docs/NOTION_CAPTURE_SETS.md). They retain the per-snapshot resource limits, preserve observed block entities, validate every part before writing, and bind the complete artifact inventory. The whole-set benchmark is scripts/benchmark_notion_set.py.
