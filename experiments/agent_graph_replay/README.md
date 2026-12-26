# Synthetic ELF–agent-graph retrieval replay

**Scope:** executable CPU-only conformance experiment using native SQLite FTS5,
deterministic mock vectors, and the existing pinned ELF canonicalizer. This is
a source-derived Python implementation. It does not build or execute the
agent-graph Rust crate and does not run the real preliminary-proof model.

The source inputs are pinned in [SOURCE_BINDING.json](SOURCE_BINDING.json).
The implementation is proposed for the embedding-proof repository; its existing
ELF core remains unchanged. The new CODEOWNERS path assigns review to the
repository's existing ELF owner, @igor-holt. This is a proposal, not approval
or a signature.

## Reproduce

Use CPython 3.10 or later with SQLite compiled with FTS5. No pip packages, model
weights, inference service, GPU, external corpus, or account credentials are used.
This snapshot was verified with CPython 3.12.16 and SQLite 3.53.1. Runtime differences
are committed and are not silently treated as identical conditions.

Run from the repository or private bundle root:

~~~bash
python3 -I experiments/agent_graph_replay/run_tests.py --output replay_evidence
python3 -I experiments/agent_graph_replay/run_experiment.py --output replay_evidence
~~~

The existing core must be at elf/elf_protocol/core.py and have SHA-256
48401bfdc08026cc9b9eb3bd79db7907c95a42b92ea3e4466d0c4941dd963b17.
The harness refuses to import a different file. Source baseline:
igor-holt/deterministic-embedding-retrieval-proof at
8ed0a29408f66c6f3c33a5d3c8df5fc31be33d2d.

The default matrix performs four cases × 100 repeated observations; four cases
× all 720 permutations of six documents; 54 tied-candidate cases; six deliberate
order-dependent cutoff controls; 17 transition observations; and 32 fresh
processes (two policies × hash seeds 0–15). Every observation retains a complete,
self-consistent replay record. The unit suite adds independent numerical oracles
and tamper/drift controls.

Outputs:

- results.json: exact matrix counts, assertions, commitments, runtime, and limitations.
- replay_records.jsonl: every observation; labels and observation numbers are outside the replay record.
- sample_records.json: named records for review.
- unit_tests.json and unit_tests.log: actually executed unit-test counts and log.

Durations and collection timestamps are report metadata, outside replay equality.
The runner deliberately overwrites its named output files; use a fresh directory
to preserve an earlier run.

## Relationship to the two sources

agent-graph's pinned test_hybrid_rrf_semantic_and_noop_fail_open verifies Noop
fallback for "WAL snapshot", then explicitly rebuilds with its four-dimensional
MockSynonymEmbedder and checks "credential jwt". It changes the query between the
two cases and does not itself test unchanged-query restoration or permutation.

This experiment retains those query/expected-hit analogues with synthetic
documents: fallback returns wal-new, and the available synonym mock returns
oauth first. It adds repeated execution, exhaustive small-corpus permutations,
tie and cutoff probes, availability transitions, partial coverage and restoration.

The preliminary proof states a 693-chunk, two-pass, one-VM smoke result and a
top-1 SET rule. Its maximizer-set claim differs from ordered top-k retrieval.
This experiment neither imports its PDF corpus nor validates its real vectors.
Duplicate text under different stable IDs is intentionally retained here.

### Source-derived mechanics and explicit local differences

