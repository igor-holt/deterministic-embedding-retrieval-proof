# Numeric admission and deterministic rejection

This implementation update removes two dependencies on CPython's process-wide
decimal-integer conversion limit. It preserves draft ELF v0.1.0, all existing
resource ceilings, accepted manifest bytes, authored record order and the five
owner-held decisions.

## Demonstrated problems

The prior source at `87e4ef62f476d592e45c735892ba29f9b0ce3732` converted JSON
numbers before applying its string-only manifest profile. An identical
5,000-digit numeric `notes` value produced `invalid_json` with integer digit
limits 640 and 4,300, but `field_type` with field `notes` when the limit was
disabled. Every case rejected the whole manifest. The defect was unstable
rejection evidence; no accepted-manifest or dispatch bypass was demonstrated.

The native Podman-info parser had a related dependency. A mocked response with
the required literal rootless/local flags and an unrelated 5,000-digit integer
raised an uncaught `ValueError` under limits 640 and 4,300, while it passed the
probe with the limit disabled. This was a local parser observation, not an
actual Podman execution result.

## Implementation

`elf_protocol/core.py` now supplies integer and float parsing hooks that return
a private non-string token. The standard JSON decoder still checks numeric
syntax. Existing whole-record validation rejects the unsupported value with
the applicable field, missing-field, unknown-field or top-level-object error.
Duplicate-key rejection and nonstandard-number rejection remain explicit.
Malformed numeric syntax and trailing content continue to fail. A quoted
numeric-looking string remains exact authored data.

`scripts/podman.py` applies a separate native-probe policy. Only the literal
booleans `host.security.rootless: true` and `host.serviceIsRemote: false` make
the engine eligible. The parser does no arithmetic on unrelated numeric
tokens. Those tokens cannot become capability defaults, and numeric, string
or null flag values cannot authorize execution. Malformed JSON and
nonstandard NaN/Infinity constants raise the controlled `RunnerError`; the CLI
returns exit 2 with its existing error message rather than an uncaught numeric
conversion traceback. Probe launch failures, timeouts and nonzero exit status
retain their separate handling.

This follow-up changes numeric handling only. It does not claim comprehensive
validation of the native-info schema or change its existing duplicate-key
handling. The ELF manifest decoder continues to reject duplicate keys.

## Executed verification

The combined implementation was tested on Linux x86_64 with CPython 3.12.16 /
NumPy 2.3.5 and CPython 3.13.5 / NumPy 2.2.4. The final full suites contain the
previous 305 tests, one new core regression method and three new native-probe
methods. Subcases are not added to that method count.

| Check | Observed result |
| --- | --- |
| Final full native suite | 309 passed, zero failures, errors or skips per runtime |
| Core numeric regression | Ten invalid fixtures across digit limits 640, 4,300 and disabled; the new test fails on the prior source and passes on the candidate on both runtimes |
| Exact numeric Python/Go comparison | 60 complete error-JSON comparisons: ten cases × three digit settings × two Python runtimes, compared with ten actual Go CLI results |
| Complete Python/Go corpus | 297 cases per runtime: 114 valid and 183 rejected, with zero canonical, plan or diagnostic mismatches |
| Accepted-byte controls | Complete golden, quoted 5,000-digit string and nonlexically ordered Unicode canonical/plan bytes equal the prior implementation across all three settings and both runtimes |
| Native-info focused controls | Per runtime: 12 eligible numeric-info mocks, 45 rejected flag/JSON mocks and three probe-failure mocks; no actual probe or container process |
| Existing raw008 capture compatibility | One new-core build reproduces every byte of the immutable 32-artifact, 145,590,804-byte output set for all 19,414 source entities |
| New-identity typed synthetic receipts | Complete deterministic evidence matches across runtimes for both public fixtures; inspection and completed resume preserve complete receipts and state files within each instance |
| Historical evidence | All 53 previously committed evidence files remain byte-for-byte unchanged |

The independent Go executable remains the prior verified 4,686,260-byte
Go 1.27.5 binary, SHA-256
`bc647c80daede61453cca5a58b2ed8dac8e5d02c5346731c76b00b71586281ce`.
Its six source files remain unchanged. The exact corpus identity is
`7bf3f59c527558d048c6444a0a0f4297fae773355acc8d8e358f76bc85df8c69`;
the accepted plan-corpus identity remains
`df814e1f910fb455760dda2cdb49fdc99a73ae1e02b4b6ad62b183033c59b877`.

The raw008 compatibility check is separate from its earlier correctness run
and from historical004's 30-trial performance experiment. It is one additional
transformation and full-byte comparison on CPython 3.12.16, with hash seed 0
and integer digit limit 640. It performs no new acquisition, typed execution,
model inference or Podman execution. The raw008 input still has 41,391 missing
observed expected identities; unchanged output bytes preserve every coverage
blocker and publication gate.

The two fresh typed synthetic cases produce respectively three `done` outcomes,
and two `done` plus one `blocked`. Their complete deterministic evidence is
5,149 and 5,249 bytes. Actual operational instance metadata is separate and is
not represented as deterministic. These small synthetic runs do not replace
the historical real-capture typed experiment.

## Source identities and existing journals

The core belongs to both fixed receiver source inventories. Its changed bytes
therefore create new implementation identities even though accepted manifest
artifacts remain unchanged.

| Inventory | Identity for this source |
| --- | --- |
| Generic receiver | `637d255c1fac4828192ec8eb37450fb98a8e8b799b0ea0105fb87d26adc42d22` |
| Typed Notion receiver | `656549f564df5fc358f4ae114a5c900459832cdf495b80abe74bb624ae90ecea` |

The host-only Podman-info change does not add another receiver inventory
change. Existing bindings, contexts and journals retain their original source
identities. This update does not migrate, rewrite or relabel them. Reproduce
historical evidence using its exact source pin; an old journal is not silently
resumed under a newly trusted implementation identity.

## Evidence and reproduction

The source-bound aggregate is
[numeric-admission-verification.json](../evidence/numeric-admission-verification.json).
It binds the seven implementation/test/profile changes, the 68 final native
runtime/test/fixture inputs, the complete logs and reports, the focused
candidate checks and the unchanged historical evidence. The core-only
306-test verification preceded the final 309-test combined suite; the latter
is the current full-suite result. Go parity and synthetic typed reports are
reused only because all their runtime inputs are unchanged in the combined
implementation.

The two failing-baseline unittest logs are published as explicit path-only
projections: their private absolute worktree prefix is removed from traceback
paths, leaving `elf/tests/test_core.py`. Every other byte is preserved. The
projection receipt retains each original log's byte count and digest, the
projected log's binding and the exact replacement count. The two passing
candidate logs are unchanged. These projections are not represented as the
original unmodified logs.

From `elf/`, run the complete native suite and fixed vectors:

```bash
python3 -B -m unittest discover -s tests -v
python3 -B scripts/check_golden.py
python3 -B scripts/check_notion_receiver.py
```

Use `go/check_python_parity.py` with an explicitly built and independently
identified Go CLI to reproduce full canonical, plan and error-object parity.
Repeat under `PYTHONINTMAXSTRDIGITS=640`, `4300` and `0` for the numeric
configuration controls. The regression itself restores the original process
setting in a `finally` block. Its library implementation never changes that
setting.

Actual rootless Podman build/run, mount and resource enforcement, authenticated
hardened bridges and complete Notion-workspace coverage remain unverified.
No timing improvement, general model determinism, author authentication,
exactly-once external execution or final-publication claim follows from these
checks.
