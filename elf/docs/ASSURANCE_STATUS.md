# ELF assurance checkpoint — December 9, 2026

This document records the generic receiver checkpoint published at
`d21c7eef4494c88f48dbab2e57de0249dc318758`. The subsequently added typed Notion
receiver has its own [contract](NOTION_RECEIVER.md) and
[execution evidence](../evidence/notion-receiver-verification.json). The
historical counts and identities below retain their original scope.

The local receiver and recovery profiles are implemented and verified. The
whole-workspace Notion case study remains incomplete. This document describes
executed evidence and its scope; it does not amend draft ELF v0.1.0 or the five
owner decisions.

## Executed checks

| Workload | Executed result | Evidence boundary |
| --- | --- | --- |
| Integrated Python suite | 229 tests passed, zero skipped, on each of CPython 3.12.16 and 3.13.5 | Linux x86_64; 52 new receiver tests, with historical 177-test receipts retained |
| Offline receiver example | Identical complete deterministic evidence across both runtimes | Two explicit artifact-verification fragments; create, inspect and completed-resume receipt bytes agree within each run |
| Receiver recovery | Actual subprocess exits after durable intent and after a flushed/fsynced synthetic effect; no automatic redispatch on resume | Process-crash evidence on a supported local Linux filesystem |
| Additional receiver checks | Six grouped boundary checks per runtime | Concurrent and reentrant operation denial, completed resume, changed execution identity, valid-prefix rollback, immutable inputs and a malformed final binding |
| Frozen Notion checkpoint 003 | 8,141 entities, five parts; 30 measured complete artifact-byte replays plus two warmups per runtime | Two fresh-process index checks and changed-content rejection per runtime; complete evidence objects agree |
| Frozen Notion checkpoint 004 | 12,185 entities, seven parts; the same complete replay procedure | Exercises the real capture beyond the unchanged 10,000-entity single-snapshot ceiling |
| Go comparison for checkpoint 004 | Every canonical manifest and complete plan matched for all seven parts | The exact previously built Go 1.27.5 binary and unchanged Go source hashes were verified before reuse |
| Fresh integer inference | Two full Linux runs reproduce all 693 × 384 int16 components and full vector bytes | Pinned public engine/model/corpus; different NumPy versions, batch sizes and execution order |
| Fresh-input mutation controls | Eight changed-bit, unchanged-size inputs rejected before optional NumPy loading/inference | Engine, vocabulary, corpus and NPZ on both runtimes; exit 2 and empty stdout |

The receiver's complete source/test/log/receipt aggregate is
[receiver-recovery-verification.json](../evidence/receiver-recovery-verification.json).
A separate read-only assistant review recomputed all 28 recorded file bindings
and both evidence digests, inspected the actual crash tests, and found no blocking
defect within the documented trust boundary. It did not rerun the full suites.
Root's additional executed checks are preserved in
[receiver-independent-review.json](../evidence/receiver-independent-review.json).
Their portable runner is
[check_receiver_boundaries.py](../scripts/check_receiver_boundaries.py).

## Receiver guarantees and limits

The receiver validates the complete immutable manifest, exact reconstructed plan,
all external input bytes, ordered target/role bindings, trusted adapter identities
and a separately trusted receiver implementation identity before any callback.
Installed execution code changes require a different context and cannot silently
resume an old journal.

The journal holds permanent process locks and a nonblocking session operation
lock. It commits and syncs an intent and a separate trusted length/count/head
anchor before calling an adapter. It durably records bounded terminal outcomes.
Completed resume performs zero repeated callbacks. An unresolved intent stops
further dispatch until an explicit terminal reconciliation names that exact
intent and supplies evidence bytes. Reconciliation itself does not retry work.

The included target is only **ELF Offline Artifact Verifier**. Its `done` result
means two explicitly bound byte strings are equal. It does not establish
completion of arbitrary directive prose, Notion product requirements or generated
applications. `done`, `blocked` and `needs_owner_decision` are result values;
`CRYSTALLINE` remains the fragment lifecycle state.

An unchanged external anchor detects truncation to an earlier valid record
prefix. Coordinated rollback of the log and all trusted anchor state remains
undetectable without an external monotonic authority. The tests demonstrate
that limitation. There is no general exactly-once or hostile-host guarantee.
See [RECEIVER_RECOVERY.md](RECEIVER_RECOVERY.md) for the complete profile, explicit
create/resume/reconcile commands, resource limits and filesystem assumptions.

