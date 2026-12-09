# Typed receiver: frozen Notion checkpoint 004

The typed receiver completed all **12,185 captured-entity checks in seven
explicit journals** on each of CPython 3.12.16 and 3.13.5 on Linux x86_64. Every
entity remains `blocked` because required source metadata was omitted. This is
a successful execution of the fail-closed verification contract, with no
upgrade to workspace completeness or publication readiness.

The complete seven-part deterministic evidence objects and their **15,784,786
encoded bytes** match between runtimes. All fourteen operational journal
instance IDs differ. Within each instance, fresh inspection and completed
resume preserve the complete receipt and every committed state-file byte.

## What this execution adds

The [typed receiver](NOTION_RECEIVER.md) connects the fixed generated target
`ELF Notion snapshot verifier` to the existing durable local receiver. The
current implementation has 267 passing tests with zero skips on each recorded
Python runtime, including 38 typed preparation, journal and CLI controls. Its
synthetic complete and metadata-blocked cases are retained separately in
`../evidence/notion-receiver-verification.json`.

This experiment exercises that implementation against a larger, previously
frozen real capture. It is separate from checkpoint 004's earlier 30 measured
transformation replays and Python/Go artifact comparisons. Those historical
results remain tied to their original source identities; no new Go receiver,
model inference, network access or production bridge execution is claimed.

## Admission and execution

The source partition contains six parts of 2,000 entities and one of 185.
The experiment captures and validates all 23 pinned input artifacts, including
the global coverage report, before creating its output directory or any journal.
Every part must reconstruct its exact complete manifest and plan and pass the
typed and generic binding checks. Its complete typed outcomes must match the
independently frozen coverage rows, including content, provenance, work,
status and blocker identities.

Each snapshot fits the unchanged 16 MiB receiver input ceiling. The experiment
has a separate explicit 512 MiB aggregate input budget and does not raise the
production receiver's per-context limits. It rejects a changed index, missing
or extra source file, changed bytes, altered code identity or existing output
directory. There is no implicit overwrite, repartitioning or retry.

After admission, each part gets its own journal and separately retained anchor.
The harness creates and completes it, closes it, opens it for inspection, and
opens it again for completed resume. It compares complete encoded receipts and
the complete mapping of committed file names to bytes before and after those
operations. It checks every final committed entity result against the prepared
immutable typed outcome. The existing callback-count and crash tests establish
the narrower resume behavior; the real-capture experiment audits the resulting
receipt and state preservation at this workload size.

All 23 source artifacts, both installed implementation identities and the
experiment source identity are checked. The separate post-run comparison
rehashed the frozen artifacts, compared complete deterministic objects and
encoded bytes, and checked journal lengths, record counts and external anchors.
The seven journals remain independent contexts: preflighting all of them before
the first write does not make their later state changes one atomic transaction.

## Results and identity scopes

| Observation | CPython 3.12.16 | CPython 3.13.5 |
| --- | ---: | ---: |
| Explicit parts | 7 | 7 |
| Entity results | 12,185 blocked | 12,185 blocked |
| Whole-context preflight before first state | Passed | Passed |
| Complete inspect/resume receipt equality | Passed, all parts | Passed, all parts |
| Committed state bytes preserved | Passed, all parts | Passed, all parts |
| Observed preflight duration | 12.590 seconds | 14.392 seconds |
| Observed complete experiment duration | 87.254 seconds | 90.604 seconds |

There is **one measured experiment per runtime**, executed on the same shared
host with other activity. The durations include the harness's documented
preflight, durable execution, inspection, completed resume and verification
work. They do not establish a latency guarantee or isolate a Python-version
effect. The earlier repeated transformation benchmark measures a different
operation and must not be combined with these durations.

