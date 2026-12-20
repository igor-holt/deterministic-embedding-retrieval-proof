# ELF v0.1.0-preview.1

Deterministic JSONL manifest planning and offline artifact verification for technical evaluation. No production or full-workspace certification.

ELF reads an ordered JSONL manifest and creates a repeatable plan. A separate offline receiver compares declared artifact bytes. The included example uses two synthetic fragments. Planning does not execute the directives.

**Rights reserved.** Commercial use of the original ELF integration requires a separate written agreement. Review [LICENSE](LICENSE) and [NOTICE](NOTICE) before use. The existing CC BY 4.0 notice for the separate proof package remains in force for the material it covers.

## Verify the example

Use Python 3.11 or newer from the root of a fresh checkout. The core uses the Python standard library. Use an empty working directory for the checkout so the example can write a new plan.json.

```sh
python3 elf/elfctl capabilities
python3 elf/elfctl manifest validate elf/examples/receiver/manifest.jsonl
python3 elf/elfctl manifest plan elf/examples/receiver/manifest.jsonl > plan.json
python3 elf/elfctl manifest verify elf/examples/receiver/manifest.jsonl plan.json
python3 elf/scripts/benchmark_cli.py
```

A successful verification reports `"plan_verified":true`. The SHA-256 of the two-fragment plan is `8e8f0a4e3758e587b59ff301db08a18da4a87205a6d255efc3d012ae836952ca`. The benchmark compares 30 fresh processes with a warmup and performs offline preflight.

## What does this preview contain?

- [Python CLI and machine-readable operations](elf/capabilities.json), [quickstart](elf/docs/AGENT_QUICKSTART.md) and [agent guide](elf/docs/agent-guide.html)
- [Conformance rules](elf/docs/CONFORMANCE.md), [Go implementation](elf/go/README.md), [receiver recovery](elf/docs/RECEIVER_RECOVERY.md) and synthetic fixtures
- [Local test results and limits](VERIFICATION.md) and a [SHA-256 file inventory](SHA256SUMS)

The implementation and test fixtures come from [the reviewed source revision](https://github.com/igor-holt/deterministic-embedding-retrieval-proof/tree/37a09cd94308d39c88ccc5f92fb12e7669d0f782/elf). This preview omits historical proof data, corpus tables, model files, the external embedding engine, private inputs and raw logs. External inputs referenced by optional adapters are acquired separately under applicable terms.

The protocol remains draft v0.1.0. The preview makes no claim about authenticated transfers, full workspace coverage, production signing, retrieval quality or production deployment.
