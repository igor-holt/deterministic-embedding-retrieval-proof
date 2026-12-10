# Typed Notion snapshot receiver

`ELF-NOTION-RECEIVER-1` connects the existing generated target **ELF Notion
snapshot verifier** to the local durable receiver. It verifies one complete
captured snapshot or one explicit capture-set part. It does not fetch Notion,
interpret page prose, execute product requirements, certify entire-workspace
coverage, or publish source data.

The generic receiver, journal, identity helper and Notion transformation code
are unchanged from commit `d21c7eef4494c88f48dbab2e57de0249dc318758`. This typed
wrapper adds a separate module, CLI and installed-source identity. Draft ELF
v0.1.0, ESF-2026-GEN-V3, authored manifest order and owner decisions are unchanged.
The existing generic `elf_receiver.py` command still serves only its explicit
offline artifact-byte target. Use `elf_notion_receiver.py` for this target.

## Whole-context admission

Before a journal is opened or created, preparation:

1. Captures the complete snapshot, generated manifest, full plan and receiver
   binding as bounded immutable bytes.
2. Checks separately trusted receiver and typed-adapter identities against the
   fixed installed source inventories.
3. Validates the whole snapshot through `ELF-NOTION-SNAPSHOT-1`, including every
   entity, metadata field, source identifier and child-reference inventory.
4. Reconstructs and compares the entire generated manifest and plan byte for
   byte. This includes the exact target case, every module/directive/note and
   all canonical snapshot, entity, text, revision and visibility bindings.
5. Computes the complete existing capture report and freezes every typed
   outcome. It checks the report's entity correspondence and result bounds.
6. Runs the unchanged generic receiver preflight over the complete ordered
   bindings and the one explicit `snapshot` input. All fragments must reference
   that exact immutable input under the fixed `snapshot` role.

A malformed final entity, swapped provenance note, incomplete plan, changed
source, unbound final input, wrong target or code identity rejects the entire
context. No callback runs and no journal is created. Generated adapter manifests
must match the exact canonical artifacts; this does not change how authored
manifests are handled by the generic core.

The input ID and role `snapshot`, adapter ID `notion_snapshot_verification_v1`
and target are this profile's explicit contract. The binding file spells out
all fields and every invocation. They are not fallback values substituted into
an incomplete owner manifest.

## Typed outcomes

Each callback returns the corresponding result from `capture_report()`:

| Source metadata | Per-entity outcome |
| --- | --- |
| Explicit nontruncation, zero unknown blocks, observed revision and visibility | `done` for captured-text/metadata verification |
| Truncated capture or positive unknown-block count | `blocked` with the existing explicit blockers |
| Missing revision, visibility, truncation or block-coverage metadata | `blocked`; null values remain unknown |

A known private visibility can satisfy that entity's observed-metadata check;
it does not grant public redistribution. Missing expected entities, unresolved
children or scope limitations can keep the aggregate scope blocked while an
individual captured entity's verification succeeds. `all_done` means all
per-entity typed outcomes are done, not that the entire workspace was captured.

The complete capture report is bound by a separate domain-separated digest.
Each bounded immutable outcome includes that digest, the entity/report/text
identities, raw and canonical snapshot identities, exact blocker list and work
name. It contains no page text, title, source URL or raw source ID. Actual
journals and entity-level receipts still remain private; hashed module IDs are
not publication permission.

The typed receipt wraps the unchanged journal evidence and binds the adapter,
source, report and aggregate coverage counts. The complete deterministic object
has its own digest. Operational journal instance/head observations remain
separate. Both `entire_workspace_coverage_verified` and
`full_use_case_publication_ready` remain false. A generated `CRYSTALLINE`
fragment does not certify source correctness, visibility, completeness or
implementation of a specification written in a page.

## Identity and resource boundaries

The fixed adapter inventory includes `notion_receiver.py`,
`notion_snapshot.py`, `scripts/elf_notion_receiver.py` and every file in the
generic receiver's installed-source inventory. The latter includes package
initialization, core, receiver, journal, identity helper and generic CLI. Every
new executing helper and transitive local source is therefore bound. No input
selects a source path or dynamically loaded plugin.

