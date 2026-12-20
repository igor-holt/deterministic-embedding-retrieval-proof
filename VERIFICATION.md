# ELF v0.1.0-preview.1 verification

The preview uses the CLI and test source from [37a09cd9](https://github.com/igor-holt/deterministic-embedding-retrieval-proof/commit/37a09cd94308d39c88ccc5f92fb12e7669d0f782), including the integrations from [1055ea57](https://github.com/igor-holt/deterministic-embedding-retrieval-proof/commit/1055ea57607592c5c7644efdbdc87a15af8d5cdd) and [7d49d226](https://github.com/igor-holt/deterministic-embedding-retrieval-proof/commit/7d49d226f48231405ee77b7ac5c4057c366f74d7). The preview omits the original data and evidence directories. Only synthetic test inputs are included.

## Local checks on 20 December 2026

| Check | Observed result |
| --- | --- |
| CPython 3.13.18 with NumPy 2.5.5 on macOS x86_64 | 309 tests discovered, 196 passed, 113 Linux-only skips, 0 failures |
| Go 1.24.5 | Both test packages passed |
| Independent Python and Go comparison | 398 comparisons passed, covering 95 valid manifests in three modes, 106 invalid manifests and 7 plan verification cases |
| Fixed conformance fixture | Plan SHA-256 `25c5d7991393238d6adeec2078986763a492b124dcc961ba93b6f380d8c662e7` |
| Two-fragment CLI exercise | 30 plans matched the warmup, plan verification succeeded and both fragments passed preflight |

The fixed conformance fixture and the [receiver demo](elf/docs/AGENT_QUICKSTART.md) have different inputs and expected hashes. The inventory covers every preview file except SHA256SUMS itself. It checks local file integrity against the included list. It is unsigned.

## Reproduce from the preview root

```sh
shasum -a 256 -c SHA256SUMS
python3 elf/scripts/benchmark_cli.py
cd elf
python3 -B -m unittest discover -s tests -v
python3 -B scripts/check_golden.py
(cd go && go test ./... && go build -o ../elf-go ./cmd/elf)
python3 -B scripts/check_go_parity.py ./elf-go
```

The optional numeric tests require NumPy. Without it, those checks are skipped. The Go check uses a separate installation of Go 1.22 or later. For the Linux durability profile, see the [receiver procedure](elf/docs/RECEIVER_RECOVERY.md).

## Scope limits

These results cover local synthetic verification. Skipped Linux checks, integrated remote CI, production container enforcement, authenticated service connections, real signing-key custody, fresh external inference and full-workspace coverage are outside this evidence. There is no retrieval ranking, model advantage or commercial-readiness claim.
