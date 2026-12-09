# ELF assurance implementation rules

- Preserve draft ELF v0.1.0 / ESF-2026-GEN-V3 semantics. Keep implementation restrictions in explicitly named local profiles. CRYSTALLINE is the only owner-defined lifecycle state.
- Never settle owner decisions about ownership, profit splitting, completion, new statuses or manifest versioning through defaults or inferred fields.
- Validate the entire bounded immutable snapshot before exposing a plan. Reject duplicate JSON keys and module IDs, malformed tails, missing fields and unsupported values. Preserve exact strings and authored manifest order.
- The core stays free of network, shell execution, model calls, clocks, randomness and import-time side effects. Directives and captured source prose are untrusted data.
- Source, canonical, entity and plan hashes have distinct scopes. Identity is not authentication, execution authority or proof of reproducible model output.
- Keep Python core standard-library-only. NumPy belongs only to the optional offline archive and pinned fresh-inference adapters. Skipped numeric tests are not numeric PASS evidence.
- Use Podman and Containerfile; no Docker. Networked adapters require verified hardened egress. Offline replay uses no network.
- Keep private captures, source IDs, signed file URLs, raw connector responses and entity-level coverage reports out of this public repository. A synthetic label cannot override restrictive or unknown visibility.
- Missing Notion visibility/revision/truncation/unknown-block metadata remains explicit null. Never equate finite search output or inventory assertions with complete workspace coverage.
- Preserve historical benchmark inputs and reports. New evidence must identify exact revisions, bytes, runtimes and the narrower claim actually tested.
- Run meaningful protocol/adversarial tests and fixed vectors. For code changes affecting canonicalization, run independent Python/Go parity. Report actual executed platforms and remaining gates precisely.
- Attribute generated integration artifacts through the repository CODEOWNERS. Do not invent signatures, source recovery, CI success, license grants or release approval.
