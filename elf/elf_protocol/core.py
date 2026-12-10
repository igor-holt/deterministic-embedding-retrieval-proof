"""Strict, side-effect-free ELF parsing and deterministic planning.

Profile decisions (ELF-STRICT-1): all record values are strings, only the six
documented fields are accepted, identifiers must be nonblank, vector types use
lowercase ASCII snake_case, and directives use a single-line structural grammar.
Only CRYSTALLINE is currently admitted. The parser cannot prove that an English
sentence is imperative, complete, authorized, or reproducibly executable.

Canonicalization (ELF-C14N-1): UTF-8; object keys in lexical order (the accepted
field names are ASCII); json string escaping; ensure_ascii=False; separators
',' and ':'; one LF after every record; no Unicode normalization. Optional notes
remain absent or present exactly as supplied. Record order is never sorted.
The content digest is SHA-256(b'ELF-C14N-1\\0' + canonical JSONL bytes). The
separate source digest is SHA-256 of the exact original bytes. Neither digest
authenticates an author or establishes deterministic downstream execution.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
import re
from typing import Any


SCHEMA = "ESF-2026-GEN-V3"
PROTOCOL_VERSION = "0.1.0"
PROFILE = "ELF-STRICT-1"
CANONICALIZATION = "ELF-C14N-1"
CANONICAL_DOMAIN = b"ELF-C14N-1\x00"
PLAN_SCHEMA = "ELF-PLAN-1"
MAX_PLAN_BYTES = 64 * 1024 * 1024

_REQUIRED_FIELDS = ("schema", "module_id", "vector_type", "status", "directive")
_ALLOWED_FIELDS = frozenset((*_REQUIRED_FIELDS, "notes"))
_VECTOR = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*\Z", re.ASCII)
_DIRECTIVE = re.compile(
    r"(?P<code>[A-Z][A-Z0-9_]*-[0-9]{2,}) for "
    r"(?P<target>[^:\r\n]+): (?P<work>[^\r\n]+)\Z",
    re.ASCII,
)


class ELFError(ValueError):
    """A stable diagnostic for rejecting the complete input, never a prefix."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        line: int | None = None,
        field: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.line = line
        self.field = field

    def as_dict(self) -> dict[str, Any]:
        error: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.line is not None:
            error["line"] = self.line
        if self.field is not None:
            error["field"] = self.field
        return error


@dataclass(frozen=True, slots=True)
class Limits:
    """Explicit local resource limits; counts and byte sizes are inclusive."""

    max_manifest_bytes: int = 8 * 1024 * 1024
    max_line_bytes: int = 1024 * 1024
    max_records: int = 10_000

    def __post_init__(self) -> None:
        for name in ("max_manifest_bytes", "max_line_bytes", "max_records"):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer")


DEFAULT_LIMITS = Limits()


@dataclass(frozen=True, slots=True)
class Fragment:
    """Immutable validated record and structurally parsed directive fields."""

    schema: str
    module_id: str
    vector_type: str
    status: str
    directive: str
    notes: str | None
    directive_code: str
    target: str
    work: str

    def as_record(self) -> dict[str, str]:
        """Return a fresh mapping, retaining absent versus empty notes."""
        record = {
            "schema": self.schema,
            "module_id": self.module_id,
            "vector_type": self.vector_type,
            "status": self.status,
            "directive": self.directive,
        }
        if self.notes is not None:
            record["notes"] = self.notes
        return record


@dataclass(frozen=True, slots=True, init=False)
class Manifest:
    """An immutable complete validation result, constructed by load_manifest.

    Ordinary callers cannot instantiate this class directly. This guards API
    misuse, not hostile Python code running in the same process.
    """

    fragments: tuple[Fragment, ...]
    source_sha256: str
    canonical_sha256: str
    canonical_bytes: bytes

    def __init__(self) -> None:
        raise TypeError("Manifest instances must be returned by load_manifest")


class _DecodeRejection(ValueError):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DecodeRejection(
                "duplicate_key", "Repeated JSON object keys are not accepted."
            )
        result[key] = value
    return result


def _reject_constant(_value: str) -> None:
    raise _DecodeRejection(
        "non_finite_number", "Non-finite JSON number constants are not accepted."
    )


_NUMBER_TOKEN = object()


