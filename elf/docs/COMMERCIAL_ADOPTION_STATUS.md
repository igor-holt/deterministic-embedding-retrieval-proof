# Commercial adoption status (ELF integration)

**Status:** draft / technical evaluation. Not a release approval or license grant.

## Integrated (on `main`)
Candidate `238685404822ce1d173c71f4fcc155c0391f9513` ("Expose artifact and typed Notion receiver commands for agent evaluation", verified bundle sha256 `05bf4123f614f3cdcc0e927d5fb5a531401105333623d0e6d68b340555aa29c1`) integrated onto `main` `8ed0a294` (conflict-free; base delta was workflows-only).

Delivered:
- `elf/elfctl` — agent/CI entrypoint (capabilities, manifest validate/plan/verify, artifact/notion identity+preflight).
- `elf/capabilities.json` — machine-readable capability/evidence inventory.
- `elf/docs/AGENT_QUICKSTART.md` + `elf/docs/agent-guide.html` — quickstart and agent guide.
- `elf/scripts/benchmark_cli.py` — warmup/measure/verify/preflight benchmark.
- README quickstart links.

Published commits: `1055ea57607592c5c7644efdbdc87a15af8d5cdd`, `7d49d226f48231405ee77b7ac5c4057c366f74d7`, `855db36b35afd601f9cba79f684d19f15186baf4` (docs portability fix). Tracking: https://github.com/igor-holt/deterministic-embedding-retrieval-proof/issues/3.

## Verified (local, integrated tree `64d12bb304e96e022e37be22d8b88cf7cb83a5ca`, 2026-12-19, macOS x86_64)
- CPython 3.12.16 / 3.13.18 / 3.13.18+NumPy 2.5.5: 309 tests OK (196 pass / 113 skip with NumPy == receipts; 17 delta is NumPy-gated).
- `check_golden.py` PASS; `benchmark_replay.py --trials 30 --warmup 2` PASS (0 mismatch); `benchmark_notion.py` PASS (mutation control rejects tampered body).
- `elfctl` end-to-end PASS (demo plan sha256 `8e8f0a4e3758e587b59ff301db08a18da4a87205a6d255efc3d012ae836952ca`).
- Go 1.27.5 (checksum-pinned) conformance + 398-comparison Python↔Go parity PASS.

Historical/remote (not re-run tonight): macOS self-hosted conformance run 48429991892 GREEN @ `82d12a9`; Linux Podman run 48452908783 SUCCESS incl. race @ `82d12a9`; ori guest build byte-identical @ `2386854`.

## Blocks / follow-ups (must be resolved before commercial offer)
- Rights decision recorded on 20 December 2026 in [LICENSE](../../LICENSE) and [NOTICE](../../NOTICE). Commercial use of the original ELF integration requires a separate written agreement. External materials need their own rights review.
- Use `./elf/elfctl` with Python 3.11+ on PATH. Use `python3 elf/elfctl` on snapshots without the executable bit.
- The main workflow runs on GitHub-hosted Ubuntu. For historical comparisons, manually dispatch from `main` with `snapshot` set to `integrated-6f721ce` or `preview-9e4f0bb`. Check the checkout SHA in both jobs, not just the dispatch ref. The `event` default tests the triggering revision and requires an executable entry point.
- The three self-hosted workflows remain manual and pinned to `82d12a9`. They are not the integrated CI path. Record remote job conclusions and skips separately from local tests; queued or skipped jobs do not verify a release.
- The GitHub technical preview is separate from pilot distribution. The pilot remains on hold. No offer, deployment or pricing is approved by these documents.
- Security/packaging review for production adoption (SBOM/signing/dependency policy) as needed.

## Evidence boundary
This document records executed evidence and explicit gaps. It does not claim full workspace coverage, authenticated-bridge conformance, production Podman enforcement, or commercial license/approval.
