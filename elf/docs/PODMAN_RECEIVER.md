# Fixed receiver routes through local Podman

`scripts/podman.py receiver` provides a narrow deployment adapter for the
existing offline artifact verifier and typed Notion snapshot verifier. It
admits the complete bounded input context before an engine probe, constructs
an argument list without a shell, and invokes the unchanged receiver CLI in
an explicitly local rootless Podman container. Source prose cannot select a
command, target implementation, mount, environment variable or network mode.

**This checkpoint contains native tests and a reviewed build recipe. No actual
Podman build or run has been executed for it.** The commands below define the
next deployment acceptance exercise; they are not container PASS evidence.

This is a local deployment profile, not an amendment to draft ELF v0.1.0.
The underlying receiver limits, result semantics and owner decisions remain
unchanged. A Notion `done` result concerns captured text/provenance and observed
metadata; it does not establish application implementation, public permission,
uploaded-file completeness or entire-workspace coverage.

## Exact installed files and identities

The recipe adds only these scripts to the package already copied under
`/opt/elf`:

| Installed path | Purpose |
| --- | --- |
| `/opt/elf/scripts/elf_receiver.py` | Fixed artifact CLI and a required member of both source inventories |
| `/opt/elf/scripts/elf_notion_receiver.py` | Typed Notion CLI and a required member of its source inventory |

The context ignore rules re-exclude `scripts/**` after permitting traversal of
the directory, then admit those two files. The default entry point stays
`python3 -m elf_protocol`. Receiver routes explicitly select `python3` and one
of the two fixed script paths. No installation or `RUN` step is introduced.

The production modules and both CLIs are byte-identical to the preceding
checkpoint. Their installed-source identities remain:

| Inventory | SHA-256 |
| --- | --- |
| Generic receiver, six files | `84c064d1e9430acc4971ff4b4d888f7bfd76aa8dd7537b46ce1c004c3c48b524` |
| Typed Notion receiver, nine files | `f1acbea80d0978b6e0341b92c7bbbf7adfcd54bbfd7bb0d3b64ba7316b0b0bcf` |

The host runner is separately source-bound in the new evidence aggregate; it
does not enter either inventory. Installed-source identity assumes a trusted,
stable installation. It authenticates neither an arbitrary base image nor
arbitrary live Python code. Use a trusted, approved, locally staged immutable
image and compare its `identity` output with the host before deployment.

## Operation allowlist

Every invocation requires `--image`, `--profile`, `--operation`, and
`--memory-mib`. Image selection accepts a fully qualified registry/path digest
or an exact local `sha256:` image ID, always with 64 lowercase hexadecimal
digits. Mutable tags, abbreviated IDs and arbitrary passthrough arguments fail.

Except for `identity`, both profiles require explicit `--manifest` and `--plan`.
The `notion` profile additionally requires `--snapshot`. The `artifact` profile
requires repeated `--input INPUT_ID=PATH` arguments in unique sorted ID order.
The complete source context must validate even for inspection or reconciliation.

| Operation | Further required arguments | Opens a journal session? |
| --- | --- | --- |
| `identity` | No source or state arguments are accepted | No |
| `bind` | Artifact only: one ordered `--fragment MODULE_ID=EXPECTED_ID,ARTIFACT_ID` per fragment; no `--bindings` | No |
| `preflight` | `--bindings` | No |
| `result` | Notion only: `--bindings`, `--sequence` | No |
| `create` | `--bindings`, `--journal-parent`, `--anchor-parent` | Yes; state must be absent |
| `inspect` | The same arguments as `create`, with existing complete state | Yes; no dispatch |
| `resume` | The same arguments as `create`, with existing complete state | Yes; pending intent blocks dispatch |
| `reconcile` | Existing state arguments plus `--sequence`, `--intent-sha256`, `--resolution`, `--evidence` | Yes; no retry or later dispatch |

Argument sets must match the selected operation exactly. `bind`, `result` and
`preflight` reject state arguments; they do not read state directories, acquire
journal locks or create state. The artifact profile has no `result` operation
because its unchanged CLI does not expose one. Its only target is
`ELF Offline Artifact Verifier`; Notion's target is exactly
`ELF Notion snapshot verifier`.

`--dry-run` performs the same host admission and prints JSON containing `argv`,
`dry_run: true` and `rootless_checked: false`. It invokes no engine, acquires no
journal locks and writes no state. For existing-state operations it reads the
bounded state files and mount inventory to validate exposure. Its output is an
argument description, not a binding document, proposed result or receipt.