def _number_token(_value: str) -> object:
    """Retain numeric type rejection without converting an unsupported value.

    ELF-STRICT-1 has no numeric fields. Let the JSON decoder check token syntax
    and the existing record validator choose the diagnostic. Converting an
    integer here would make that diagnostic depend on Python's global decimal
    digit limit; converting a float is unnecessary for the same reason.
    """
    return _NUMBER_TOKEN


def _reject_nested_structures(text: str) -> None:
    """Bound decoder nesting to one without interpreting quoted string data.

    A string-only record never needs nested containers. This lexical preflight
    prevents malicious nesting from depending on interpreter recursion limits;
    json.loads still performs the complete JSON syntax check afterward.
    """
    in_string = False
    escaped = False
    depth = 0
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char in "{[":
            depth += 1
            if depth > 1:
                raise _DecodeRejection(
                    "nested_value", "Nested JSON containers are not accepted by ELF-STRICT-1."
                )
        elif char in "}]":
            depth -= 1


def _json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                   allow_nan=False) + "\n"
    ).encode("utf-8", errors="strict")


def _validate_record(record: Any, line: int) -> Fragment:
    if not isinstance(record, dict):
        raise ELFError("not_object", "Each record must be one JSON object.", line=line)
    if any(field not in _ALLOWED_FIELDS for field in record):
        raise ELFError(
            "unknown_field", "The record contains a field unsupported by ELF-STRICT-1.",
            line=line,
        )
    for field in _REQUIRED_FIELDS:
        if field not in record:
            raise ELFError(
                "missing_field", "A required record field is missing.",
                line=line, field=field,
            )
    # Fixed field order keeps diagnostics independent of object key order.
    for field in (*_REQUIRED_FIELDS, "notes"):
        if field not in record:
            continue
        value = record[field]
        if not isinstance(value, str):
            raise ELFError(
                "field_type", "ELF-STRICT-1 requires string field values.",
                line=line, field=field,
            )
        try:
            value.encode("utf-8", errors="strict")
        except UnicodeEncodeError as exc:
            raise ELFError(
                "invalid_unicode", "Unpaired Unicode surrogates are not accepted.",
                line=line, field=field,
            ) from exc
        if field != "notes" and not value.strip():
            raise ELFError(
                "empty_field", "A required field must not be empty or whitespace-only.",
                line=line, field=field,
            )
    if record["schema"] != SCHEMA:
        raise ELFError("schema_mismatch", "The record schema must be ESF-2026-GEN-V3.",
                       line=line, field="schema")
    if record["status"] != "CRYSTALLINE":
        raise ELFError(
            "unsupported_status",
            "Only the owner-defined CRYSTALLINE status is admitted by ELF-STRICT-1.",
            line=line, field="status",
        )
    if _VECTOR.fullmatch(record["vector_type"]) is None:
        raise ELFError("vector_type", "Vector types must use lowercase ASCII snake_case.",
                       line=line, field="vector_type")
    match = _DIRECTIVE.fullmatch(record["directive"])
    if (match is None or match["target"] != match["target"].strip()
            or not match["work"].strip()):
        raise ELFError(
            "directive_syntax",
            "Directives require CODE-NN for target: work, with a nonblank target and work.",
            line=line, field="directive",
        )
    return Fragment(
        schema=record["schema"], module_id=record["module_id"],
        vector_type=record["vector_type"], status=record["status"],
        directive=record["directive"], notes=record.get("notes"),
        directive_code=match["code"], target=match["target"], work=match["work"],
    )


