# ELF local implementation profiles

These profiles make the draft specification implementable without silently settling its five open owner decisions. They are implementation contracts, not ratified additions to ESF-2026-GEN-V3.

## ELF-STRICT-1: intake

| Concern | Exact behavior |
| --- | --- |
| Acquisition | One immutable `bytes` snapshot; CLI reads at most 8 MiB + 1 byte before deciding whether the bound is exceeded. |
| Encoding | Strict UTF-8, no leading BOM; decoded string values must contain valid Unicode scalar values, so unpaired surrogate escapes fail. |
| Record separator | Physical LF only; CRLF is accepted as JSON whitespace framing. A single terminal LF is optional. Empty records, including an extra blank terminal line, fail. |
| Manifest | Nonempty; at most 10,000 records and 8,388,608 source bytes by default. |
| Line bound | At most 1,048,576 source bytes before LF, including CR in a CRLF line. |
| JSON | One object per record. Repeated member names are rejected after JSON escape decoding. Nonstandard NaN/Infinity constants and nested containers are rejected. |
| Fields | Exactly the five required names plus optional `notes`. All present values are strings. Unknown fields fail as unsupported profile features. |
| Required values | Nonempty and not whitespace-only. Values are checked but never trimmed. |
| Schema | Exact equality with `ESF-2026-GEN-V3`. |
| Module IDs | Exact, case-sensitive uniqueness after JSON string decoding. `<PROJECT>-<NN>` remains a naming convention; other nonblank identifiers are accepted. |
| Vector types | Open vocabulary within the local ASCII pattern `[a-z][a-z0-9]*(?:_[a-z0-9]+)*`. |
| Status | Exact `CRYSTALLINE` only. The proposed statuses are not admitted or approved. |
| Notes | Optional; an empty string is valid. Unresolved decisions and all supplied text are preserved without interpretation. |
| Directive | Full string matches `[A-Z][A-Z0-9_]*-[0-9]{2,} for <target>: <work>`; target cannot contain a colon, CR, or LF and cannot have surrounding whitespace; work cannot contain CR/LF and must be nonblank. All original text is retained. |
| Ordering | Source line order; module IDs are never sorted. |
| Result | Frozen records in a frozen manifest, created only after every line validates. No dispatch or partial manifest is exposed. |

The directive grammar checks structure. It cannot prove grammatical imperativity, adequate context, correct target identity, or executable meaning. `schema`, `directive`, and `status` are required independently of any linguistic interpretation.

JSON numbers are syntax-checked without conversion because this profile admits only string fields. Numeric values remain non-string tokens until the existing object, field and duplicate-key checks reject the whole record. This preserves diagnostic precedence and makes numeric rejection independent of CPython's process-wide decimal-digit limit. Malformed numeric syntax and nonstandard NaN/Infinity constants remain invalid. Numeric-looking strings are preserved exactly; accepted canonical and plan bytes do not change.

Limits are configurable through an explicit `Limits` value in the API. Booleans, nonintegers, zero, and negative limits are refused. They are implementation resource policies, not inserted record fields. The standard CLI uses the documented defaults.

The JSON Schema file is a structural companion for authoring tools. It cannot enforce JSONL framing, detect duplicate keys already discarded by another parser, enforce cross-record uniqueness, or replace the scalar/whitespace checks in the intake implementation. Full acceptance requires `load_manifest`.

## ELF-C14N-1: canonical bytes and identity

For each validated fragment in source order:

1. Retain all supplied field values exactly. Omit `notes` only when it was absent.
2. Sort the accepted ASCII field names lexically.
3. Serialize one compact JSON object with `,` and `:` separators, normal JSON string escaping, and literal Unicode scalar values encoded as UTF-8 (`ensure_ascii=False`).
4. Append exactly one LF byte.

There is no Unicode normalization, case folding, whitespace rewriting inside strings, record sorting, or directive rewriting. Escaped versus literal representations of the same scalar have the same canonical form; NFC and NFD spellings remain distinct. Literal U+2028/U+2029 inside a JSON string are not record delimiters.

| Digest | Definition | Interpretation |
| --- | --- | --- |
| `source_sha256` | SHA-256 of exactly the received bytes | Source formatting and line endings are part of identity. |
| `canonical_sha256` | SHA-256 of `b"ELF-C14N-1\x00" + canonical_bytes` | Content identity under this explicitly named profile. The prefix contains a NUL byte, not two characters `\\` and `0`. |

This is a string-only profile and makes no claim to implement general RFC 8785 canonical JSON. Content hashes do not decide the owner's manifest naming/versioning policy. Hashes do not authenticate authors or grant execution authority.

## ELF-PLAN-1: deterministic plan

The plan is a single compact JSON object with lexically sorted keys, UTF-8 string encoding, and one final LF. It records:

- `plan_schema`, `protocol_version`, `record_schema`, `validation_profile`, and `canonicalization`.
- `mode: "plan_only"`.
- Source hash, canonical hash, and fragment count.
- A `fragments` array in source order, with 1-based `sequence`, complete original `record`, and parsed `code`, `target`, and `work`.

No generated execution outcome is inserted. A plan is neither an execution receipt nor a signed attestation. No timestamp, host identifier, path, random value, or runtime-dependent metadata enters these bytes.

`verify_plan` regenerates the complete plan and compares exact bytes. It rejects reordered records, changed notes/targets/code/work, missing or extra fields, duplicate plan fields, tampered digests, noncanonical serialization, and mismatched source formatting. The plan input bound is 67,108,864 bytes. A different whitespace representation of the source can preserve the canonical content hash while correctly failing verification against the original source-bound plan.

## Fail-closed boundary

Validation and planning are atomic with respect to acceptance: either the entire source validates or no manifest/plan is returned. They perform no receiver actions. This does not imply rollback of external work, exactly-once delivery, or transactional execution across GitHub, Drive, and agents.

Any future receiver must consume the validated snapshot or reverify its exact source hash, preflight all required bindings before side effects, preserve order, and separately report `done`, `blocked`, or `needs an owner decision`. Unresolved decisions may block execution while the fragment remains structurally CRYSTALLINE. No dependency graph or owner-decision policy is inferred from prose.

## Why explicit parsing hooks are required

Python's standard JSON decoder normally accepts repeated member names with the final value winning and recognizes nonstandard NaN/Infinity constants. The implementation replaces those behaviors with rejection hooks and bounds nested structures before decoding. These choices follow the fail-closed objective rather than relying on permissive defaults.

Primary reference: [Python 3.12 JSON documentation](https://docs.python.org/3.12/library/json.html).
