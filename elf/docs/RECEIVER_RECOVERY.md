# Bound local receivers and durable recovery

`ELF-RECEIVER-BINDING-1` and `ELF-RECEIVER-JOURNAL-1` are explicit local
implementation profiles for draft ELF v0.1.0. They add a typed receiving and
recovery boundary without changing ESF records, canonicalization, authored
manifest order, or the five open owner decisions. `CRYSTALLINE` remains the
only admitted fragment lifecycle status.

The included application is deliberately concrete: a registered offline adapter
compares two explicitly bound byte strings. Its only target is **ELF Offline
Artifact Verifier**. A `done` result means those bytes were equal. It does not
mean a Claude, Notion, model, application, or deployment directive was fulfilled.
The CLI rejects other targets instead of mapping them to this operation.

## Complete preflight

`receiver.preflight()` requires immutable manifest bytes, the complete plan,
the complete receiver-binding document, every declared input byte string, a
trusted registry, and a separately trusted receiver implementation identity.
No callback is called while validating any of them. The CLI completes this
preflight before opening or creating journal state.

The binding document requires exactly these fields:

| Field | Contract |
| --- | --- |
| `schema` | Exactly `ELF-RECEIVER-BINDING-1` |
| `receiver_implementation_sha256` | Expected identity, compared with a separately trusted value |
| `manifest_source_sha256` | Hash of every original manifest byte |
| `manifest_canonical_sha256` | The existing domain-separated ELF canonical identity |
| `plan_sha256` | Hash of the complete plan, also compared byte-for-byte with a bounded reconstruction |
| `inputs` | Sorted, unique declarations with exactly `input_id`, `bytes`, and `sha256` |
| `fragments` | Exactly one binding for every manifest fragment, in authored order |

Each fragment binding requires `sequence`, `module_id`, `target`, `adapter_id`,
`implementation_sha256`, and an explicit `inputs` array. The sequence, module
and target must match the validated manifest. The adapter ID and implementation
identity must match the independently supplied registry entry for that exact
target. Each input reference has exactly `role` and `input_id`; its role and
position must match the adapter's fixed role contract.

Captured input IDs must follow the same sorted order as their declarations.
Every declaration must be used. Missing, extra, duplicate, reordered,
unsupported, changed or oversized bindings anywhere reject the whole context.
Two roles in one fragment cannot alias the same input ID. Different fragments
may explicitly reference the same immutable declared input. Zero-byte inputs
are valid and remain subject to exact byte-count and hash checks.

The context binds the original binding bytes as well as their canonical form.
Reformatting a binding can preserve its canonical bytes while changing its
context identity. Each invocation identity binds that entire context and its
own fragment binding. No field is filled in from directive prose or notes.

### Trusted identities and input capture

`AdapterRegistration` binds a target, adapter ID, implementation digest, ordered
input roles and a trusted in-process callable. Registry hashes are operator
identity assertions. They do not authenticate the author or prove that an
arbitrary live Python callable matches some file's bytes.

The CLI uses `receiver_identity.installed_implementation_identity()` as its
separate trusted receiver identity. This hashes a fixed installed-source
inventory: package initialization, the core, receiver, journal, identity helper,
and execution CLI. It cannot select or import code paths from a binding. The
adapter source is separately pinned. Changing installed execution code requires
new bindings and a new context; it cannot silently resume an old journal.

This assumes a trusted, stable installation and interpreter. It is not a
measurement of every dependency or proof against hostile process mutation.
The general Python API can receive an identity from the operator's own trusted
build manifest instead. It must not use the binding's expected hash as its own
trusted reference.

File inputs are captured once as bounded immutable bytes from regular files.
Final symlinks, devices and FIFOs do not supply data. File changes after capture
cannot change the bytes later given to an adapter. Ancestor directories and the
host remain trusted; this is not filesystem or OS confinement. Trusted custom
adapters must honor their typed input contract. The dispatcher cannot prevent
arbitrary trusted Python code from using undeclared globals, files or services.

The included adapter takes roles `expected` and `artifact`, compares every
byte, and returns the two byte counts and SHA-256 values. It performs no network
access, shell invocation, model call, dynamic import or source-prose evaluation.

## Journal and trusted anchor

The durability profile supports **local Linux** with working advisory locks,
regular files, atomic replacement and file/directory `fsync`. Unsupported
platforms or failed durability probes reject before application effects.
Network filesystems, distributed writers, hardware durability and hostile
filesystem mutation are not established by these tests.