| Component | This experiment |
|---|---|
| Lexical engine | Actual SQLite FTS5, unicode61, weights (1,2,2,0.8), negative bm25 as descending score |
| Mock | Four keyword-family axes, 1.0 or f32(0.02), plus explicit vector fixtures |
| Embedding input | First 2,000 code points of tools + space + skills + space + text; synthetic ordinary step documents |
| Numeric semantics | f32 inputs, left-fold f64 L2 accumulation, f32 normalized storage/query, left-fold f64 dot |
| Fusion | Binary64 RRF, K=60 by default, ranks start at 1, missing channel contributes zero |
| Candidate order | Score descending, timestamp descending, session ID ascending, sequence descending |
| Stable policy | Append immutable ASCII stable_id at every relevant sort, before LIMIT and before RRF ranks |
| Metadata-only control | Omit stable_id, deliberately retaining enumeration-order sensitivity |
| Candidate caps | Explicit configurable local caps; defaults 500. Upstream computes max(offset+clamped_limit+1,500) |
| Query syntax | Nonempty ASCII word conjunctions only; unsupported Boolean/prefix/fuzzy syntax is rejected |
| Rank modes | Relevance and recency. Clock-dependent balanced ranking is outside scope |
| Fallback | Unavailable provider, no matching stored vectors, query error or empty batch; exact stable reason enums |
| Strict query admission | Additionally reject empty, zero or wrong-dimension query vectors; explicitly committed local policy |
| Source query control | upstream_zero_score accepts empty/mismatched query vectors as zero-score semantic execution |
| Coverage | any reproduces the existential presence decision; complete is an explicit stricter alternative |
| Restoration | model_label models the same-label freshness decision; complete_snapshot rebuilds missing coverage/dimension |
| Data extraction | In-memory synthetic rows; no DuckDB extraction, live memory discovery, private transcripts or cached accounts |

The index model-label/coverage behavior is a reduced state model, not the full
upstream freshness/cache implementation.

## Canonical commitments

The local retrieval canonicalization profile is ELF-RETRIEVAL-C14N-1. It is not
a claim of RFC 8785 compatibility or an ELF protocol revision.

C(x) is UTF-8 JSON with sorted ASCII object keys, exact string values,
ensure_ascii=False, compact comma/colon separators, and one terminating LF.
Arrays keep their semantic order. No Unicode normalization occurs. Values are
strings, integers, booleans, null, arrays, or objects. Raw JSON floats and
nonfinite values are rejected.

For each versioned ASCII domain D:

~~~text
H_D(x) = SHA256(ASCII(D) || 0x00 || C(x))
~~~

All scores are exact IEEE-754 binary64 big-endian hex strings. All vector
coordinates are exact IEEE-754 binary32 little-endian hex strings. Signed zero
is retained. Display decimal formatting does not enter the commitment.

| Commitment | Scope |
|---|---|
| policy | Requested mode, ranking rule, every tie/cutoff rule, RRF K, tokenizer/weights, numeric profile, query grammar, admission, coverage, restoration and local profile IDs |
| inputs | Stable-ID-sorted corpus commitment, complete document fields, raw/trimmed query, compiled FTS expression, corpus size |
| execution | Actual mode, fallback reason, channels used/evaluated, provider configuration/outcome, index model/dimension/coverage, every stored normalized vector, actual raw and normalized query vector, exact runtime/code identities |
| invocation | Inputs fixed before query embedding: policy, logical inputs, runtime, stored vector snapshot and configured provider recipe/state. Actual generated query vector/outcome are excluded |
| conditions | Policy + logical inputs + actual execution commitments; this binds the numeric retrieval conditions after obtaining a query vector |
| provenance | Physical ingestion order and its digest, refresh action; kept separate from logical corpus identity |
| result | Ordered hit IDs and exact scores, both candidate rankings, score-maximizer set, bounded match count and pagination state |

For the metadata-only order-sensitive policy, physical ingestion order also
enters invocation and conditions. For the stable-ID policy it remains provenance:
the experiment asserts that this order is irrelevant.

Python hash seeds are intentionally varied and recorded in process observations.
The metadata-only control exposes unbound internal enumeration order: equal
*declared* commitments can still produce two orders. That control does not assert
that every physical process input was identical. A total ordering removes this
dependency in the tested fixtures.

The runtime binds the actual Python/SQLite version, SQLite source ID and compile
options digest, architecture, endianness, harness SHA-256 and pinned ELF core hash.
Exact byte equality is claimed only within that declared execution scope.

### Existing ELF integration

The harness loads the unchanged ELF core and creates four ordinary string-only
ESF-2026-GEN-V3 fragments binding policy, inputs, execution and result digests.
The existing status CRYSTALLINE is retained. The original ELF-C14N-1 canonical
manifest hash and deterministic plan bytes are computed and verified by that core.