## Admission and mount contract

The runner captures each named source file as immutable bytes and runs the
existing complete preparation functions. This checks every fragment and entity,
the exact full plan, all ordered input and implementation bindings, and the
fixed target. A malformed last record or late mismatch rejects the operation
before `podman info` or `podman run`. The selected container CLI independently
recaptures and validates its complete source before a journal session or
callback.

Each input is a single explicit read-only bind, not a source-directory mount:

| Input | Fixed container location |
| --- | --- |
| Manifest | `/input/manifest.jsonl` |
| Complete plan | `/input/plan.json` |
| Receiver bindings | `/input/bindings.json` |
| Notion snapshot or explicit part | `/input/snapshot.json` |
| Ordered artifact input number N | `/input/external/NNNNN.bin` |
| Reconciliation result | `/input/resolution.json` |
| Reconciliation evidence | `/input/evidence.bin` |

Receiver paths must exist and have real, nonsymlink ancestors. Inputs must be
ordinary regular files with one link; symlinks, hard links, devices, pipes,
directories and repeated device/inode identities fail. Parent traversal and
mount delimiters (comma, colon, quote, backslash and control characters) fail.
Spaces are supported. The runner detects size or metadata changes during a
capture and rejects them.

All receiver binds use explicit read-only/read-write values, nonrecursive
binding and private propagation. A state operation has exactly two additional
writable mounts:

| Host argument | Container mount | Required inventory |
| --- | --- | --- |
| `--journal-parent` | `/journal-parent` | Empty on create; otherwise only `session/`, containing `journal.jsonl` and `writer.lock` |
| `--anchor-parent` | `/anchor-parent` | Empty on create; otherwise only `committed.json` and `committed.json.lock` |

The unchanged CLI receives `/journal-parent/session` and
`/anchor-parent/committed.json`. Both parents must already exist, belong to the
caller, and have mode 0700. An existing `session/` has the same requirements;
existing state files must be nonempty, caller-owned mode-0600 regular files
without hard links. These are additional runner restrictions, not new protocol
fields or a permission migration. The runner creates no staging directory and
never changes ownership, permissions or SELinux labels.

The parents must be disjoint, outside the source repository, and expose no
input file. A source ancestor, source descendant, home/root directory, nested
state parent, inode alias or unrelated extra state file fails. A bounded read
of Linux `/proc/self/mountinfo` also rejects nested mounts below either parent,
including same-filesystem bind mounts that `os.path.ismount` alone can miss.
This prevents a nonrecursive parent bind from exposing different underlying
state than the host admitted. An unavailable, malformed or oversized mount
inventory fails closed; it is not replaced by a guess.

**Inspection still needs both writable parents.** The unchanged journal opens
its permanent lock files and log for writing, acquires advisory locks, and
reaffirms file/directory durability before returning a receipt. It does not
dispatch callbacks or modify the committed bytes during valid inspection.
Mounting only the anchor file would also break adjacent lock/staging creation
and atomic anchor replacement during state changes.

These checks require stable trusted host paths, mount topology, installation
and cooperative writers. A read-only container bind does not freeze a host
file against another host process. Host and container preflight each use an
immutable in-memory snapshot; the runner does not claim a single atomic
filesystem snapshot across them or confinement of a hostile host. Keep all
sources and the topology unchanged for the entire invocation.

## Resources and runtime hardening

All existing run restrictions remain: local rootless Podman, `--pull=never`,
`--network=none`, no proxy forwarding, a read-only root with default temporary
filesystems read-only, ignored image volumes, no automatic default mounts,
all capabilities dropped, no-new-privileges, private PID/UTS namespaces,
no shared-memory IPC mount, 1 CPU, 64 PIDs, and UID/GID 65532 mapped to the
caller with `keep-id`. The environment is cleared and only a fixed Python path,
unbuffered output, no bytecode and hash seed 0 are set. Image healthchecks,
automatic restart and the container log driver are disabled. No command is
executed through a shell.

Every receiver operation requires an ASCII integer `--memory-mib` from **256
through 2048**, inclusive. This is a local policy range requiring an explicit
operator choice; it is not a measured memory requirement or capacity promise.
The existing planner remains at 256 MiB. The host admission process runs before
the container and is not covered by its memory cgroup. The memory flag does not
claim a separately tested swap limit, wall-time limit or output-size limit.