| Identity | SHA-256 |
| --- | --- |
| Frozen raw capture source | `63c3ea1cd601d010f54c4cb2148c354e9c622eb3d075366dcd6dd979ec8667c5` |
| Frozen capture-set index | `eee56d11d3b21c1e2096cd8896899ff524fef89e0fb0ce3c654293cad3a860d5` |
| Unchanged generic receiver sources | `84c064d1e9430acc4971ff4b4d888f7bfd76aa8dd7537b46ce1c004c3c48b524` |
| Typed adapter sources | `f1acbea80d0978b6e0341b92c7bbbf7adfcd54bbfd7bb0d3b64ba7316b0b0bcf` |
| Complete seven-part deterministic evidence | `970d0082e44fdee10f4572525651ef2fa980a15f7f1e20572c60aa805b8f743d` |
| Aggregate experiment evidence | `6e3db72dd9fedf92ac13d7c8cd8d1544219260c7de284748a3e558bab6a70321` |
| Exact experiment source | `fe6a176941acc08709615918e3482ec8bfd32350392713c943f3f82c2af32e74` |

The complete seven-part digest covers the encoded list of the seven full typed
deterministic evidence objects under
`ELF-NOTION-RECEIVER-ALL-PART-EVIDENCE-1` plus a zero byte. The aggregate
experiment digest covers the public aggregate deterministic object under
`ELF-NOTION-RECEIVER-CAPTURE-EXPERIMENT-1` plus a zero byte. Runtime timings,
instance IDs and operational journal heads are separate observations. Equal
digests are reported alongside direct complete-object and byte comparisons.

Public receipts:

- [Python 3.12 experiment](../evidence/notion-receiver-capture-004-python-3.12.json)
- [Python 3.13 experiment](../evidence/notion-receiver-capture-004-python-3.13.json)
- [Post-run comparison](../evidence/notion-receiver-capture-004-comparison.json)
- [Typed implementation verification](../evidence/notion-receiver-verification.json)
- [Independent implementation review](notion-receiver-implementation-independent-review.md)
- [Independent real-capture audit](notion-receiver-capture-004-independent-review.md)

## Reproduction

The public synthetic cases require no private inputs:

```bash
python3 -B scripts/check_notion_receiver.py
```

Reproducing this exact real-capture experiment requires authorized possession
of checkpoint 004's complete frozen private capture-set directory. Its index
must match the identity above. Supply explicit absolute input and fresh output
paths from the repository's `elf/` directory:

```bash
python3 -B scripts/run_notion_receiver_checkpoint004.py \
  --implementation-root "$ELF_IMPLEMENTATION_ROOT" \
  --capture-set "$ELF_CHECKPOINT_004_CAPTURE_SET" \
  --output-dir "$ELF_FRESH_RECEIVER_OUTPUT"
```

Set those three task-specific variables to the intended paths before running;
the command does not discover private files or provide fallback inputs. An
output directory must not already exist. The harness exits successfully only
after the expected blocked verdicts and all of its assertions pass. This differs
from the production CLI's exit 5 for a valid completed dispatch containing
blocked outcomes. Raw entity receipts, binding files, source bodies and journal
state belong in private storage, regardless of hashed module identifiers.

## Unresolved acquisition and publication gates

Checkpoint 004 records 60,800 expected IDs at its frozen cutoff. It contains
48,615 uncaptured expected IDs and 905 dangling child references. All 12,185
captured entities lack explicit visibility, truncation and unknown-block
coverage metadata; 648 also lack revision. Later live acquisition is a different
input and is not covered by these receipts.

`done` in this adapter means the defined captured-byte, provenance and observed
metadata checks for one entity. It does not establish the truth of page text,
public redistribution permission, complete workspace acquisition or
implementation of product specifications written in pages. The real source's
metadata blockers therefore remain intact after durable execution.

Entire-workspace coverage and full-use-case publication readiness remain false.
Actual rootless Podman, authenticated hardened bridge execution, other
production adapters and the owner's five open decisions remain separate gates.
Existing local filesystem, cooperative writer and trusted-anchor assumptions
still apply; neither hardware power-loss resilience nor global exactly-once
execution is established by these runs.
