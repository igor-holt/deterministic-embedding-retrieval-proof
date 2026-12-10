# Independent Podman receiver source and evidence review

**PASS for the reviewed native implementation and recorded artifacts. Actual
Podman build, execution and enforcement remain unverified.** This independent
review found no blocking defect within the documented trusted-host boundary.
It did not rerun the suites, open a journal session or invoke a container engine.

The reviewed local implementation is
`f9c335bc1b5930fd67bb688934ee75b99c7f88e1`, whose sole parent is
`84f62226beed752bd8ad148a8a3441f8946e41c6`. The local review commit is not an
assertion about a remote branch. The paired machine-readable review is
[podman-receiver-independent-review.json](../evidence/podman-receiver-independent-review.json).

## Verified artifact bindings

The independent audit read every declared file in the new aggregate, recomputed
its complete length and SHA-256, checked the relevant historical Git blobs, and
confirmed that all reviewed bytes remained unchanged at the end.

| Check | Verified result |
| --- | ---: |
| File declarations rehashed | 169 |
| Distinct reviewed files, including the new aggregate | 136 |
| Complete frozen source/document/test inventory | 84 files |
| Changed or added source/document/test files | 7 |
| Remaining source/document/test files exact at the base | 77 |
| Historical evidence files exact at the base | 49 |
| Historical typed bindings checked at `84f62226` | 20 |
| Historical generic bindings checked at `d21c7eef` | 17 |
| Unchanged protocol and Go files checked at the base | 20 |
| Files in the recipe's installed package/CLI inventory | 12 |

The aggregate is
[podman-receiver-verification.json](../evidence/podman-receiver-verification.json):
31,647 bytes, SHA-256
`ae6b0dcfa76a5a90e4a65ac12e2df8643ab5d9f8b1dd5cb834800a481e572bb1`.
Its frozen source inventory digest independently reconstructs to
`1810b4f61f600304b21cde4cceb752728e62cc3ca9518de677532d6ec248cb61`.
Existing `/elf/ @igor-holt` CODEOWNERS attribution covers the additions.

Both installed execution identities were independently reconstructed from their
recorded domain prefixes and complete ordered source inventories:

| Inventory | SHA-256 |
| --- | --- |
| Generic receiver, six files | `84c064d1e9430acc4971ff4b4d888f7bfd76aa8dd7537b46ce1c004c3c48b524` |
| Typed Notion adapter, nine files | `f1acbea80d0978b6e0341b92c7bbbf7adfcd54bbfd7bb0d3b64ba7316b0b0bcf` |

All source files copied by the recipe match the base revision. The two CLI
additions supply the previously missing installed paths without changing either
receiver. The runner has its own source binding; it does not enter those
execution inventories.

## Recorded native execution

The audit checked both complete raw logs against their declared hashes and
reconciled all 305 successful method lines with the terminal unittest counts.
Their ordered method inventories are identical. AST inspection confirms 38 new
focused test methods in `test_podman_receiver.py`.

| Recorded runtime | NumPy | Passed | Skipped | Recorded elapsed time |
| --- | --- | ---: | ---: | ---: |
| CPython 3.12.16 | 2.3.5 | 305 | 0 | 17.179 s |
| CPython 3.13.5 | 2.2.4 | 305 | 0 | 17.909 s |

These timings describe the submitted shared-host executions. This review did
not repeat those executions and makes no causal runtime-speed comparison.

## Source review

The fixed operation routes match the unchanged CLI interfaces. Artifact
assignments retain the explicit expected/artifact role order. Every source
operation prepares the complete bounded context before engine probing; state
arguments are admitted only for journal operations. The image recipe copies
only the two named scripts in addition to the existing package and introduces
no `RUN` instruction.

Each source file has its own read-only bind. Journal and anchor state use two
disjoint caller-owned private parent directories, including inspection, because
the unchanged journal needs its adjacent lock files and durability operations.
Exact inventory, link, ownership, mode, size, alias and source-overlap checks
precede exposure. The mount inventory rejects nested state mounts before a
nonrecursive bind can expose different underlying files.

The runner uses an argument list without a shell. Its probe requires literal
rootless/local flags, filters the inherited environment and keeps the fixed
no-network, no-pull, read-only-root and resource arguments. It does not retry,
repair, reinitialize, relabel or change permissions after a failure. Exact
reconciliation checks retain the typed receiver's source-derived verdicts;
the generic runner restriction does not retrospectively audit historical
generic outcomes.

The documented bind options and disabled healthchecks are supported by the
[Podman run interface](https://docs.podman.io/en/latest/markdown/podman-run.1.html).
The build/context rules and local/rootless inspection fields were checked
against [Podman build](https://docs.podman.io/en/latest/markdown/podman-build.1.html)
and [Podman info](https://docs.podman.io/en/latest/markdown/podman-info.1.html).
The parsed mount point and optional-field layout agree with the
[Linux mount inventory interface](https://docs.kernel.org/filesystems/proc.html#proc-pid-mountinfo-information-about-mounts).
Documentation compatibility does not establish execution on a particular host.

## Acceptance boundary

The native controls and staged copied-file tests establish the recorded host
behavior. They do not establish an image build, a trusted image digest,
rootless execution, cgroup or network enforcement, SELinux access, runtime
mount isolation or capacity for every admitted input. The actual approved-host
exercise remains specified in [PODMAN_RECEIVER.md](PODMAN_RECEIVER.md).

Trusted stable installation, source paths, mount topology and cooperative
writers remain required. A read-only container bind does not freeze host data.
The admission process runs outside the container memory cgroup. No new
cross-journal atomicity, exactly-once, hostile-host or hardware power-loss
guarantee follows.

Historical 267-test and 229-test evidence retains its original revisions.
Protocol, Go, real-capture transformation and inference execution source did
not change, so this review did not rerun those unrelated experiments. Entire
workspace coverage, authenticated bridge integration and final use-case
publication remain open. No private corpus or operational state is included
in these public review artifacts.