| Admission resource | Inclusive ceiling |
| --- | ---: |
| Manifest / fragment line / fragments | 8 MiB / 1 MiB / 10,000 |
| Complete plan | 64 MiB |
| Binding document | 4 MiB |
| Each external input, including a Notion snapshot | 16 MiB |
| All external artifact inputs / input count | 64 MiB / 10,000 |
| Typed generated coverage report | 64 MiB |
| Journal / record / record count | 96 MiB / 4,096 bytes / 20,001 |
| Anchor / each lock marker | 4,096 bytes / 256 bytes |
| Explicit reconciliation result / evidence | 2,048 bytes / 1 MiB, with nonempty evidence |
| Host mount inventory / mount entries | 1 MiB / 16,384 |

The unchanged receivers enforce semantic/count bounds after capture. In
particular, a typed source is one complete snapshot or one explicit existing
capture-set part per journal. The runner does not split oversized input,
increase limits, or turn multiple journals into an atomic transaction.
Byte bounds do not predict decoded Python memory or guarantee that 10,000
mount arguments fit the host's process-argument budget. Unsupported cgroups,
SELinux access, mapping, mount or command-size constraints remain failures.
The runner never removes hardening flags or changes permissions to continue.

## Public synthetic Notion exercise

Use an approved Linux host meeting [PODMAN.md](PODMAN.md). Stage and build the
trusted image there through the existing no-pull/no-network route. Set
`ELF_RUNTIME_IMAGE` to its exact approved local ID or immutable registry digest.
Run from this repository's `elf/` directory. The following shell fragment
creates new private fixture directories outside the repository; it retains them
for review and recovery. The example budget of 512 MiB is an explicit choice for
the small fixture, not a certified capacity measurement.

```bash
set -eu
umask 077
: "${ELF_RUNTIME_IMAGE:?Set the approved locally staged immutable ELF image}"
ELF_RECEIVER_MIB=512
ELF_DEPLOY_RUN="$(mktemp -d /tmp/elf-podman-receiver.XXXXXXXX)"
mkdir -m 700 "$ELF_DEPLOY_RUN/inputs" "$ELF_DEPLOY_RUN/receipts" \
  "$ELF_DEPLOY_RUN/journal-parent" "$ELF_DEPLOY_RUN/anchor-parent"
cp examples/notion-synthetic.snapshot.json "$ELF_DEPLOY_RUN/inputs/snapshot.json"
python3 -B -m elf_protocol.notion_snapshot manifest "$ELF_DEPLOY_RUN/inputs/snapshot.json" \
  > "$ELF_DEPLOY_RUN/inputs/manifest.jsonl"
python3 -B -m elf_protocol.notion_snapshot plan "$ELF_DEPLOY_RUN/inputs/snapshot.json" \
  > "$ELF_DEPLOY_RUN/inputs/plan.json"

python3 -B scripts/podman.py receiver --image "$ELF_RUNTIME_IMAGE" \
  --profile notion --operation identity --memory-mib "$ELF_RECEIVER_MIB" --dry-run
python3 -B scripts/podman.py receiver --image "$ELF_RUNTIME_IMAGE" \
  --profile notion --operation identity --memory-mib "$ELF_RECEIVER_MIB" \
  > "$ELF_DEPLOY_RUN/receipts/image-identity.json"
```

Compare the returned inventories with the identities above and the host's
`python3 -B scripts/elf_notion_receiver.py identity` output before proceeding.
Each invocation below supplies the entire source context:

