# Pinned fresh embedding replay

`ELF-FRESH-EMBEDDING-REPLAY-1` is a local benchmark profile for one public corpus,
one pinned integer embedding engine, and one model revision. It does not amend
ELF v0.1.0, run manifest directives, or make a claim about arbitrary models or
Notion text. The optional runner is `scripts/verify_fresh_embeddings.py`.

## Input identity and execution boundary

The runner requires exact byte counts and SHA-256 for all of these inputs before
it imports the engine or invokes inference:

| Input | Fixed identity |
| --- | --- |
| Engine code, pins and two integer tables | `igor-holt/speedrunpapi`, commit `8479566cfd3b008f927184d32ac9b6a98deec3a5`, directory `proofs/exact-embeddings` |
| Weights, vocabulary and config | `sentence-transformers/all-MiniLM-L6-v2`, revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` |
| Corpus and first-pass NPZ | `igorholt/deterministic-embedding-retrieval-proof`, HF revision `2de315744e118112187bab768a1859b239c49cf8` |

The source constants enumerate every required filename, byte count and hash.
There is no CLI option to accept new pins, execute caller-supplied source, use
another model, or substitute a private corpus. NumPy is optional and is loaded
after file identity and NPZ structure checks. It is not added to the ELF core.

Each input is captured into immutable bytes from a regular file. The final path
component may not be a symlink; descriptor checks reject nonregular files, and
nonblocking opening avoids waiting on named pipes. Ancestor directories and the
running Python/NumPy environment must be trusted. This is not a filesystem
confinement guarantee against an adversarial host.

Only the verified engine bytes are compiled. The engine reads private temporary
copies of the verified pins, tables and model data, so later edits to the input
paths cannot change the selected inputs. Its downloader is replaced before
tokenizer/model calls by a resolver that accepts only the exact staged local
model files and checks their hashes again. It never falls back to a URL. This
audited application boundary is not OS network isolation and does not satisfy
the separate rootless Podman or hardened bridge deployment gates.

The upstream engine uses assertions for arithmetic bounds. Optimized Python
execution (`-O` or `PYTHONOPTIMIZE`) is rejected before input capture rather than
silently disabling those invariants. Missing files, changed bytes or unavailable
dependencies return a structured diagnostic and no stdout receipt.

## Reproduce

Stage inputs separately through approved egress. The runner performs no network
acquisition. Engine files belong under `ENGINE`, the three model files under
`MODEL`; corpus and archive paths are explicit. Do not run the upstream download
entry point as a substitute for this preflight.

```bash
python3 -B scripts/verify_fresh_embeddings.py \
  "$ELF_ENGINE_DIR" "$ELF_MODEL_DIR" "$ELF_CORPUS_FILE" "$ELF_ARCHIVE_FILE" \
  --batch 32 --order forward --selection full > fresh-forward.json

python3 -B scripts/verify_fresh_embeddings.py \
  "$ELF_ENGINE_DIR" "$ELF_MODEL_DIR" "$ELF_CORPUS_FILE" "$ELF_ARCHIVE_FILE" \
  --batch 16 --order reverse --selection full > fresh-reverse.json
```

`--batch` is required and bounded to 1..32. `--order` is `forward` or `reverse`.
`--selection full` uses all 693 rows; `probe` uses the fixed indices
`0,99,199,299,399,499,599,692`. Both selection and order are explicit. Run
comparisons in fresh processes; each invocation loads and executes the model.
The original 25-run archive retrieval receipt remains a separate measurement.

For reverse execution, every output is restored to its exact selected source
row before comparison. Shape and dtype are checked without coercing an invalid
engine result. All vector components and complete vector bytes are compared.
A differing output produces a `DIFFERENT` receipt and exit status 2; it cannot
become PASS because a digest happens to be present.

## Receipt and interpretation

The deterministic evidence binds the runner and archive adapter source hashes,
all source/model/input file hashes,
selected row indices, token IDs in source order, output shape/dtype, complete
vector comparison and mismatch identities. Runtime, Unicode database version,
requested thread environment, batch/order, observed clamp counts and timings
are recorded separately. The evidence digest excludes observational values so
equal outputs from intentionally varied execution settings can be compared.
Requested thread environment variables are not a measurement of actual BLAS
thread counts.

The full pinned archive vector SHA-256 is
`e3e0215c3f192fc8ae54c1fdb7cdb17d39966276cce9b528eef5880bdf0efb13`.
Matching it after fresh execution is evidence for the tested engine, inputs and
environment. It does not prove 10,000 independent repetitions, equality for all
Unicode text, matching-quality improvements, bit identity with the original
floating-point model, cross-platform behavior on unexecuted hosts, or deterministic
generation of arbitrary application code.

The runner snapshots approximately 91 MB of pinned model data and makes private
copies before inference. Its maximum pinned-file size is 96 MiB; this is an input
bound, not a bound on whole-process RAM. Model arrays and batch activations need
additional memory. The small offline plan-conformance Podman resource profile
is not presented as a measured model-inference resource configuration.

Upstream baseline claims remain attached to upstream sources. New receipts must
identify the actual source revision, runner hash, runtime and observed result.
No new license grant or permission to publish private source material is added.

## Executed evidence

The two full local runs on Linux x86_64 both passed on all 693 rows and 384 int16
components per row. Each invocation loaded the model and executed inference.

| Runtime | Execution order | Inference time observed | Complete vector comparison |
| --- | --- | ---: | --- |
| CPython 3.12.16 / NumPy 2.3.5 | Batch 32, forward | 180.214 s | PASS, 693/693 rows |
| CPython 3.13.5 / NumPy 2.2.4 | Batch 16, reverse | 656.542 s | PASS, 693/693 rows |

These settings vary together, and host load was not controlled. The timings do
not isolate a Python, NumPy or batch-size performance effect. Both receipts have
identical complete deterministic evidence, with SHA-256
`0c2d4cb10613a11c875bd5247e06096acdc71d971184b8d988baae74fdc5a8d0`.
The evidence binds runner SHA-256
`9d25a68a948aec6d87d1eb38d1352b10c87481e781f6090cbe5fe9fd6ff4a78d`
and the archive adapter source separately.

Eight real-input negative controls changed one bit, without changing file size,
in the engine, vocabulary, corpus and NPZ, on each Python runtime. Every run
rejected the changed file before inference, returned exit 2 and emitted no
stdout receipt. Site packages were disabled in these controls, so rejection
preceded optional NumPy loading. The integrated 177-test suite passed without
skips on both runtimes; it includes 16 fresh-runner boundary and numeric-fixture
tests, not 16 extra full-model runs.

Two externally executed macOS raw receipts are retained separately under
`evidence/external/`. Their exact bytes match the hashes in the originating
handoff and report the same 693 vector outputs using a different runner. The
local verifier did not operate that Mac host; those files are external evidence,
not runs of this new runner on macOS. They must not be substituted for its local
input preflight, source bindings, or OS-isolation requirements.
