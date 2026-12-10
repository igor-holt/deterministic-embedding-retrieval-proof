#!/usr/bin/env python3
"""Compare an explicitly built Go CLI with the existing Python implementation.

This offline test harness may launch the supplied local binary. Neither
implementation's protocol core launches processes or executes directives.
Expected golden files are read, never regenerated.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from elf_protocol import ELFError, load_manifest, plan_bytes  # noqa: E402


def base(**updates: object) -> dict[str, object]:
    value: dict[str, object] = {
        "schema": "ESF-2026-GEN-V3", "module_id": "EXAMPLE-01",
        "vector_type": "cross_language_test", "status": "CRYSTALLINE",
        "directive": "TST-01 for Cross-language runner: Preserve the complete artifact.",
    }
    value.update(updates)
    return value


def encode(value: object, *, ascii: bool = False) -> bytes:
    return (json.dumps(value, ensure_ascii=ascii, separators=(",", ":")) + "\n").encode()


def numeric_rejection_cases() -> list[tuple[str, bytes]]:
    """Exercise whole-record rejection before Python's configurable int conversion."""
    token = b"1" * 5000
    prefix = encode(base()).rstrip(b"\n")[:-1]
    numeric_notes = prefix + b',"notes":' + token + b'}\n'
    return [
        ("long-numeric-notes", numeric_notes),
        ("long-numeric-negative", prefix + b',"notes":-' + token + b'}\n'),
        ("long-numeric-nonobject", token + b"\n"),
        ("long-numeric-unknown-field", prefix + b',"extra":' + token + b'}\n'),
        ("long-numeric-missing-schema", b'{"notes":' + token + b'}\n'),
        ("long-numeric-duplicate-key", prefix + b',"notes":' + token + b',"notes":"x"}\n'),
        ("long-numeric-malformed-tail", numeric_notes[:-1] + b" {}\n"),
        ("long-numeric-leading-zero", prefix + b',"notes":0' + token + b'}\n'),
        ("long-numeric-exponent", prefix + b',"notes":1e' + token + b'}\n'),
        ("long-numeric-late-record", encode(base(module_id="FIRST")) + numeric_notes),
    ]