The CLI measures a trusted stable installation. The Python API additionally
requires explicit trusted receiver and adapter identity arguments and compares
them against those inventories. Neither mechanism authenticates an author or
proves the identity of arbitrary live Python code, imported standard libraries,
the interpreter or a hostile host. A code or input change requires a different
binding/context and cannot silently resume an old journal.

The generic ceilings are preserved:

| Resource | Ceiling |
| --- | ---: |
| Complete snapshot input | 16 MiB, also subject to the aggregate input budget |
| Manifest | 8 MiB |
| Complete plan | 64 MiB |
| Receiver binding | 4 MiB |
| Captured inputs across a context | 64 MiB; this profile supplies one input |
| Fragments | 10,000 |
| Result | 2,048 bytes |
| Complete derived capture report | 64 MiB |
| Typed deterministic receipt | 64 MiB |

The existing per-line, per-entity, journal, record and reconciliation-evidence
bounds also apply. API callers may lower generic limits but cannot raise them.
No oversized source is truncated, silently repartitioned or admitted under the
larger standalone snapshot limit. These are bounded-input/output limits, not
an exact process RSS or free-disk guarantee; complete source and reconstructed
artifacts can coexist in memory.

This profile handles **one snapshot/part per journal**. Multipart orchestration
and transactionality across journals are outside its contract. A caller that
runs several parts must identify those separate contexts and cannot describe
them as one atomic transaction. The existing capture-set manifest/plan bytes and
partitioning code are unchanged.

## Run the public synthetic example

From the repository's `elf/` directory, use a separate run directory:

```bash
ELF_NOTION_RUN=$(mktemp -d)
python3 -B scripts/elf_notion_receiver.py identity
python3 -B -m elf_protocol.notion_snapshot manifest examples/notion-synthetic.snapshot.json > "$ELF_NOTION_RUN/manifest.jsonl"
python3 -B -m elf_protocol.notion_snapshot plan examples/notion-synthetic.snapshot.json > "$ELF_NOTION_RUN/plan.json"
python3 -B scripts/elf_notion_receiver.py bind examples/notion-synthetic.snapshot.json "$ELF_NOTION_RUN/manifest.jsonl" "$ELF_NOTION_RUN/plan.json" > "$ELF_NOTION_RUN/bindings.json"
python3 -B scripts/elf_notion_receiver.py preflight examples/notion-synthetic.snapshot.json "$ELF_NOTION_RUN/manifest.jsonl" "$ELF_NOTION_RUN/plan.json" "$ELF_NOTION_RUN/bindings.json"
python3 -B scripts/elf_notion_receiver.py create examples/notion-synthetic.snapshot.json "$ELF_NOTION_RUN/manifest.jsonl" "$ELF_NOTION_RUN/plan.json" "$ELF_NOTION_RUN/bindings.json" --journal "$ELF_NOTION_RUN/journal" --anchor "$ELF_NOTION_RUN/anchor.json" > "$ELF_NOTION_RUN/created.json"
python3 -B scripts/elf_notion_receiver.py inspect examples/notion-synthetic.snapshot.json "$ELF_NOTION_RUN/manifest.jsonl" "$ELF_NOTION_RUN/plan.json" "$ELF_NOTION_RUN/bindings.json" --journal "$ELF_NOTION_RUN/journal" --anchor "$ELF_NOTION_RUN/anchor.json" > "$ELF_NOTION_RUN/inspected.json"
python3 -B scripts/elf_notion_receiver.py resume examples/notion-synthetic.snapshot.json "$ELF_NOTION_RUN/manifest.jsonl" "$ELF_NOTION_RUN/plan.json" "$ELF_NOTION_RUN/bindings.json" --journal "$ELF_NOTION_RUN/journal" --anchor "$ELF_NOTION_RUN/anchor.json" > "$ELF_NOTION_RUN/resumed.json"
cmp "$ELF_NOTION_RUN/created.json" "$ELF_NOTION_RUN/inspected.json"
cmp "$ELF_NOTION_RUN/created.json" "$ELF_NOTION_RUN/resumed.json"
```

Check every exit code before consuming a redirected file. A shell can create an
empty file even when validation rejects output. The synthetic fixture should
complete all three captured-entity checks. Its receipt still reports no verified
entire-workspace coverage and no final publication readiness.