## Frozen Notion checkpoint 004

The input is a 48,922,491-byte immutable normalized capture. Its seven part sizes
are 2,000 / 2,000 / 2,000 / 2,000 / 2,000 / 2,000 / 185 entities. Every trial
validates the source, partitions it, constructs every artifact and compares all
bytes. Root additionally verified all 23 generated artifact identities and all
11 frozen source/provenance bindings.

| Measurement | CPython 3.12.16 | CPython 3.13.5 |
| --- | ---: | ---: |
| Measured trials | 30 | 30 |
| Warmups | 2 | 2 |
| Median complete replay | 5.215 seconds | 5.884 seconds |
| p95 complete replay | 6.205 seconds | 7.307 seconds |

These are shared-host observations. Runtime settings and load were not isolated
as controlled variables; the table does not establish a causal version-speed
comparison or a latency guarantee. Timings are excluded from deterministic
evidence identity.

The frozen scope contains 60,800 observed expected IDs. It still has **48,615
uncaptured expected IDs** and **905 unresolved child references**. Visibility,
truncation and unknown-block coverage metadata are missing for every captured
entity; revision is missing for 648. These values remain explicit unknowns.
The capture report marks the verification outcomes blocked. No source prose was
executed, and no full-workspace coverage claim follows from byte replay.

Raw page content, private identifiers, URLs, attachments and entity-level
coverage remain outside this public repository. The public files contain
reviewed aggregate counts and artifact identities. The exact private capture
and acquisition provenance are preserved separately for the owner.

## Evidence identities

| Identity | SHA-256 |
| --- | --- |
| Installed receiver execution source inventory | `84c064d1e9430acc4971ff4b4d888f7bfd76aa8dd7537b46ce1c004c3c48b524` |
| Receiver deterministic evidence | `09c0f4dd0fb520507a33667b9bb19a44c7471499af5d14b1dcc42d50790f4165` |
| Checkpoint 003 replay evidence | `2ccf0aed3f37c9360ebfb39b52b5282d9ae49445c93872f266d07a4242804a20` |
| Checkpoint 004 raw source | `63c3ea1cd601d010f54c4cb2148c354e9c622eb3d075366dcd6dd979ec8667c5` |
| Checkpoint 004 artifact index | `eee56d11d3b21c1e2096cd8896899ff524fef89e0fb0ce3c654293cad3a860d5` |
| Checkpoint 004 replay evidence | `36ac437dffcd1fddb69e072ac83391b2dee2851d6ab30abcdf72faa6644a0d8e` |
| Fresh integer inference evidence | `0c2d4cb10613a11c875bd5247e06096acdc71d971184b8d988baae74fdc5a8d0` |

These hashes establish the stated byte identities. They do not authenticate an
author, supply execution authority or prove semantic adequacy of an arbitrary
specification.

Checkpoint 004 receipts:
[Python 3.12](../evidence/notion-capture-004-python-3.12.json),
[Python 3.13](../evidence/notion-capture-004-python-3.13.json),
[Go comparison](../evidence/notion-capture-004-cross-language.json), and
[independent receipt audit](../evidence/notion-capture-004-audit.json).
Checkpoint 003 and earlier receipts retain their original input and code
identities. The new receiver does not relabel earlier executions as tests of
new code.

## Remaining publication gates

| Gate | Remaining evidence |
| --- | --- |
| Entire requested Notion use case | Remaining supported acquisition, explicit completeness/coverage evidence, and the declared implementation scope |
| Production adapters | Actual semantic contracts, independently trusted deployment inputs and destination behavior |
| Runtime hardening | Actual rootless Podman execution with the required resource and network controls |
| Drive, nexus_bridge and autokogi | Concrete contracts plus authenticated transfer and enforced hardened egress evidence |
| Owner-held policy | Explicit decisions where an action depends on ownership, profit, completion, lifecycle or versioning; notes do not settle them |
| Final release | All required use-case gates satisfied and the public evidence reviewed |

Local validation is not a remote CI result. Workflow execution must be checked
for the exact selected GitHub commit. Final publication readiness remains false.