```bash
elf_notion_container() {
  python3 -B scripts/podman.py receiver --image "$ELF_RUNTIME_IMAGE" \
    --profile notion --memory-mib "$ELF_RECEIVER_MIB" \
    --snapshot "$ELF_DEPLOY_RUN/inputs/snapshot.json" \
    --manifest "$ELF_DEPLOY_RUN/inputs/manifest.jsonl" \
    --plan "$ELF_DEPLOY_RUN/inputs/plan.json" "$@"
}

elf_notion_container --operation bind > "$ELF_DEPLOY_RUN/inputs/bindings.json"
elf_notion_container --operation preflight \
  --bindings "$ELF_DEPLOY_RUN/inputs/bindings.json" \
  > "$ELF_DEPLOY_RUN/receipts/preflight.json"
elf_notion_container --operation create \
  --bindings "$ELF_DEPLOY_RUN/inputs/bindings.json" \
  --journal-parent "$ELF_DEPLOY_RUN/journal-parent" \
  --anchor-parent "$ELF_DEPLOY_RUN/anchor-parent" --dry-run
elf_notion_container --operation create \
  --bindings "$ELF_DEPLOY_RUN/inputs/bindings.json" \
  --journal-parent "$ELF_DEPLOY_RUN/journal-parent" \
  --anchor-parent "$ELF_DEPLOY_RUN/anchor-parent" \
  > "$ELF_DEPLOY_RUN/receipts/created.json"
elf_notion_container --operation inspect \
  --bindings "$ELF_DEPLOY_RUN/inputs/bindings.json" \
  --journal-parent "$ELF_DEPLOY_RUN/journal-parent" \
  --anchor-parent "$ELF_DEPLOY_RUN/anchor-parent" \
  > "$ELF_DEPLOY_RUN/receipts/inspected.json"
elf_notion_container --operation resume \
  --bindings "$ELF_DEPLOY_RUN/inputs/bindings.json" \
  --journal-parent "$ELF_DEPLOY_RUN/journal-parent" \
  --anchor-parent "$ELF_DEPLOY_RUN/anchor-parent" \
  > "$ELF_DEPLOY_RUN/receipts/resumed.json"
cmp "$ELF_DEPLOY_RUN/receipts/created.json" "$ELF_DEPLOY_RUN/receipts/inspected.json"
cmp "$ELF_DEPLOY_RUN/receipts/created.json" "$ELF_DEPLOY_RUN/receipts/resumed.json"
```

The complete synthetic fixture can produce `done` for its captured-entity
verification checks while `full_use_case_publication_ready` remains false. The
metadata-blocked fixture is a separate exercise with a new context and state
pair. It should complete with exit 5, including later inspect/completed-resume
commands; handle that status explicitly rather than treating it as success 0
or discarding its receipt. Compare journal, anchor and permanent lock bytes
around inspection/completed resume as well as comparing receipt bytes.

## Artifact route

Use the public `examples/receiver` files and create a plan with the existing
core CLI. Bind uses explicitly ordered fragment assignments:

```bash
python3 -B -m elf_protocol plan examples/receiver/manifest.jsonl \
  > "$ELF_DEPLOY_RUN/inputs/artifact.plan.json"
python3 -B scripts/podman.py receiver --image "$ELF_RUNTIME_IMAGE" \
  --profile artifact --operation bind --memory-mib "$ELF_RECEIVER_MIB" \
  --manifest examples/receiver/manifest.jsonl \
  --plan "$ELF_DEPLOY_RUN/inputs/artifact.plan.json" \
  --input artifact=examples/receiver/artifact.txt \
  --input expected=examples/receiver/expected.txt \
  --fragment ART-01=expected,artifact --fragment ART-02=expected,artifact \
  > "$ELF_DEPLOY_RUN/inputs/artifact.bindings.json"
```

For `preflight`, supply those same manifest, plan and ordered input arguments,
replace the operation, remove both `--fragment` arguments, and add
`--bindings "$ELF_DEPLOY_RUN/inputs/artifact.bindings.json"`. State operations
also require a new pair of dedicated parents for that artifact context. Never
reuse the Notion journal or anchor for another context.

## Explicit recovery and failure preservation

The runner returns the container command's exit status without a retry loop.
Its own argument/path/admission/engine-probe failures return 2. The receiver
CLIs retain their existing statuses:

| Exit | Meaning |
| --- | --- |
| 0 | Valid command/result; preflight or proposed result does not imply dispatch |
| 2 | Invalid context, arguments, result or journal state |
| 3 | Receiver input/state/output I/O failure |
| 4 | A durable pending intent remains unresolved |
| 5 | Dispatch is complete and at least one result is not `done` |
| 125 / 126 / 127 | Podman engine failure / contained command cannot be invoked / command not found |

OOM or termination may interrupt any commit step. A partial initialization,
log-anchor mismatch, missing lock, unexpected file, or `committed.json.next`
staging file remains preserved and rejected. The runner does not truncate,
unlink, retry, unmount, reset permissions, create replacement state or restore
an earlier anchor. `--rm` removes the ephemeral container, not these host bind
directories. Retain the original inputs, all state and observed output for
explicit forensic assessment.