def load_manifest(raw: bytes, limits: Limits = DEFAULT_LIMITS) -> Manifest:
    """Validate the complete byte string before exposing any fragments.

    LF is the only record separator. CRLF framing and one optional terminal LF
    are accepted. Literal U+2028/U+2029 inside strings remain string content.
    The line-size limit counts all source bytes before LF, including CR in CRLF.
    No field is trimmed, normalized, defaulted, interpolated, or executed.
    """
    if type(raw) is not bytes:
        raise ELFError("input_type", "Manifest input must be bytes.")
    if not isinstance(limits, Limits):
        raise TypeError("limits must be a Limits instance")
    if len(raw) > limits.max_manifest_bytes:
        raise ELFError("manifest_too_large", "The manifest exceeds the input byte limit.")
    if not raw:
        raise ELFError("empty_manifest", "A manifest must contain at least one record.")
    if raw.startswith(b"\xef\xbb\xbf"):
        raise ELFError("utf8_bom", "A UTF-8 byte-order mark is not accepted.", line=1)
    try:
        raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        line = raw.count(b"\n", 0, exc.start) + 1
        raise ELFError("invalid_utf8", "The manifest must use strict UTF-8.", line=line) from exc
    count = raw.count(b"\n") + (0 if raw.endswith(b"\n") else 1)
    if count > limits.max_records:
        raise ELFError("too_many_records", "The manifest exceeds the record-count limit.")
    lines = raw.split(b"\n")
    if lines[-1] == b"":
        lines.pop()  # Only one optional terminal LF, never arbitrary blank lines.
    fragments: list[Fragment] = []
    module_ids: set[str] = set()
    for number, source_line in enumerate(lines, 1):
        if len(source_line) > limits.max_line_bytes:
            raise ELFError("line_too_large", "The record exceeds the line byte limit.",
                           line=number)
        if not source_line.strip(b" \t\r"):
            raise ELFError("blank_record", "Blank records are not accepted.", line=number)
        try:
            text = source_line.decode("utf-8")
            _reject_nested_structures(text)
            record = json.loads(
                text, object_pairs_hook=_unique_object,
                parse_int=_number_token, parse_float=_number_token,
                parse_constant=_reject_constant,
            )
        except _DecodeRejection as exc:
            raise ELFError(exc.code, exc.message, line=number) from exc
        except (ValueError, RecursionError) as exc:
            raise ELFError("invalid_json", "The record is not valid JSON.", line=number) from exc
        fragment = _validate_record(record, number)
        if fragment.module_id in module_ids:
            raise ELFError("duplicate_module_id", "Module IDs must be unique within a manifest.",
                           line=number, field="module_id")
        module_ids.add(fragment.module_id)
        fragments.append(fragment)
    canonical = b"".join(_json_bytes(fragment.as_record()) for fragment in fragments)
    # Construction occurs only after every input record has passed validation.
    manifest = object.__new__(Manifest)
    object.__setattr__(manifest, "fragments", tuple(fragments))
    object.__setattr__(manifest, "source_sha256", hashlib.sha256(raw).hexdigest())
    object.__setattr__(manifest, "canonical_sha256",
                       hashlib.sha256(CANONICAL_DOMAIN + canonical).hexdigest())
    object.__setattr__(manifest, "canonical_bytes", canonical)
    return manifest


def make_plan(manifest: Manifest) -> dict[str, Any]:
    """Construct a fresh deterministic, non-executing plan from validated input."""
    if not isinstance(manifest, Manifest):
        raise TypeError("manifest must be returned by load_manifest")
    return {
        "plan_schema": PLAN_SCHEMA,
        "protocol_version": PROTOCOL_VERSION,
        "record_schema": SCHEMA,
        "validation_profile": PROFILE,
        "canonicalization": CANONICALIZATION,
        "mode": "plan_only",
        "manifest": {
            "source_sha256": manifest.source_sha256,
            "canonical_sha256": manifest.canonical_sha256,
            "fragment_count": len(manifest.fragments),
        },
        "fragments": [
            {
                "sequence": sequence,
                "record": fragment.as_record(),
                "parsed_directive": {
                    "code": fragment.directive_code,
                    "target": fragment.target,
                    "work": fragment.work,
                },
            }
            for sequence, fragment in enumerate(manifest.fragments, 1)
        ],
    }


def plan_bytes(manifest: Manifest) -> bytes:
    """Return canonical UTF-8 JSON plus LF for the complete, ordered plan."""
    return _json_bytes(make_plan(manifest))


def verify_plan(manifest: Manifest, expected: bytes) -> bool:
    """Require byte-for-byte equality with a complete reconstruction.

    Whitespace changes, missing/extra fields, altered source bytes, ordering,
    targets, notes, digests, and profile changes all fail. This checks integrity
    against the supplied manifest, not source authenticity or execution success.
    """
    if type(expected) is not bytes:
        raise ELFError("input_type", "Plan input must be bytes.")
    if len(expected) > MAX_PLAN_BYTES:
        raise ELFError("plan_too_large", "The plan exceeds the plan byte limit.")
    if not hmac.compare_digest(plan_bytes(manifest), expected):
        raise ELFError("plan_mismatch", "The plan does not match the complete reconstructed plan.")
    return True