def cases() -> list[tuple[str, bytes]]:
    result = [("existing-golden", (ROOT / "examples/conformance.jsonl").read_bytes())]
    samples = [
        base(), base(notes=""), base(notes="Owner decision remains open."),
        base(notes="<>&\u2028\u2029"), base(notes="é e\u0301 🚀 \U0010ffff"),
        base(notes="".join(chr(i) for i in range(32)) + "\x7f\x85"),
        base(notes='Quoted: " \\ / {"a": [1]}'), base(module_id=" Weird/module id "),
        base(directive="TST_NEW-100 for Agent Ω 🚀: Keep this colon: and $(literal) text."),
    ]
    for index, value in enumerate(samples):
        for ascii in (False, True):
            for sorted_keys in (False, True):
                text = json.dumps(value, ensure_ascii=ascii, sort_keys=sorted_keys)
                for ending in ("", "\n", "\r\n"):
                    name = f"valid-{index}-{ascii}-{sorted_keys}-{ending!r}"
                    result.append((name, (text + ending).encode()))
    for code in (0x180E, 0x200B, 0x2060, 0xFEFF):
        result.append((f"non-whitespace-{code}", encode(base(module_id=chr(code)))))
    whitespace = "\t\n\v\f\r\x1c\x1d\x1e\x1f \x85\xa0\u1680" + "".join(chr(i) for i in range(0x2000, 0x200B)) + "\u2028\u2029\u202f\u205f\u3000"
    for char in whitespace:
        result.append((f"blank-module-{ord(char)}", encode(base(module_id=char))))
        result.append((f"blank-work-{ord(char)}", encode(base(directive=f"TST-01 for Agent: {char}"))))
        result.append((f"target-edge-{ord(char)}", encode(base(directive=f"TST-01 for {char}Agent: Build x."))))
    for field in ("schema", "module_id", "vector_type", "status", "directive"):
        value = base()
        del value[field]
        result.append((f"missing-{field}", encode(value)))
        value = base()
        value[field.upper()] = value.pop(field)
        result.append((f"case-{field}", encode(value)))
        for index, scalar in enumerate((None, True, 0, [], {})):
            result.append((f"type-{field}-{index}", encode(base(**{field: scalar}))))
    original = encode(base())
    for field in (*base(), "notes"):
        raw = encode(base(notes="value"))
        key = json.dumps(field).encode()
        duplicate = key + b':"unexpected",' + key + b":"
        result.append((f"duplicate-{field}", raw.replace(key + b":", duplicate, 1)))
    result.append(("duplicate-escaped-key", original.replace(b'"module_id":', b'"\\u006dodule_id":"old","module_id":', 1)))
    surrogate_base = encode(base(notes="MARKER"))
    for escaped in (r"\ud800", r"\udfff", r"\ud800x", r"\ud800\u0041", r"\ud800\ud800\udc00", r"\uZZZZ", r"\ud83d\ude80"):
        result.append(("scalar-" + escaped, surrogate_base.replace(b"MARKER", escaped.encode())))
    for value in ("Draft", "DRAFT", "SUPERSEDED", "CRYSTALLINE "):
        result.append(("status-" + value, encode(base(status=value))))
    for value in ("UPPER", "has-dash", "_leading", "trailing_", "two__underscores", "é"):
        result.append(("vector-" + value, encode(base(vector_type=value))))
    for value in ("Build x", "TST-1 for Agent: Build x.", "TST-01 for Agent : Build x.", "TST-01 for : Build x.", "TST-01 for Agent: Build\nx."):
        result.append(("directive-" + value, encode(base(directive=value))))
    for name, raw in (
        ("empty", b""), ("bom", b"\xef\xbb\xbf" + original),
        ("utf8", b"\xff"), ("literal-surrogate", surrogate_base.replace(b"MARKER", b"\xed\xa0\x80")),
        ("blank", b"\n"), ("blank-terminal", original + b"\n"), ("space-record", b" \t\r\n"),
        ("late-json", original + b"broken\n"), ("duplicate-module", original + original),
        ("unknown", encode(base(extra="unrecognized"))), ("null-notes", encode(base(notes=None))),
        ("deep-nesting", b"[" * 2000 + b"0" + b"]" * 2000),
    ):
        result.append((name, raw))
    for raw in (b"null", b"true", b"false", b"[]", b"{}", b'"text"', b"0", b"-1.2e3", b"NaN", b"Infinity", b"-Infinity"):
        result.append(("top-level-" + raw.decode(), raw))
    result.extend(numeric_rejection_cases())
    return result


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python3 go/check_python_parity.py /absolute/path/to/elf", file=sys.stderr)
        return 2
    binary = str(Path(sys.argv[1]).resolve(strict=True))
    valid = rejected = 0
    corpus_hash = hashlib.sha256()
    plan_hash = hashlib.sha256()
    for name, raw in cases():
        corpus_hash.update(name.encode() + b"\0" + raw + b"\0")
        observed = subprocess.run([binary, "plan", "-"], input=raw, capture_output=True, timeout=10, check=False)
        try:
            manifest = load_manifest(raw)
        except ELFError as error:
            expected_error = {"ok": False, "error": error.as_dict()}
            if observed.returncode != 2 or observed.stdout or json.loads(observed.stderr) != expected_error:
                raise AssertionError(f"rejection mismatch: {name}; Go stderr={observed.stderr!r}, expected={expected_error!r}")
            rejected += 1
        else:
            expected_plan = plan_bytes(manifest)
            if observed.returncode != 0 or observed.stderr or observed.stdout != expected_plan:
                raise AssertionError(f"plan byte mismatch: {name}; Go stderr={observed.stderr!r}")
            canonical = subprocess.run([binary, "canonicalize", "-"], input=raw, capture_output=True, timeout=10, check=False)
            if canonical.returncode != 0 or canonical.stderr or canonical.stdout != manifest.canonical_bytes:
                raise AssertionError(f"canonical byte mismatch: {name}")
            plan_hash.update(name.encode() + b"\0" + expected_plan + b"\0")
            valid += 1
    print(json.dumps({
        "ok": True, "cases": valid + rejected, "valid": valid, "rejected": rejected,
        "canonical_or_plan_mismatches": 0, "diagnostic_mismatches": 0,
        "corpus_sha256": corpus_hash.hexdigest(), "plan_corpus_sha256": plan_hash.hexdigest(),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
