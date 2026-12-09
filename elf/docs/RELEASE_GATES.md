# ELF benchmark integration release gates

This is a reviewable benchmark extension for draft ELF v0.1.0. A branch or draft pull request is not the final whole-workspace case-study release.

## Independently assessed claims

| Claim | Acceptance evidence | Current boundary |
| --- | --- | --- |
| ELF parser and plan replay | Fixed vectors, malformed-tail rejection, full-byte comparisons, independent implementations | Python and Go implementations; executed runtimes recorded in evidence |
| Notion snapshot bindings | Full input validation, byte-preserving content, metadata binding, mutation rejection, explicit missing metadata | Offline adapter and synthetic example; real captures are private |
| Repeatable core workload | Measured repeated trials, new processes, hash-seed perturbations, identical evidence digest across interpreters | Timing and environment metadata excluded from deterministic identity |
| Pinned HF archive identity | Exact revision, four file sizes and SHA-256 values, strict bounded NPZ decode | Public revision `2de315744e118112187bab768a1859b239c49cf8` |
| Retrieval over saved vectors | Recomputed integer dot matrix and float64 cosine, exact tie sets, repeated and permuted replay | Does not re-run model inference |
| Full Notion corpus | Supported enumerations exhausted, requested rows/files accounted for, explicit capture completeness | Connector discovery must report its actual coverage and remaining queue |
| Inference reproducibility | Repeated fresh inference with pinned model/tokenizer/toolchain, corpus and environment | Two full Linux runs reproduce all 693 public integer vectors and identical deterministic evidence; broader model/corpus and 10,000-run claims remain unproved |
| Deployment | Actual rootless Podman run and authenticated, hardened network adapters | Prepared packaging alone does not pass this gate |
| Final publication | All declared use-case gates satisfied; public evidence reviewed; unresolved owner decisions preserved | No final release tag or complete-workspace claim until these conditions hold |

## Running evidence

```bash
python3 -B -m unittest discover -s tests -v
python3 -B scripts/check_golden.py
python3 -B scripts/benchmark_replay.py > replay-benchmark.json
python3 -B scripts/benchmark_notion.py examples/notion-synthetic.snapshot.json > notion-replay.json
python3 -B scripts/verify_hf_archive.py /path/to/pinned-public-npz-files > hf-archive-verification.json
```

The HF archive and pinned fresh-inference runners use NumPy only as an optional offline dependency. When NumPy is absent, numeric unit tests explicitly skip; the core does not acquire or install it. A skipped numeric test is not a passing numeric test. The recorded actual NumPy runtime belongs in the associated environment evidence.

The fresh-inference profile verifies immutable pinned inputs before executing the known integer engine, restores source order, and compares complete output bytes. It was executed on Linux with CPython 3.12.16 / NumPy 2.3.5 and CPython 3.13.5 / NumPy 2.2.4, using different batch sizes and opposite row orders. The full evidence objects match. This covers the fixed 693-row public corpus and these two executed environments; it does not settle arbitrary model output, private Notion inference, generated application artifacts, or deployment. See [FRESH_INFERENCE.md](FRESH_INFERENCE.md).

The root CI workflow runs the core compatibility matrix and independent Go parity. Each recorded result must identify the tested commit and actual job conclusion. A configured workflow or a queued job does not establish success.

## Historical evidence remains historical

The existing repository describes its two-pass embedding result as preliminary. New retrieval calculations do not upgrade it to the planned 10,000 fresh model repetitions. Existing script and archive provenance remains attached to its original commit and HF revision; this extension does not overwrite those artifacts or reinterpret old PASS labels.

An external source's `Passed` property is source data, not evidence that this verifier performed its safety or quality assessment. Unknowns and owner decisions remain explicit.

## Captures larger than one snapshot

Use the separately named capture-source and capture-set profiles in [NOTION_CAPTURE_SETS.md](NOTION_CAPTURE_SETS.md). They retain the per-snapshot resource limits, preserve observed block entities, validate every part before writing, and bind the complete artifact inventory. The whole-set benchmark is scripts/benchmark_notion_set.py.
