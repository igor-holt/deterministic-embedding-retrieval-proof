# Bounded Notion capture sets

An observed Notion inventory can exceed the snapshot adapter's 10,000-entity limit. The capture-set adapter handles this with explicit partitions. It preserves the existing snapshot count and byte limits and never discards records.

These are separate local adapter profiles, not amendments to draft ELF v0.1.0, lifecycle decisions, ownership rules or a manifest-release versioning policy.

## Inputs and limits

**ELF-NOTION-CAPTURE-SOURCE-1** is a normalization input with exactly three fields: schema, scope, and entities. Its scope and entity records have the same explicit fields and meanings documented in NOTION_USE_CASE.md. It is distinct from ELF-NOTION-SNAPSHOT-1; an oversized legacy snapshot is still rejected.

| Boundary | Limit |
| --- | ---: |
| Capture-source input | 256 MiB |
| Captured entities across the set | 100,000 |
| Default entities per part | 2,000 |
| Default snapshot bytes per part | 32 MiB |
| Maximum configurable part limits | Existing 10,000 entities / 64 MiB |
| Individual captured text | Existing 4 MiB |
| Combined generated files | 512 MiB |

All bounds fail closed. An entity plus its explicit scope must fit one part; it is never split through its content or silently dropped. Large observed inventories do not establish a complete workspace.

The only accepted numeric entity field, unknown_block_count, is null or an integer from 0 through 9,223,372,036,854,775,807. Decimal integer tokens are bounded before conversion in both input profiles, so acceptance does not depend on CPython's process-wide decimal-digit limit. Negative counts, booleans, floats and larger counts are rejected. This is an explicit local adapter bound, not an owner protocol amendment.

The cumulative encoded snapshot size is checked before materializing each part. This includes every repetition of the complete scope, so a one-entity part setting cannot defer a quadratic scope-allocation overflow until after all parts have been built. Manifest, plan, report and index bytes remain subject to the combined output budget. Plan serialization checks UTF-8 byte counts, including the final LF, before extending its output buffer beyond the verifier's limit. The plan mapping, input records and individual escaped-string chunks still consume memory; these are output bounds, not an exact process-memory guarantee.

The observed entity kinds are page, database, data_source, view, and block. The block kind is retained explicitly when returned by the connector. It is never coerced to page; absent block metadata remains null.

## Deterministic partitioning

The adapter rejects duplicate JSON keys and duplicate entity IDs across the entire input. It sorts entities and child-reference sets by exact IDs, preserves all text without Unicode normalization, and greedily fills parts in that order until the next record would exceed the declared entity or encoded-byte budget.

Every part uses the snapshot validator and its original resource limits. All parts, including the last, must validate before any artifacts are returned or written. Each receives its own normal snapshot, generated ESF manifest, and complete non-executing plan. The same original scope is retained in every part.

Generation reuses one validated immutable manifest to produce its canonical bytes and bounded plan once per part. It does not repeatedly reconstruct the same manifest for an internal self-check. Verification of caller-supplied files still rebuilds the expected artifacts and compares every byte. The reuse change preserves pre-change artifact bytes for the recorded one-part, two-part, 10,001-entity synthetic and private 3,177-entity cases; those results and the bounded performance comparison are in `evidence/capture-reuse-comparison.json`.

The index.json file, under **ELF-NOTION-CAPTURE-SET-1**, binds:

- The raw source hash and a separate domain-separated canonical source hash.
- The declared partition settings and entity count.
- Every part's sequence, entity count and canonical snapshot hash.
- Exact filenames, sizes and hashes for every snapshot, manifest and plan.
- The exact coverage-report bytes through their size and hash.

The index has no self-hash. Its hash belongs in an external verification receipt. Raw-source formatting changes its raw hash and the bound index, while inventory-order changes preserve the canonical source hash and part bytes.

## Whole-set coverage

The global report resolves expected IDs and child references across the union of all parts. A reference from one part to another is not missing globally. Uncaptured references remain missing; duplicate IDs are rejected before partitioning.

Visibility, revision, truncation and unknown-block metadata retain explicit nulls. Per-fragment reports retain their actual blockers and part sequence. Source assertions cannot self-certify entire-workspace coverage or final publication readiness.

Database acquisition must preserve the full query status. A terminal has_more: false response can carry request_status.type: incomplete and query_result_limit_reached. Record pagination exhaustion separately from exhaustive enumeration. If request status is omitted, record that fact rather than inventing it. Capped queries require an independently justified exhaustive partition or an explicit remaining coverage gap.

## CLI

The public example is synthetic and contains no private workspace content:

~~~bash
python3 -B -m elf_protocol.notion_capture_set index examples/notion-synthetic.capture-source.json
python3 -B -m elf_protocol.notion_capture_set build examples/notion-synthetic.capture-source.json /path/to/new-capture-set
python3 -B -m elf_protocol.notion_capture_set verify examples/notion-synthetic.capture-source.json /path/to/new-capture-set
python3 -B scripts/benchmark_notion_set.py examples/notion-synthetic.capture-source.json
~~~

Use the same explicit --part-entities and --part-bytes options for building and verifying a nondefault partition. Verification rebuilds the expected complete file set from the supplied source. It does not trust paths or claims inside the stored index. Missing, extra, swapped, truncated or changed files invalidate the complete set.

Build creates a new directory with private permissions and writes index.json last. Existing destinations are never overwritten. Invalid source input creates no directory. An I/O failure may leave incomplete files for inspection; there is no success response, automatic deletion, or claimed transactional rollback.

The operator supplies a trusted, stable directory path and its ancestors. Final directory and artifact symlinks are rejected. Ancestor symlinks and hostile concurrent directory replacement are outside this offline helper's confinement guarantee; it is not a production sandbox or an authenticated bridge receiver.

## Benchmark evidence

The set runner validates and builds every part, then compares every generated file byte for byte across all measured repetitions. Two fresh Python processes with different hash seeds rebuild the complete artifact index. The negative control changes captured text and requires the old part manifest to fail against the changed snapshot.

The evidence digest contains only aggregate counts, code identities and artifact hashes. Runtime observations and timings are separate. Entity IDs, titles, source URLs, body text, free-form scope evidence and detailed fragment reports are excluded from the printed benchmark report.

Exact replay proves the deterministic transformation of the frozen accepted source under the tested code. It does not prove live-query stability, author authentication, inventory completeness, public access, empirical matching quality, model inference determinism, or implementation of product requirements described in the source text.
