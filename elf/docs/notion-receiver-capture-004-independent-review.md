# Independent audit of checkpoint004 typed receiver execution

**No blocking finding** in the two stored checkpoint004 executions or the inspected experiment harness. The audit verifies the complete frozen source, every recorded typed result and every terminal journal byte. It does not rerun dispatch or assert that missing source metadata has been resolved.

## Code and evidence scope

The reviewed implementation is **local commit `340a4964fe4bf4e563f199a2a6c63c9f9714b8e1`**. That identifier describes the local code reviewed; it makes no assertion about a remote branch, deployment or remote CI result. Execution identity is bound by the fixed installed-source inventories.

The companion machine-readable review records all nine installed adapter source files, their lengths and digests, and the exact public runtime-summary and experiment-harness bindings. The experiment harness is separately source-bound; it is not added to the production adapter inventory.

| Identity | SHA-256 |
| --- | --- |
| Experiment evidence | `6e3db72dd9fedf92ac13d7c8cd8d1544219260c7de284748a3e558bab6a70321` |
| Complete ordered seven-part deterministic evidence | `970d0082e44fdee10f4572525651ef2fa980a15f7f1e20572c60aa805b8f743d` |
| Typed installed adapter sources | `f1acbea80d0978b6e0341b92c7bbbf7adfcd54bbfd7bb0d3b64ba7316b0b0bcf` |
| Generic installed receiver sources | `84c064d1e9430acc4971ff4b4d888f7bfd76aa8dd7537b46ce1c004c3c48b524` |
| Experiment harness source | `fe6a176941acc08709615918e3482ec8bfd32350392713c943f3f82c2af32e74` |
| Frozen original source | `63c3ea1cd601d010f54c4cb2148c354e9c622eb3d075366dcd6dd979ec8667c5` |
| Frozen artifact index | `eee56d11d3b21c1e2096cd8896899ff524fef89e0fb0ce3c654293cad3a860d5` |

## Independent checks

| Check | Verified result |
| --- | --- |
| Original frozen source | 48,922,491 bytes; raw and canonical identities match |
| Frozen artifact inventory | Exactly 23 artifacts; all lengths and hashes rechecked |
| Original entities and partitioning | All 12,185 entities match the seven parts exactly, including content and metadata; every part retains the original complete scope |
| Installed implementation inventory | Nine fixed source files, all matching the typed identity |
| Native execution outputs | Two recorded runs: CPython 3.12.16 and 3.13.5 on Linux x86_64 |
| Parts per runtime | 2,000 / 2,000 / 2,000 / 2,000 / 2,000 / 2,000 / 185 entities |
| Independently rebuilt entity outcomes | 24,370 across the two executions |
| Complete typed receipts | 14, with exact evidence objects and digests verified |
| Receiver bindings | 14; paired binding bytes are equal |
| Journal records | All 48,754 records reconstructed and compared byte-for-byte |
| Final anchors | All 14 reconstructed and compared byte-for-byte |
| Operational instances | All 14 distinct, including across runtimes |
| Complete paired deterministic evidence | Objects and all 15,784,786 encoded bytes agree |
| Reviewed input/state preservation | 122 reviewed files rehashed before and after the main audit; no bytes changed |
| Public copies | Both runtime summaries and the copied experiment harness exactly match the reviewed source artifacts |

Each reconstructed result was independently checked against the original entity content and metadata and against the frozen coverage row. The audit verified exact status, code, blocker list, work name, raw and canonical snapshot identities, entity/text identities, fragment-report digest and capture-report digest. Complete invocation headers and result-origin fields also match.

Journal reconstruction used the recorded instance identity, verified context, exact bound invocations and independently rebuilt results. Every creation, intent and outcome record was rebuilt, including its predecessor and domain-separated digest. Complete journal bytes, record counts, committed lengths, final heads, anchors and permanent lock bytes all agree with the stored state. There are no pending terminal intents or reconciliation-origin substitutions in these executions.

## Inspect and completed-resume evidence

The inspected harness captures and validates all 23 pinned artifacts and prepares all seven complete contexts before creating the experiment output directory or the first journal. Each journal remains a separate execution context.

For each part, the harness creates and completes the journal, closes it, and captures a mapping of all existing committed file bytes. A fresh reopen compares the entire inspection receipt with the original receipt and compares that file mapping again. A second fresh reopen calls completed resume and repeats both comparisons. The receipt artifact is written only after both preservation checks pass.

The comparisons cover committed file bytes and file-path inventory, including bindings, journal, anchor and permanent locks. They do not assert unchanged filesystem timestamps or other metadata. This independent review inspected those source-bound assertions and verified their resulting artifacts; it did not rerun the historical inspection/resume transitions.

The harness also rechecks installed source identity, the fixed inventory and its own source bytes before emitting its passing report. The public copied harness is byte-identical to that reviewed source.

## Outcome and remaining boundaries

Both executions complete dispatch with **12,185 blocked results**. The frozen scope contains 60,800 expected entities, 48,615 missing expected entities, no undeclared captured entities, and 905 unresolved child references. Visibility, truncation and unknown-block coverage remain null for all captured entities; revision remains null for 648. These observations are preserved without inferred defaults.

The experiment verifies captured bytes, provenance bindings and observed metadata. It does not execute requirements written in source pages or establish product completion. Entire-workspace coverage and full-use-case publication readiness remain false.

There is one recorded experiment per runtime. The elapsed times are observations from a shared host and do not establish a latency guarantee or causal performance difference. Seven independent journals do not form an atomic multipart transaction, and complete-set preflight does not create a global exactly-once guarantee.

Source hashes and receipts remain identity assertions under the documented trusted installation/host, cooperative-writer and filesystem assumptions. No additional authentication, hostile-host attestation or hardware power-loss guarantee follows from this audit.

Private source text, raw identifiers, URLs, entity-level receipts and operational instance identifiers are excluded from this report. Actual rootless Podman, authenticated hardened egress and bridges, supported complete workspace acquisition, production semantics and final publication remain separate unsatisfied gates.
