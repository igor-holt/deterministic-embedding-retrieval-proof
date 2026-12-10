"""Compare the independent Go executable with the Python ELF contract.

The corpus is synthetic. This verifies intake/planning parity, not tensorNEAT
execution, Affinity calibration, or reproducibility of generated artifacts.
No compiler installation, dependency download, or network access occurs here.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from elf_protocol import (  # noqa: E402
    CANONICALIZATION, PROFILE, SCHEMA, ELFError, load_manifest, plan_bytes,
)


def encode(value: object, *, ascii_only: bool = False) -> bytes:
    return (json.dumps(value, ensure_ascii=ascii_only, separators=(",", ":"))
            + "\n").encode("utf-8")


def record(module_id: str = "PARITY-01", **changes: object) -> dict[str, object]:
    value: dict[str, object] = {
        "schema": SCHEMA,
        "module_id": module_id,
        "vector_type": "cross_language_check",
        "status": "CRYSTALLINE",
        "directive": "PAR-01 for Synthetic receiver: Verify the fixture.",
    }
    value.update(changes)
    return value


def valid_cases() -> list[tuple[str, bytes]]:
    cases = [("existing_golden", (ROOT / "examples/conformance.jsonl").read_bytes())]
    notes = (
        "", "owner: profit split remains open", "<>& / \\",
        "\u2028\u2029", "\U0001f9ec\U00010000\U0010ffff", "\ufffd\ufffe\uffff",
        "caf\u00e9", "cafe\u0301", "".join(chr(c) for c in range(32)),
        "\u0085\u00a0\u1680\u2000\u200b\u202f\u205f\u3000",
        '{"braces": [1]} and quote " are string data',
    )
    for index, note in enumerate(notes):
        for ascii_only in (False, True):
            value = record(notes=note)
            raw = encode(value, ascii_only=ascii_only)
            cases.append((f"unicode_{index}_ascii_{ascii_only}", raw))
    raw = encode(record())
    cases.extend((
        ("without_final_lf", raw[:-1]),
        ("crlf", raw.replace(b"\n", b"\r\n")),
        ("outer_json_whitespace", b" \t" + raw[:-1] + b" \r\n"),
        ("escaped_slash", encode(record(notes="a/b")).replace(b"a/b", b"a\\/b")),
        ("module_whitespace_preserved", encode(record(" custom/module "))),
        ("nonlexical_record_order", encode(record("ZZZ")) + encode(record("AAA"))),
        ("long_directive_code", encode(record(directive="PAR_9-000123 for Agent Ω:  Keep work spacing. "))),
        ("unicode_target_data", encode(record(directive="PAR-01 for A\u200bB: Build x.\u2028Keep text."))),
    ))
    rng = random.Random(20261209)
    alphabet = list('azAZ09 \\"/<>&{}[]:') + [chr(c) for c in range(32)]
    alphabet += ["é", "Ω", "\u2028", "\u2029", "\U0001f9ec", "\ufffd", "\u200b"]
    for iteration in range(64):
        values = []
        for index in range(1 + iteration % 4):
            value = record(f"seeded-{iteration}-{index}")
            if (iteration + index) % 3:
                value["notes"] = "".join(rng.choice(alphabet) for _ in range(iteration % 37))
            pairs = list(value.items())
            rng.shuffle(pairs)
            values.append(dict(pairs))
        raw = b"".join(encode(v, ascii_only=bool(iteration % 2)) for v in values)
        if iteration % 3 == 0:
            raw = raw.replace(b"\n", b"\r\n")
        if iteration % 5 == 0:
            raw = raw.rstrip(b"\r\n")
        cases.append((f"seeded_{iteration:02}", raw))
    return cases


def invalid_cases() -> list[tuple[str, bytes]]:
    raw = encode(record())
    cases = [
        ("empty", b""), ("bom", b"\xef\xbb\xbf" + raw),
        ("blank_first", b"\n" + raw), ("blank_last", raw + b"\n"),
        ("bad_tail", raw + b"{bad\n"), ("duplicate_id", raw + raw),
        ("trailing_object", raw[:-1] + b" {}"),
        ("duplicate_key", raw.replace(b'"schema":', b'"schema":"ignored","schema":', 1)),
        ("escaped_duplicate_key", raw.replace(b'"schema":', b'"sch\\u0065ma":"ignored","schema":', 1)),
        ("case_alias", raw.replace(b'"schema"', b'"Schema"', 1)),
        ("invalid_utf8", encode(record(notes="BAD")).replace(b"BAD", b"\xff")),
        ("surrogate_utf8", encode(record(notes="BAD")).replace(b"BAD", b"\xed\xa0\x80")),
        ("lone_high_surrogate", encode(record(notes="BAD")).replace(b"BAD", b"\\ud800")),
        ("lone_low_surrogate", encode(record(notes="BAD")).replace(b"BAD", b"\\udfff")),
        ("broken_surrogate_pair", encode(record(notes="BAD")).replace(b"BAD", b"\\ud800\\u0041")),
        ("two_high_surrogates", encode(record(notes="BAD")).replace(b"BAD", b"\\ud800\\ud801")),
        ("nested_attack", b"[" * 3000 + b"0" + b"]" * 3000),
        ("source_over_limit", b" " * (8 * 1024 * 1024 + 1)),
        ("line_over_limit", encode(record(notes="x" * (1024 * 1024)))),
        ("too_many_records", b"".join(encode(record(f"COUNT-{n}")) for n in range(10001))),
    ]
    for value in (None, False, 0, 1.5, "text", []):
        cases.append((f"nonobject_{value!r}", encode(value)))
    for field in ("schema", "module_id", "vector_type", "status", "directive"):
        missing = record()
        del missing[field]
        cases.append((f"missing_{field}", encode(missing)))
        for value in (None, False, 1, 1.25, {}, []):
            cases.append((f"type_{field}_{value!r}", encode(record(**{field: value}))))
        for blank in ("", " \t", "\x1c\x1d\x1e\x1f", "\u0085\u00a0\u3000"):
            cases.append((f"blank_{field}_{blank!r}", encode(record(**{field: blank}))))
    for status in ("DRAFT", "SUPERSEDED", "crystalline", "CRYSTALLINE "):
        cases.append((f"status_{status}", encode(record(status=status))))
    for vector in ("Upper", "has-dash", "a__b", "_a", "a_", "é", "a\n"):
        cases.append((f"vector_{vector!r}", encode(record(vector_type=vector))))
    for directive in (
        "Build x", "PAR-1 for Agent: Build x", "par-01 for Agent: Build x",
        "PAR-01 for  Agent: Build x", "PAR-01 for Agent : Build x",
        "PAR-01 for \x1cAgent: Build x", "PAR-01 for Agent: \x1c",
        "PAR-01 for Agent: Build\nx", "PAR-01 for Agent: Build\rx",
        "PAR-01 for Agent: ", "PAR-01 for : Build x",
    ):
        cases.append((f"directive_{directive!r}", encode(record(directive=directive))))
    cases.extend((
        ("unknown_field", encode(record(extra="x"))),
        ("null_notes", encode(record(notes=None))),
        ("wrong_schema", encode(record(schema="ESF-OLD"))),
    ))
    return cases


def run(binary: Path, *arguments: str, source: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([str(binary), *arguments], input=source, capture_output=True,
                          timeout=20, check=False, cwd=ROOT)


def metadata(manifest: object) -> dict[str, object]:
    return {
        "ok": True, "schema": SCHEMA, "validation_profile": PROFILE,
        "canonicalization": CANONICALIZATION,
        "fragment_count": len(manifest.fragments),
        "source_sha256": manifest.source_sha256,
        "canonical_sha256": manifest.canonical_sha256,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("go_binary", type=Path, help="Already-built Go ELF CLI executable")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    binary = args.go_binary.resolve(strict=True)
    positives, negatives = valid_cases(), invalid_cases()
    corpus_hash = hashlib.sha256()
    checks = 0
    for name, raw in positives:
        corpus_hash.update(name.encode() + b"\0" + hashlib.sha256(raw).digest())
        manifest = load_manifest(raw)
        outputs = {
            "validate": encode(dict(sorted(metadata(manifest).items()))),
            "canonicalize": manifest.canonical_bytes,
            "plan": plan_bytes(manifest),
        }
        for command, expected in outputs.items():
            result = run(binary, command, "-", source=raw)
            if result.returncode != 0 or result.stderr or result.stdout != expected:
                raise AssertionError(f"{name}/{command}: Go/Python output mismatch; "
                                     f"exit={result.returncode}; stderr={result.stderr!r}")
            checks += 1
    for name, raw in negatives:
        corpus_hash.update(name.encode() + b"\0" + hashlib.sha256(raw).digest())
        try:
            load_manifest(raw)
        except ELFError:
            pass
        else:
            raise AssertionError(f"{name}: invalid fixture unexpectedly accepted by Python")
        result = run(binary, "plan", "-", source=raw)
        if result.returncode != 2 or result.stdout:
            raise AssertionError(f"{name}: Go failed closed-input requirement; "
                                 f"exit={result.returncode}; output_bytes={len(result.stdout)}")
        diagnostic = json.loads(result.stderr)
        if diagnostic.get("ok") is not False or not diagnostic.get("error", {}).get("code"):
            raise AssertionError(f"{name}: missing structured diagnostic")
        checks += 1
    raw = (ROOT / "examples/conformance.jsonl").read_bytes()
    expected = plan_bytes(load_manifest(raw))
    with tempfile.TemporaryDirectory(prefix="elf-parity-") as temp:
        source, plan = Path(temp) / "manifest.jsonl", Path(temp) / "plan.json"
        source.write_bytes(raw)
        for name, candidate, exit_code in (
            ("exact", expected, 0),
            ("missing_final_lf", expected[:-1], 2),
            ("extra_field", expected.replace(b"{", b'{"extra":true,', 1), 2),
            ("duplicate_field", expected.replace(b"{", b'{"mode":"plan_only",', 1), 2),
            ("changed_record", expected.replace(b"DEMO-02", b"DEMO-09", 1), 2),
            ("changed_mode", expected.replace(b"plan_only", b"done", 1), 2),
        ):
            plan.write_bytes(candidate)
            result = run(binary, "verify", str(source), str(plan))
            if result.returncode != exit_code or (exit_code and result.stdout):
                raise AssertionError(f"verify/{name}: incorrect complete-plan check")
            if exit_code == 0:
                wanted = metadata(load_manifest(raw))
                wanted["plan_verified"] = True
                if result.stdout != encode(dict(sorted(wanted.items()))) or result.stderr:
                    raise AssertionError("verify/exact: metadata differs")
            checks += 1
        plan.write_bytes(expected)
        source.write_bytes(raw.replace(b"\n", b"\r\n"))
        changed_source = run(binary, "verify", str(source), str(plan))
        if changed_source.returncode != 2 or changed_source.stdout:
            raise AssertionError("verify/source_binding: reformatted source accepted")
        checks += 1
    report = {
        "result": "PASS", "scope": "synthetic intake and complete-plan parity",
        "python_version": sys.version.split()[0],
        "valid_manifests": len(positives), "invalid_manifests": len(negatives),
        "valid_modes_per_manifest": 3, "plan_verification_cases": 7,
        "comparisons": checks, "corpus_sha256": corpus_hash.hexdigest(),
        "go_binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
        "diagnostics": "rejection/exit/no-stdout/JSON shape checked; exact error precedence may differ",
        "not_tested": ["Affinity source", "tensorNEAT execution", "cross-platform replay"],
    }
    rendered = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.report:
        args.report.write_text(rendered, encoding="utf-8", newline="\n")
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
