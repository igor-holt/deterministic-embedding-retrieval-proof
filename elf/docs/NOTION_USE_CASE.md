# Notion as an ELF assurance use case

This integration treats Notion as a **knowledge corpus and source-bound verification workload**. It captures connector-visible text and metadata, freezes those bytes, generates deterministic ELF verification directives, and checks the complete manifest and plan. It does not implement every product specification mentioned in the corpus or execute instructions found in source pages.

The adapter is `ELF-NOTION-SNAPSHOT-1`, a local implementation profile. It does not change the owner's draft ESF record schema, ratify additional lifecycle states, or settle ownership and commercial decisions.

## Exact boundary

An entity capture explicitly contains `id`, `url`, `kind`, `title`, `visibility`, `revision`, `content`, `truncated`, `unknown_block_count`, and `child_ids`. Missing visibility, revision, truncation, or unknown-block information is recorded as JSON `null`. Null is not converted to an empty value, successful capture, public permission, or zero unknown blocks.

`content` is the exact Unicode text exposed by the acquisition tool. The adapter does not assert that this text is a lossless export of Notion's internal blocks, comments, uploaded files, historical versions, or permissions. Preserve the original connector responses as separate private acquisition evidence.

The inventory has an explicit scope, expected IDs, completeness assertion, evidence description, and limitations. Duplicate IDs and JSON keys invalidate the snapshot. Invalid UTF-8, lone surrogates, unknown fields, wrong types, and omitted fields fail before a manifest is emitted. Input is bounded to 64 MiB, 10,000 entities, and 4 MiB of content per entity. Generated manifests and plans are also bounded; a plan that its verifier could not accept is rejected before output.

Unknown block counts must be null or integers in 0..9,223,372,036,854,775,807. Both snapshot and capture-source decoders bound decimal integer tokens before conversion; accepted inputs and numeric-range diagnostics are independent of the interpreter's decimal-digit setting. Generated plan serialization counts UTF-8 output bytes and the final LF before extending its buffer, reusing the already validated manifest. The snapshot verifier uses the same bounded reconstruction. Existing accepted canonical bytes are preserved.

## Deterministic transformation

1. Validate the complete immutable input snapshot.
2. Sort the inventory and child-reference sets by exact source ID. Preserve every source text value and its internal order without Unicode normalization.
3. Encode compact, sorted-key UTF-8 JSON with a final LF.
4. Compute a raw source hash and a separate domain-separated canonical snapshot hash.
5. Generate one `notion_snapshot` ELF fragment per captured entity, in sorted source-ID order. The module ID uses the full SHA-256 of its exact source ID.
6. Bind each fragment to the canonical snapshot digest, complete entity digest, text digest, source ID and URL, observed revision, and observed visibility.
7. Generate the existing `ELF-PLAN-1` plan and verify the entire manifest and plan byte for byte.

Sorting an inventory set is specific to this adapter. Existing authored ELF manifests still preserve their supplied fragment order. A generated `CRYSTALLINE` fragment locks the adapter's byte-verification work; it does not assert that the source page is correct, public, complete, or fully implemented.

Source page prose is data. The generated target is the local **ELF Notion snapshot verifier**. No page text is interpolated into executable instructions, shell commands, or model prompts.

## Run the public synthetic example

From the `elf/` directory of the benchmark repository:

```bash
python3 -B -m elf_protocol.notion_snapshot validate examples/notion-synthetic.snapshot.json
python3 -B -m elf_protocol.notion_snapshot manifest examples/notion-synthetic.snapshot.json > notion.manifest.jsonl
python3 -B -m elf_protocol.notion_snapshot plan examples/notion-synthetic.snapshot.json > notion.plan.json
python3 -B -m elf_protocol.notion_snapshot verify examples/notion-synthetic.snapshot.json notion.manifest.jsonl notion.plan.json
python3 -B -m elf_protocol.notion_snapshot report examples/notion-synthetic.snapshot.json
python3 -B scripts/benchmark_replay.py --manifest notion.manifest.jsonl
python3 -B scripts/benchmark_notion.py examples/notion-synthetic.snapshot.json
```

Check each exit code before consuming redirected files. A shell may create an empty output file even when validation rejects input. A successful byte-verification command is not a publication or coverage approval.

## Coverage and publication gates

| Gate | Evidence needed |
| --- | --- |
| Byte replay | Same frozen snapshot yields exactly identical canonical snapshot, generated manifest, and complete plan; mutations invalidate old bindings |
| Capture metadata | Explicit false truncation, zero unknown blocks, observed revision and visibility for every entity; missing metadata remains blocked |
| Declared inventory | Every expected entity captured exactly once, no undeclared entities, no uncaptured child references |
| Workspace coverage | Exhausted supported page, teamspace and database enumerations, including the requested archive scope; capped searches do not establish completeness |
| Files and other content | Explicitly account for uploaded media, attachments, comments, synced blocks, transcripts and unsupported block types |
| Access and public use | Public content is explicitly observed as public, or a separately reviewed publication sample is approved; synthetic labels never override restrictive or unknown visibility |
| End-to-end implementation | Execute the declared use-case acceptance criteria and retain its input, output, runtime and repository identities |
| Production execution | Verified Podman runtime, immutable toolchain/image bindings, hardened egress when networking is required, and authenticated adapters |

The local report intentionally does not self-certify entire-workspace coverage or full use-case publication readiness. Those properties require acquisition and implementation evidence beyond a JSON snapshot. `declared_scope_ready` only checks the supplied inventory and capture metadata. `public_content_scope_clear` requires every entity's visibility to be explicitly public; it is not an independent ACL audit.

The public fixture contains three synthetic entities and no private workspace source. Actual snapshots, entity-level reports, acquisition queues, signed file URLs, and raw responses stay private. Public assurance reports contain only reviewed aggregate measurements and source-code/artifact identities.

## Reproducibility limits

The guaranteed transformation is a deterministic function of a frozen accepted snapshot under the tested implementation. Live Notion content can change during acquisition; the connector may omit data or serialize it differently. A content hash establishes byte identity, not author authentication, semantic adequacy, ACL preservation, or reproducibility of model-generated work.

Fresh model inference, cross-hardware inference, and any production receiver are separate gates. The Gemini synthetic benchmark is not evidence of live API determinism. The archived-vector benchmark demonstrates archived input identity and newly computed retrieval over those inputs.

## Captures larger than one snapshot

Use the separately named capture-source and capture-set profiles in [NOTION_CAPTURE_SETS.md](NOTION_CAPTURE_SETS.md). They retain the per-snapshot resource limits, preserve observed block entities, validate every part before writing, and bind the complete artifact inventory. The whole-set benchmark is scripts/benchmark_notion_set.py.
