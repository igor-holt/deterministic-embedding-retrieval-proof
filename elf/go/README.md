# Independent Go conformance implementation

This directory implements the existing **ELF-STRICT-1**, **ELF-C14N-1**, and
**ELF-PLAN-1** profiles from [CONFORMANCE.md](../docs/CONFORMANCE.md). The Python
implementation remains the primary implementation. The Go port supplies an
independent parser, canonical serializer, and byte-comparison implementation for
the same draft protocol. It does not introduce a new manifest envelope, schema
version, status lifecycle, dependency model, or owner-decision policy.

The package uses only the Go standard library. The module identifier
`elf.local/protocol` is local; it does not assert a remote repository or registry.
The module declares Go 1.22 as its minimum language version. The actual local
verification used **Go 1.27.5 on linux/amd64**; other compiler/platform combinations
require their own conformance evidence.

## Offline build and verification

Run these commands with an installed, trusted Go compiler. Confirm `go version`
first: a system executable named `go` can be unrelated to the Go language.

```sh
cd go
export GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOENV=off GOTELEMETRY=off
go version
go test -race -count=1 -v ./...
mkdir -p bin
go build -trimpath -buildvcs=false -o bin/elf ./cmd/elf
python3 -B check_python_parity.py bin/elf
```

`GOTOOLCHAIN=local` prevents automatic compiler downloads, and the other settings
disable module proxy/sum database access, stored Go environment overrides, and
telemetry. There are no third-party module requirements or `go.sum`. Build VCS
stamping is explicitly disabled; repository discovery does not become an
implicit input to this conformance binary. This does not assert reproducible
binary builds across arbitrary toolchains.

The existing synthetic golden files are read directly from `../tests/golden`.
Tests never regenerate them. Run the commands above to produce fresh evidence
for this checkout. The generated local binary is ignored by Git.

## CLI

```sh
bin/elf validate ../examples/conformance.jsonl
bin/elf canonicalize ../examples/conformance.jsonl
bin/elf plan ../examples/conformance.jsonl
bin/elf verify ../examples/conformance.jsonl ../tests/golden/conformance.plan.json
```

Use `-` for one stdin input. `verify - -` fails rather than ambiguously splitting
a stream. The four commands follow the Python CLI's data and exit conventions:
success is exit 0; invalid input, unsupported profile content, bad arguments, or
plan mismatch is exit 2; I/O failure is exit 3. Diagnostics are JSON on stderr.
No validation error emits a partial plan or canonical prefix on stdout.

`canonicalize` and `plan` produce the exact bytes of the existing Python
profiles. `verify` reconstructs the complete plan and requires byte-for-byte
equality. None of these commands executes a directive or generates a `done`
outcome. Output failures can leave partial output in a pipe, as with any ordinary
CLI; validation atomicity is not a transaction for external storage.

## API and ownership

```go
manifest, err := elf.LoadManifest(raw)
if err != nil {
    return err
}
plan, err := elf.PlanBytes(manifest)
if err != nil {
    return err
}
return elf.VerifyPlan(manifest, plan)
```

The package import is `elf "elf.local/protocol"` within this module or when the
module is explicitly required/replaced by a consumer. A consumer passes its own
manifest bytes; the API performs no filesystem or network acquisition.

`LoadManifestWithLimits(raw, Limits{...})` supports explicitly configured positive
limits. `DefaultLimits()` returns a fresh value with 8,388,608 manifest bytes,
1,048,576 bytes per physical line, and 10,000 records. A zero `Limits` value is an
error; there is no implicit fallback. The plan verification limit is 67,108,864
bytes.

`Manifest` and `Fragment` have private backing fields. Manifest accessors return
copies of slices/bytes, `Fragment.Record()` returns a fresh map, and `MakePlan`
returns fresh maps and slices. Strings are immutable. Input bytes are copied
before validation, and the caller must own the slice during that copy. Changing
the input or returned values afterward does not alter a validated manifest.
Concurrent read/plan operations are covered by race-enabled tests. A manually
constructed zero `Manifest` is rejected by planning functions.

## Compatibility decisions that matter

| Concern | Implementation |
| --- | --- |
| Duplicate fields | The parser retains object members until parsing completes and rejects duplicate names after escape decoding. It never unmarshals an object into a permissive map/struct decoder. |
| Field case | Names are compared exactly. `Schema` is unsupported; it does not bind to `schema`. |
| Invalid Unicode | Raw bytes must be strict UTF-8. JSON string decoding checks surrogate pairing rather than replacing malformed escapes with U+FFFD. Unpaired surrogate identity is retained only as parser-local invalid data so validation can reject it at the correct field; it never enters a returned manifest. |
| Whitespace | The Python whitespace set is explicit, including U+001C–U+001F, which Go's `strings.TrimSpace` does not classify the same way. Values are checked but never trimmed. |
| Record boundaries | Only physical LF splits records. U+2028 and U+2029 in string content remain data. CRLF framing and one optional terminal LF match Python. |
| Canonical strings | The serializer preserves `<`, `>`, `&`, U+2028, and U+2029 as literal UTF-8, using Python-compatible JSON control escaping. Go's default JSON encoder is unsuitable for those canonical bytes. |
| Ordering and presence | Source order is preserved. Absent and empty notes remain distinct. No Unicode normalization occurs. |
| Fail-closed intake | All bounded records validate before any manifest is returned. Nested containers, duplicate keys/IDs, unknown fields, non-string values, unsupported statuses, malformed directives, and invalid vector syntax fail. |
| Scope | No networking, shell execution, model calls, clocks, random values, author authentication, or receiver dispatch exists in the protocol core. |

The independent parity harness checks 287 fixed cases: 114 accepted inputs with
exact canonical and plan byte comparisons, and 173 rejected inputs with exact
structured diagnostic comparisons. It covers the existing golden manifest,
string escaping, Unicode and whitespace boundaries, formatting variations,
malformed records, field case and duplicates, and whole-manifest rejection.
Passing this corpus establishes agreement for those cases, not a proof over all
possible inputs. The harness itself launches the explicitly supplied local CLI
as a test action; neither protocol core launches processes.

Hashes establish source/content identity under these profiles. They do not
authenticate the author, authorize work, establish semantic completeness of a
directive, or prove reproducible generated artifacts. The five owner decisions
remain open, and open decisions in notes remain valid data in CRYSTALLINE
fragments.