This adds local retrieval evidence semantics around existing ELF fields. It
does not add protocol lifecycle states, execute directives, authenticate an
author, authorize an action, or prove truthful execution. An attacker who
controls the recorder can fabricate and rehash evidence. Independent execution,
trusted collection and signatures remain separate requirements.

## Comparison decisions

| Observation | Classification |
|---|---|
| Policy digest changes, including when output stays the same | policy_change |
| Corpus/query commitment changes | logical_input_change |
| Provider state, model/index snapshot or runtime changes | execution_condition_change |
| Same declared invocation but changed generated vector/outcome | execution_drift |
| Stable-ID policy, permuted corpus, identical output | permutation_invariant |
| Stable-ID policy, permuted corpus, changed output | order_invariance_violation |
| Metadata-only policy, physical corpus order changes | order_condition_change |
| Same declared conditions and ordered result changes | replay_divergence |
| Same declared conditions and result repeats | identical_replay |
| A digest/envelope or mode-consistency check fails | invalid_evidence |

Comparison uses the priority shown in the implementation. A policy change and
an environment change can occur together; policy_change is the leading category,
not an assertion that the policy is the only changed component. verify checks
integrity and limited mode consistency; it does not re-execute retrieval or
establish authenticity.

Invocation and effective-condition hashes are separate so an unexpected query
vector change cannot disappear into a benign environment-change label. The
tests inject such a changed vector under an unchanged declared mock invocation.

## Ties, sets and numerical limits

The result's top1_set is a diagnostic set of exact maximum-score IDs among
**admitted candidates before pagination**. It is not a guarantee of global
tie completeness after a candidate cap, and under recency ranking it need not
contain the first displayed result.

For three identical records, BM25 and semantic score-maximizer sets contain all
three IDs if the cap admits all three. Stable-ID ordering makes top-k display
deterministic. Hybrid RRF assigns different positional ranks even when each
channel's underlying scores are equal; that explicitly chosen policy can yield
a singleton score-maximizer set. This is not an embedding-determinism failure.

The crossed-rank fixture has lexical ranks A=1,B=2 and semantic ranks B=1,A=2:

~~~text
RRF(A) = RRF(B) = binary64(1/61 + 1/62)
exact binary64 encoding = 3fa0a6c92bff7560
~~~

The stable policy orders A then B; the missing-key control can retain either
enumeration order while preserving the same score-maximizer set.

The source-style normalized-f32 inner product is not exact mathematical cosine.
Rounding can make a self-score slightly greater than 1.0. Symmetrically structured
vectors can differ by one binary64 ULP after a fixed left-fold accumulation.
No tolerance grouping, quantization or clamping is silently introduced. Any such
change must receive a different policy commitment.

## Isolation and claim limits

The runner uses only synthetic literals, stdlib Python and CPU SQLite. Fresh
processes get a small environment allowlist, empty temporary HOME/TMPDIR, no user
site and disabled GPU environment. The parent can use -I; hash-seed probes use -s
because Python isolated mode ignores PYTHONHASHSEED.

Python audit hooks deny socket operations and test the guard explicitly.
They are not an OS network namespace or a sandbox against malicious native code.
No subprocess shells, model services, transcript discovery or paid inference are
part of the retrieval workflow.

Passing evidence demonstrates the finite synthetic contract on the recorded
runtime. It does not demonstrate:

- execution or passing status of the original agent-graph Rust tests;
- numerical parity with upstream's bundled SQLite or Rust floating-point implementation;
- deterministic real embeddings, the preliminary 693-chunk results, or a 10,000-run real-model verdict;
- arbitrary hardware, compiler, database, Unicode/tokenizer or execution-environment invariance;
- semantic relevance, ANN behavior, large-corpus recall, embedding restoration under a live service,
  full cache freshness, concurrent index mutation, or malicious-recorder resistance.

No remote repository write, external message, PR, or publication is part of
these scripts. Those remain separate actions requiring explicit approval.
