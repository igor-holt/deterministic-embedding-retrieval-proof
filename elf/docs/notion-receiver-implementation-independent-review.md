# Independent review of the typed Notion receiver

**No blocking defect found** in local commit `340a4964fe4bf4e563f199a2a6c63c9f9714b8e1` within the documented local typed-verification boundary. This identifies the local code reviewed; it makes no assertion about a remote branch, deployment or remote CI result.

## Review scope

The review read the new module, CLI, synthetic evidence harness, all 38 typed tests, the relevant unchanged snapshot/receiver/journal implementation, and current documentation. It independently reconstructed stored evidence without rerunning the full suites or journal experiments. Reviewed source files remained unchanged and the implementation worktree remained clean.

The machine-readable companion report records the exact nine-file installed adapter source inventory, reviewed aggregate and deterministic evidence identities.

## Independently verified evidence

| Check | Result |
| --- | --- |
| Current aggregate file bindings | 33 declarations across 24 unique files; every byte length and SHA-256 matches |
| Typed execution source inventory | Nine fixed local files; all actual production typed local execution imports are covered |
| Historical evidence | All 39 files byte-identical to d21c7eef; complete inventory and inventory digest match |
| Historical generic receiver file bindings | All 28 nested declarations verified at d21c7eef, including historical documentation |
| Existing protocol and Go files | All 19 preexisting files unchanged |
| Stored full-suite logs | 267 passing tests and zero skips per runtime: CPython 3.12.16 and 3.13.5 |
| New typed tests | 38: 29 preparation/journal tests and nine CLI tests |
| Synthetic evidence | Four full receipts, 12 entity outcomes, 28 journal records and four anchors independently reconstructed |
| Cross-runtime comparison | Complete deterministic objects and encoded bytes equal for each case; operational instance IDs distinct |

The complete synthetic case has three done results. The metadata-blocked case has two done results and one blocked result. Both preserve false entire-workspace coverage and publication readiness.

## Findings

### Complete admission before execution

Preparation validates the complete immutable snapshot, reconstructs the entire generated manifest and plan, and compares their exact bytes. Every entity, target, directive, note and provenance binding is fixed before the generic preflight admits the context. The generic layer then verifies the complete ordered invocation inventory, trusted code identities and explicit snapshot input. The CLI completes both layers before opening or creating a journal.

Malformed final entities, cross-entity notes, changed content, target-case changes, malformed final bindings and altered plans reject the complete context. A raw-source whitespace change invalidates the previous raw binding even if canonical identity remains equal.

### Immutable outcomes and exact reconciliation

Snapshot data, result tuples and scalar capture summaries are immutable through the public API. Receipt mappings are fresh, so caller mutation does not change future results. Captured source prose remains data and cannot select effects.

Reconciliation must equal the complete recomputed typed result, including status, code and details. A supplied done cannot replace missing-metadata blockers. The CLI rejects a contradictory result before state opening; the API repeats the check while holding the session operation lock.

The wrapper audits all committed outcomes on open and before further dispatch. A contradictory result inserted through generic reconciliation causes rejection without repair or subsequent typed dispatch.

### Compound operation boundary

Typed auditing and dispatch/reconciliation share the underlying nonblocking operation lock. The reviewed contention test pauses after typed validation and confirms that receipt access, generic dispatch and close cannot interleave.

The actual process-exit test worker exits after the durable intent commit returns. Its test verifies in-doubt recovery, false-result rejection, exact blocked-result reconciliation and a later explicit resume. This review inspected that test; it did not rerun it.

### Resource and claim boundaries

The 16 MiB snapshot, 8 MiB manifest, 64 MiB plan, 4 MiB binding and 10,000-fragment ceilings remain enforced. Derived reports and typed deterministic receipts are bounded at 64 MiB; outcomes are checked against the 2,048-byte result limit before preparation returns. Existing entity, line, journal-record, journal-size and reconciliation-evidence limits also remain applicable. Lowered budgets cannot silently omit entities or repartition data.

These are admission and output bounds, not exact process-memory or free-disk guarantees. Each journal handles one explicit snapshot or part; whole-set transactionality is outside the profile.

Unknown visibility, revision, truncation and block coverage remain unknown and blocked. Known private visibility can satisfy the narrow observed-metadata check without granting public distribution. Individual done results and all_done do not establish complete workspace acquisition, source correctness or implementation of requirements written in a page.

## Limits of this review

Stored test logs and source-bound harness evidence were verified; full suites, crash tests and historical inspect/resume transitions were not recreated. Source hashes remain identity assertions under the documented trusted installation, host and cooperative-writer assumptions. No arbitrary model-output determinism, hostile-host authentication, power-loss or general exactly-once guarantee is added.

The separate checkpoint004 execution requires its own independent audit. Workspace completeness, production adapter semantics, actual rootless Podman, authenticated hardened bridges, owner-held decisions and final publication remain unsatisfied separate gates.