For a valid log/anchor pair ending in a pending intent, read the exact sequence
and intent digest from the inspected receipt. The Notion `result` operation
can emit the exact proposed outcome without a journal session:

```bash
elf_notion_container --operation result \
  --bindings "$ELF_DEPLOY_RUN/inputs/bindings.json" \
  --sequence "$ELF_PENDING_SEQUENCE" > "$ELF_DEPLOY_RUN/inputs/resolution.json"
```

`ELF_PENDING_SEQUENCE` must come from that receipt; it has no default. Review
the proposed result and source evidence. Set `ELF_PENDING_INTENT_SHA256` to the
receipt's exact digest and `ELF_RECONCILIATION_EVIDENCE` to a separately prepared
nonempty evidence file. Reconcile explicitly:

```bash
elf_notion_container --operation reconcile \
  --bindings "$ELF_DEPLOY_RUN/inputs/bindings.json" \
  --journal-parent "$ELF_DEPLOY_RUN/journal-parent" \
  --anchor-parent "$ELF_DEPLOY_RUN/anchor-parent" \
  --sequence "$ELF_PENDING_SEQUENCE" --intent-sha256 "$ELF_PENDING_INTENT_SHA256" \
  --resolution "$ELF_DEPLOY_RUN/inputs/resolution.json" \
  --evidence "$ELF_RECONCILIATION_EVIDENCE" \
  > "$ELF_DEPLOY_RUN/receipts/reconciled.json"
```

The runner checks exact recomputed results for both profiles before an engine
probe. It cannot turn an unequal artifact or missing Notion metadata into
`done`. The typed receiver repeats that check inside the journal operation and
audits all prior outcomes. The generic artifact journal's historical terminal
result contract is unchanged: this new host restriction does not retrospectively
audit arbitrary prior generic reconciliations. For an artifact reconciliation,
the operator must supply the complete independently reviewed byte-verdict JSON;
this profile does not provide an artifact `result` subcommand.

Reconciliation commits one explicit resolution and evidence identity; it does
not retry the callback or continue subsequent fragments. A later explicit
`resume` is needed to continue. Its evidence hash is an operator assertion,
not automatic proof of an external effect. Coordinated rollback of all trusted
state remains undetectable without an external monotonic authority. No general
exactly-once, hostile-host or hardware power-loss claim is added.

## Executed evidence and the next acceptance gate

`evidence/podman-receiver-verification.json` binds this runner, recipe, ignore
rules, tests, documentation, installed source inventories and raw full-suite
logs. The 38 new native controls cover complete source admission, fixed
argument routes, unsafe/aliased mounts, explicit resource ceilings, nested
mount inventory, exact reconciliation, mocked exit/failure preservation and
the required staged installed-file layout. The staging test runs Python in a
temporary copied tree; it neither builds nor executes a container image.

All 49 preceding evidence files remain byte-identical to
`84f62226beed752bd8ad148a8a3441f8946e41c6`. The 267-test typed-suite checkpoint,
its documentation bindings, and the separate real checkpoint-004 receipts are
historical at that revision. The earlier 229-test generic receipts remain at
`d21c7eef4494c88f48dbab2e57de0249dc318758`. New documentation does not rebind
old JSON to the current tree or relabel previous experiments as new runs.

An actual approved-host deployment must still build the recipe, verify both
installed inventories, verify the intended rootless/cgroup/network/mount
controls, compare complete host/container outcomes and preserved state, and
exercise pending-intent handling without a retry. Native command construction
does not prove those controls are enforced. No image ID, container PASS, new
real-capture run, model inference, Go comparison, CI job, authenticated bridge
or full Notion publication is asserted by this extension.

Private sources and entity-level output remain private even when dispatch
completes. The runner does not publish, sync or grant rights to them. Only the
public synthetic fixtures and source-bound aggregate tests belong in this
repository.

Primary option and interface references (consulted December 9, 2026):

- [Podman run options](https://docs.podman.io/en/latest/markdown/podman-run.1.html)
- [Podman build and context ignore rules](https://docs.podman.io/en/latest/markdown/podman-build.1.html)
- [Podman info fields](https://docs.podman.io/en/latest/markdown/podman-info.1.html)
- [Linux process mount inventory](https://docs.kernel.org/filesystems/proc.html#proc-pid-mountinfo-information-about-mounts)