The persistence operations follow the Linux [`fsync(2)` contract](https://man7.org/linux/man-pages/man2/fsync.2.html),
including a separate parent-directory sync for durable directory entries.
Advisory process locking uses Python's [`fcntl.flock`](https://docs.python.org/3.12/library/fcntl.html#fcntl.flock)
on permanent lock-file descriptors.

The operator supplies two locations:

- A journal directory containing permanent `writer.lock` and `journal.jsonl`.
- A separately retained trusted anchor file **outside that directory**, with
  its own permanent adjacent lock file.

Both filesystem locks remain held across validation, callbacks and outcome
commits. The per-anchor lock also serializes sessions referring to the same
anchor from different journal directories. Neither lock file is replaced or
unlinked during normal operation. A nonblocking in-process operation lock also
rejects concurrent or reentrant `run`, `reconcile`, `receipt` and `close` calls
on the same session.

Journal records bind the whole context, a fresh operational instance ID,
record order, predecessor hash and exact canonical record bytes. Intent records
also bind the next invocation. Outcomes bind the exact pending intent. The
external anchor binds the instance, context, **committed byte length, record
count and chain head**.

A hash chain alone cannot detect replacement with an earlier valid full-record
prefix. This reader compares that prefix with the unchanged trusted anchor and
rejects the disagreement before callbacks. It also rejects foreign contexts,
foreign anchors, missing state, corrupt or truncated records, duplicates,
reordering, unexpected files and uncommitted anchor staging files.

**Simultaneous rollback or deletion of every trusted state component cannot be
detected without an external monotonic authority.** The test suite deliberately
demonstrates that rolling back both the log and anchor to a consistent prior
state can repeat a later invocation. Explicitly creating a separate new journal
also authorizes a separate run. This implementation does not claim global or
general exactly-once effects.

### Durable ordering

1. Validate all input bytes and bindings before constructing the context.
2. Acquire both permanent filesystem locks and validate all existing records
   against the supplied context and trusted anchor.
3. Append the next intent and `fsync` the journal.
4. Write and `fsync` the next anchor; replace it and `fsync` its parent directory.
5. Only after that durable intent commit succeeds, invoke the trusted adapter.
6. Validate its bounded result, append the outcome, `fsync`, and commit the new
   anchor through the same sequence.

Initial creation uses exclusive file creation. Newly created files and their
directory entries, including the journal directory's entry, are synced before
effects. A commit failure poisons the current session. It cannot issue another
callback. Uncertain suffixes and anchor disagreements are preserved for explicit
assessment; the code does not truncate, regenerate or repair them automatically.

Complete journal-byte integrity is checked on each open/resume. During an open
locked session, live checks cover file identity, journal length, anchor bytes
and staging-file absence. They do not rehash the entire log before every effect
or detect every same-length modification by a noncooperating writer. Stable
cooperative writers are part of this local profile's trust boundary.

## Results and reconciliation

`done`, `blocked` and `needs_owner_decision` are adapter result values. They do
not change the fragment's `CRYSTALLINE` status. A known terminal result is
durably recorded, and dispatch continues in authored order. No dependency graph
is inferred. A completed resume invokes **zero** adapters, including fragments
whose durable result was `blocked` or `needs_owner_decision`.

An unresolved intent stops all further dispatch. It remains `in_doubt` even if
the process actually crashed before the effect. The receiver cannot infer the
effect's fate from a missing outcome. Exceptions and invalid/oversized adapter
results also leave the intent unresolved.

```mermaid
stateDiagram-v2
    [*] --> Ready: Valid state, no pending intent
    [*] --> InDoubt: Valid state, pending intent
    Ready --> Intent: Durable intent
    Intent --> Ready: Durable terminal outcome
    Intent --> InDoubt: Missing outcome
    InDoubt --> Ready: Explicit terminal reconciliation
    Ready --> Complete: Every result committed
```

`Journal.reconcile()` requires the exact pending sequence and intent hash, an
explicit terminal `AdapterResult`, and bounded immutable evidence bytes. It
records the requested resolution and evidence hash/size durably. It never calls
or retries an adapter, and it does not dispatch later fragments. A separate
`run()` or CLI `resume` is required to continue.

The evidence is an operator-supplied identity and assertion, not automatically
verified proof of the external effect. There is no "retry this uncertain effect"
option. A mismatched/truncated log-anchor pair cannot use ordinary reconciliation;
it stays blocked for forensic recovery from trustworthy state and external
effect evidence. Do not replace this with a new run to hide an uncertain effect.

| Persisted state after interruption | Resume behavior |
| --- | --- |
| Partial initialization or missing state | Reject; never silently create or repair |
| Log append beyond the trusted anchor, partial record, or anchor staging file | Reject; preserve evidence |
| Matching log/anchor ending in an intent | Report `in_doubt`; zero callbacks |
| Matching log/anchor with a terminal outcome | Continue at the next unstarted fragment |
| Every result committed | Return the same receipt; zero callbacks |
| Valid shorter log prefix with the later trusted anchor | Reject the length/count/head mismatch |

## Bounds

All limits are inclusive. API callers can lower them within the fixed profile
ceilings; the receiver does not silently raise them.

| Resource | Default ceiling |
| --- | ---: |
| Manifest / line / fragments | 8 MiB / 1 MiB / 10,000 |
| Complete plan | 64 MiB |
| Receiver binding document | 4 MiB |
| One external input / total input bytes | 16 MiB / 64 MiB |
| External input declarations | 10,000 |
| Roles per adapter | 32 |
| Terminal result | 2,048 bytes |
| Journal record / journal | 4,096 bytes / 96 MiB |
| Journal records | 20,001 |
| Reconciliation evidence | 1 MiB |
| Receipt | 64 MiB |

Before creating or resuming, the journal reserves configured capacity for one
header and an intent plus terminal result for every fragment. A reconciliation
is that intent's terminal record, not an additional attempt. The journal's
resource policy is bound in its initial record and must match on resume.
These are byte/count bounds, not whole-process RAM or free-disk guarantees.
Integers and CLI sequence tokens are bounded before conversion, independently
of Python's configurable decimal-digit limit.

## Run the included offline example

From the `elf/` directory on a supported local Linux filesystem:

```bash
ELF_RUN_DIR="$(mktemp -d)"
ELF_ANCHOR_DIR="$(mktemp -d)"

python3 -B -m elf_protocol plan examples/receiver/manifest.jsonl > "$ELF_RUN_DIR/plan.json"

python3 -B scripts/elf_receiver.py bind \
  examples/receiver/manifest.jsonl "$ELF_RUN_DIR/plan.json" \
  --input artifact=examples/receiver/artifact.txt \
  --input expected=examples/receiver/expected.txt \
  --fragment ART-01=expected,artifact \
  --fragment ART-02=expected,artifact > "$ELF_RUN_DIR/bindings.json"

python3 -B scripts/elf_receiver.py create \
  examples/receiver/manifest.jsonl "$ELF_RUN_DIR/plan.json" "$ELF_RUN_DIR/bindings.json" \
  --input artifact=examples/receiver/artifact.txt \
  --input expected=examples/receiver/expected.txt \
  --journal "$ELF_RUN_DIR/journal" --anchor "$ELF_ANCHOR_DIR/committed.json" \
  > "$ELF_RUN_DIR/first.json"

python3 -B scripts/elf_receiver.py resume \
  examples/receiver/manifest.jsonl "$ELF_RUN_DIR/plan.json" "$ELF_RUN_DIR/bindings.json" \
  --input artifact=examples/receiver/artifact.txt \
  --input expected=examples/receiver/expected.txt \
  --journal "$ELF_RUN_DIR/journal" --anchor "$ELF_ANCHOR_DIR/committed.json" \
  > "$ELF_RUN_DIR/resumed.json"

cmp "$ELF_RUN_DIR/first.json" "$ELF_RUN_DIR/resumed.json"
```

`bind` is an explicit authoring command. It computes observed byte identities
from the supplied files and requires a role assignment for every fragment. It
does not repair an existing incomplete binding or infer production targets.
`preflight` checks an existing complete bundle without creating journal state.
`identity` prints the installed-source identity and its fixed file inventory.

`inspect` takes the same inputs and state paths as `resume`, but never dispatches.
Its `journal_observation` exposes the pending sequence and intent hash when
reconciliation is required. `reconcile` additionally requires `--sequence`,
`--intent-sha256`, `--resolution` and `--evidence`. The resolution file must have
exactly `status`, `code` and a string-valued `details` object. Its status must be
one of the three terminal result values. The operator must determine that
resolution and supply the actual evidence; the CLI provides no default.

| CLI exit | Meaning |
| --- | --- |
| 0 | Requested operation succeeded; inspect/reconcile may still show unstarted work |
| 2 | Binding, state, platform, reconciliation or adapter diagnostic; no stdout receipt |
| 3 | Local input/output failure outside a structured journal diagnostic |
| 4 | Valid persisted state is `in_doubt`; no adapter was retried |
| 5 | Dispatch completed with a durable `blocked` or `needs_owner_decision` result |

## Receipt and validation scope

The deterministic evidence binds the context, receiver implementation identity,
ordered invocation identities, dispatch states, terminal results, result origin
and any reconciliation evidence identities. Operational instance, chain head,
record count and committed length are separate observations. Different explicit
runs with the same bound context and results can have equal deterministic
evidence while having different operational instances.

Receipt mappings are fresh copies; editing a returned receipt cannot alter the
cached or persisted journal state. No receiver claims that arbitrary callback
outputs are deterministic. The included verification operation is exercised
with byte equality, differing bytes and empty inputs. Tests cover complete
preflight rejection, immutable captures, real subprocess crashes and locks,
thread/reentrant contention, fsync/anchor failures, explicit reconciliation,
valid-prefix rollback detection and the simultaneous-rollback limitation.

This is a local receiver implementation. It does not pass the separate rootless
Podman execution, hardened egress, authenticated bridge, full Notion coverage,
owner-decision or final publication gates.