| Exit | Meaning |
| --- | --- |
| 0 | Valid command/result; `preflight` and `result` do not dispatch work |
| 2 | Invalid arguments, source, bindings, typed result or persistent state; no stdout result |
| 3 | Required local I/O failed |
| 4 | Valid `in_doubt` state; no automatic retry |
| 5 | Dispatch complete with at least one metadata-blocked outcome |

Real captures commonly return exit 5 because the connector omits required
coverage metadata. This is an executed blocked result, not a failed parser or a
completed application.

## Durable resume and constrained reconciliation

`NotionJournal` uses the existing journal's exclusive operation lock around both
typed outcome validation and dispatch/reconciliation. A generic operation
cannot interleave between the typed check and a later callback. Completed resume
performs zero repeated callbacks, including already blocked results.

A pending intent stops dispatch. `result ... --sequence N` emits the exact
recomputed typed result for review without opening a journal or performing
reconciliation. To resolve an actual pending intent, the operator must provide
its explicit sequence, exact intent hash, that exact result JSON and nonempty
bounded evidence through `reconcile`:

```text
elf_notion_receiver.py reconcile SNAPSHOT MANIFEST PLAN BINDINGS
  --journal JOURNAL --anchor ANCHOR
  --sequence SEQUENCE --intent-sha256 EXACT_PENDING_INTENT_SHA256
  --resolution REVIEWED_RESULT_JSON --evidence OPERATOR_EVIDENCE_FILE
```

Those are required arguments, not supplied defaults. Read the sequence and
intent hash from the inspected `journal_observation`; review the matching typed
result and actual source evidence before submitting a resolution. Reconciliation
records the result and evidence identity without invoking the adapter or
continuing later fragments. A later explicit `resume` performs the next work.

An arbitrary `done` cannot replace a metadata-blocked result. The CLI rejects an
unequal result before opening state, and the API repeats the exact check under
the operation lock. The wrapper also checks **all already committed results** on
open and before dispatch. If an operator bypassed it through generic journal
reconciliation and stored a contradictory result, the typed profile rejects
that state without silently repairing it or dispatching later fragments.

The underlying local Linux, trusted-ancestor, cooperative-writer and functioning
filesystem assumptions still apply. Actual process-crash tests are not hardware
power-loss guarantees. Coordinated rollback of all journal and trusted anchor
state remains undetectable without an external monotonic authority. There is
no general exactly-once or hostile-host guarantee.

## Evidence and remaining gates

`evidence/notion-receiver-verification.json` records the exact current source,
test logs, paired synthetic receipts, runtime settings and historical evidence
scope. Existing 229-test receiver receipts remain byte-identical historical
evidence at `d21c7eef4494c88f48dbab2e57de0249dc318758`; their documentation-file
bindings are read at that revision, not relabeled as current documentation.

The current full suite passed 267 tests with zero skips on both CPython 3.12.16
and 3.13.5. The fixed public-fixture harness executes bind, preflight, create,
inspect and completed resume for both the complete synthetic source and a
synthetic source with unknown metadata. It verifies complete receipt bytes
within each journal and unchanged journal/anchor bytes on completed resume:

```bash
PYTHONHASHSEED=0 PYTHONINTMAXSTRDIGITS=640 python3 -B scripts/check_notion_receiver.py
PYTHONHASHSEED=1 PYTHONINTMAXSTRDIGITS=0 /usr/bin/python3 -B scripts/check_notion_receiver.py
```

Use explicit interpreter paths for the installed versions being tested. The
recorded reports are `evidence/notion-receiver-python-3.12.json` and
`evidence/notion-receiver-python-3.13.json`. Both complete deterministic receipt
objects match across runtimes for each case; operational instance IDs differ.
The evidence harness is outside the registered adapter's execution path. Its
own source digest is recorded in each report and in the current aggregate.

The new controls cover malformed tails before state creation, cross-entity
binding and full-plan mismatches, source/code mutations, fixed resource limits,
unknown metadata, immutable inputs/results, exact typed reconciliation,
generic-reconciliation bypass, a compound-operation contention window,
completed-resume callback counting and an actual process exit after durable
intent. Repeated real-capture and Go receipts remain at their original source
identities because shared transformation code is unchanged.

This typed local verification closes one execution gap. Supported Notion
acquisition, explicit completeness evidence, complete files/comments/blocks,
actual rootless Podman, authenticated hardened bridges, other production
adapter semantics and final publication remain separate unsatisfied gates.
