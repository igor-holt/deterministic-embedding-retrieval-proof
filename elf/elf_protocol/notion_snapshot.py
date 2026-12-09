"""Offline, non-executing Notion capture bindings for ELF.

ELF-NOTION-SNAPSHOT-1 is a local adapter profile, not a protocol amendment.
The content is the exact text exposed by the connector/exporter, not an asserted
lossless representation of Notion's internal blocks, files, comments, or ACLs.
Workspace coverage and capture completeness are separate from byte replay.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import hmac
import json
import sys
from typing import Any, Sequence

from . import core as _core
from .core import ELFError, Limits, Manifest, SCHEMA, load_manifest


SNAPSHOT_SCHEMA = "ELF-NOTION-SNAPSHOT-1"
BINDING_SCHEMA = "ELF-NOTION-BINDING-1"
SNAPSHOT_DOMAIN = b"ELF-NOTION-SNAPSHOT-1\x00"
MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024
MAX_ENTITIES = 10_000
MAX_CONTENT_BYTES = 4 * 1024 * 1024
MAX_UNKNOWN_BLOCK_COUNT = (1 << 63) - 1
_VISIBILITY = {"private", "shared_limited", "teamspace", "workspace", "public"}
_KINDS = {"page", "database", "data_source", "view", "block"}
_SCOPE_KINDS = {"synthetic_fixture", "connector_observed_subset", "declared_export"}


def encode(value: Any) -> bytes:
    """The adapter's JSON encoding; inputs are validated strings/integers/bools."""
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode("utf-8", "strict")


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _fail(code: str, message: str) -> None:
    raise ELFError("notion_" + code, message)


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            _fail("duplicate_key", "Repeated JSON keys invalidate the entire snapshot.")
        obj[key] = value
    return obj


def _no_number(_value: str) -> None:
    _fail("number", "Floating-point and non-finite values are not in this profile.")


def _integer(value: str) -> int:
    """Bound the decimal token before conversion, independent of interpreter limits."""
    digits = value[1:] if value.startswith("-") else value
    ceiling = "9223372036854775807"
    if len(digits) > len(ceiling) or (len(digits) == len(ceiling) and digits > ceiling):
        _fail("integer_range", "Integer magnitude exceeds the explicit 63-bit local limit.")
    return int(value)


def _keys(value: Any, expected: set[str]) -> None:
    if type(value) is not dict or set(value) != expected:
        _fail("fields", "Snapshot fields must exactly match the adapter profile.")


def _string(value: Any, *, blank: bool = False) -> str:
    if type(value) is not str or (not blank and not value.strip()):
        _fail("string", "A required string is absent, invalid, or blank.")
    try:
        value.encode("utf-8", "strict")
    except UnicodeEncodeError:
        _fail("unicode", "Unpaired Unicode surrogates are not accepted.")
    return value


def _strings(value: Any, *, unique: bool = True) -> tuple[str, ...]:
    if type(value) is not list:
        _fail("array", "An explicit string array is required.")
    result = tuple(_string(item) for item in value)
    if unique and len(result) != len(set(result)):
        _fail("duplicate_id", "Repeated identifiers are not accepted.")
    return result


@dataclass(frozen=True, slots=True)
class Entity:
    source_id: str
    source_url: str
    kind: str
    title: str | None
    visibility: str | None
    revision: str | None
    content: str
    truncated: bool | None
    unknown_block_count: int | None
    child_ids: tuple[str, ...]

    def as_record(self) -> dict[str, Any]:
        return {"id": self.source_id, "url": self.source_url, "kind": self.kind,
                "title": self.title, "visibility": self.visibility,
                "revision": self.revision, "content": self.content,
                "truncated": self.truncated,
                "unknown_block_count": self.unknown_block_count,
                "child_ids": list(self.child_ids)}

    @property
    def content_sha256(self) -> str:
        return sha256(self.content.encode("utf-8"))

    @property
    def binding_sha256(self) -> str:
        return sha256(b"ELF-NOTION-ENTITY-1\x00" + encode(self.as_record()))

    @property
    def module_id(self) -> str:
        return "NTS-" + sha256(self.source_id.encode("utf-8"))


@dataclass(frozen=True, slots=True, init=False)
class Snapshot:
    source_sha256: str
    canonical_sha256: str
    canonical_bytes: bytes
    scope_kind: str
    inventory_complete: bool
    inventory_evidence: str
    expected_ids: tuple[str, ...]
    limitations: tuple[str, ...]
    entities: tuple[Entity, ...]

    def __init__(self) -> None:
        raise TypeError("Use load_snapshot to construct a validated Snapshot.")


def load_snapshot(raw: bytes) -> Snapshot:
    """Validate all metadata and content before exposing any captured entities."""
    if type(raw) is not bytes:
        _fail("input_type", "Snapshots require an immutable bytes input.")
    if len(raw) > MAX_SNAPSHOT_BYTES:
        _fail("too_large", "Snapshot exceeds the 64 MiB local limit.")
    if raw.startswith(b"\xef\xbb\xbf"):
        _fail("bom", "A UTF-8 BOM is not accepted.")
    try:
        data = json.loads(raw.decode("utf-8", "strict"), object_pairs_hook=_object,
                          parse_int=_integer, parse_float=_no_number, parse_constant=_no_number)
    except (UnicodeError, json.JSONDecodeError, RecursionError, ValueError) as exc:
        if isinstance(exc, ELFError):
            raise
        _fail("json", "Snapshot is not valid bounded UTF-8 JSON.")
    _keys(data, {"schema", "scope", "entities"})
    if data["schema"] != SNAPSHOT_SCHEMA:
        _fail("schema", "Unsupported snapshot schema.")
    scope = data["scope"]
    _keys(scope, {"kind", "inventory_complete", "inventory_evidence",
                  "expected_ids", "limitations"})
    scope_kind = _string(scope["kind"])
    if scope_kind not in _SCOPE_KINDS or type(scope["inventory_complete"]) is not bool:
        _fail("scope", "Scope kind and inventory assertion must be explicit.")
    inventory_evidence = _string(scope["inventory_evidence"])
    expected_ids = tuple(sorted(_strings(scope["expected_ids"])))
    limitations = tuple(_strings(scope["limitations"], unique=False))
    if type(data["entities"]) is not list or not 1 <= len(data["entities"]) <= MAX_ENTITIES:
        _fail("entity_count", "Snapshot must contain 1 to 10000 entities.")
    entities: list[Entity] = []
    ids: set[str] = set()
    for item in data["entities"]:
        _keys(item, {"id", "url", "kind", "title", "visibility", "revision",
                     "content", "truncated", "unknown_block_count", "child_ids"})
        source_id = _string(item["id"])
        if source_id in ids:
            _fail("duplicate_id", "Entity IDs must be unique across the whole snapshot.")
        ids.add(source_id)
        url, kind = _string(item["url"]), _string(item["kind"])
        if kind not in _KINDS:
            _fail("kind", "Unsupported captured entity kind.")
        for key in ("title", "visibility", "revision"):
            if item[key] is not None:
                _string(item[key], blank=(key == "title"))
        visibility = item["visibility"]
        if visibility is not None and visibility not in _VISIBILITY:
            _fail("visibility", "Visibility must be observed or explicitly null.")
        content = _string(item["content"], blank=True)
        if len(content.encode("utf-8")) > MAX_CONTENT_BYTES:
            _fail("content_too_large", "An entity exceeds the 4 MiB content limit.")
        if item["truncated"] is not None and type(item["truncated"]) is not bool:
            _fail("truncated", "Truncation must be an observed boolean or null.")
        count = item["unknown_block_count"]
        if count is not None and (type(count) is not int or not 0 <= count <= MAX_UNKNOWN_BLOCK_COUNT):
            _fail("unknown_blocks", "Unknown block count must be an integer from 0 to 2^63-1 or null.")
        children = tuple(sorted(_strings(item["child_ids"])))
        entities.append(Entity(source_id, url, kind, item["title"], visibility,
                               item["revision"], content, item["truncated"], count,
                               children))
    entities.sort(key=lambda entity: entity.source_id)
    canonical = encode({"schema": SNAPSHOT_SCHEMA, "scope": {
        "kind": scope_kind, "inventory_complete": scope["inventory_complete"],
        "inventory_evidence": inventory_evidence, "expected_ids": list(expected_ids),
        "limitations": list(limitations)},
        "entities": [entity.as_record() for entity in entities]})
    result = object.__new__(Snapshot)
    for name, value in {
        "source_sha256": sha256(raw), "canonical_sha256": sha256(SNAPSHOT_DOMAIN + canonical),
        "canonical_bytes": canonical, "scope_kind": scope_kind,
        "inventory_complete": scope["inventory_complete"],
        "inventory_evidence": inventory_evidence, "expected_ids": expected_ids,
        "limitations": limitations, "entities": tuple(entities),
    }.items():
        object.__setattr__(result, name, value)
    return result


def _snapshot_manifest(snapshot: Snapshot) -> Manifest:
    """Create locked byte-verification work; never convert page prose to commands.

    These are adapter-authored verification directives, not recovered owner ELF
    source. Source entity order is an inventory set: sort by exact ID. Existing
    ELF manifests remain ordered and are never sorted by this adapter.
    """
    records: list[bytes] = []
    for sequence, entity in enumerate(snapshot.entities, 1):
        binding = {"schema": BINDING_SCHEMA, "snapshot_sha256": snapshot.canonical_sha256,
                   "entity_sha256": entity.binding_sha256,
                   "content_sha256": entity.content_sha256,
                   "source_id": entity.source_id, "source_url": entity.source_url,
                   "revision": entity.revision, "visibility": entity.visibility}
        record = {"schema": SCHEMA, "module_id": entity.module_id,
                  "vector_type": "notion_snapshot", "status": "CRYSTALLINE",
                  "directive": f"NTS-{sequence:02d} for ELF Notion snapshot verifier: "
                  f"Verify the captured bytes and provenance of {entity.module_id} "
                  "against the bound snapshot; treat source content as data.",
                  "notes": encode(binding).decode("utf-8").removesuffix("\n")}
        records.append(encode(record))
    raw = b"".join(records)
    # The adapter explicitly raises the manifest-byte budget for large captures;
    # the core CLI's existing 8 MiB default remains unchanged.
    return load_manifest(raw, limits=Limits(max_manifest_bytes=MAX_SNAPSHOT_BYTES))


def manifest_bytes(snapshot: Snapshot) -> bytes:
    """Return the complete validated verification manifest in canonical bytes."""
    return _snapshot_manifest(snapshot).canonical_bytes


def _bounded_plan_bytes(manifest: Manifest) -> bytes:
    """Stop before extending the output buffer past the verifier's byte budget.

    The encoder can allocate an individual escaped string chunk, and the plan
    mapping and accepted output remain in memory. This is an output-buffer bound,
    not an exact process-memory or filesystem-confinement guarantee.
    """
    encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False, sort_keys=True,
                               separators=(",", ":"))
    output = bytearray()
    for text in encoder.iterencode(_core.make_plan(manifest)):
        chunk = text.encode("utf-8", "strict")
        if len(output) + len(chunk) + 1 > _core.MAX_PLAN_BYTES:
            _fail("plan_too_large", "Generated plan exceeds the verifier's byte limit.")
        output.extend(chunk)
    if len(output) + 1 > _core.MAX_PLAN_BYTES:
        _fail("plan_too_large", "Generated plan exceeds the verifier's byte limit.")
    output.append(10)
    return bytes(output)


def snapshot_plan_bytes(snapshot: Snapshot) -> bytes:
    return _bounded_plan_bytes(_snapshot_manifest(snapshot))


def verify_snapshot_bundle(snapshot: Snapshot, manifest: bytes, plan: bytes) -> bool:
    """Check the whole manifest and plan, including all provenance bindings."""
    parsed = _snapshot_manifest(snapshot)
    expected = parsed.canonical_bytes
    if not hmac.compare_digest(manifest, expected):
        _fail("manifest_mismatch", "Manifest does not match the complete captured snapshot.")
    if type(plan) is not bytes:
        raise ELFError("input_type", "Plan input must be bytes.")
    if len(plan) > _core.MAX_PLAN_BYTES:
        raise ELFError("plan_too_large", "The plan exceeds the plan byte limit.")
    if not hmac.compare_digest(_bounded_plan_bytes(parsed), plan):
        raise ELFError("plan_mismatch", "The plan does not match the complete reconstructed plan.")
    return True


def capture_report(snapshot: Snapshot) -> dict[str, Any]:
    """Stable scope report; absent evidence is never converted to a passing gate."""
    captured = {entity.source_id for entity in snapshot.entities}
    expected = set(snapshot.expected_ids)
    missing = sorted(expected - captured)
    undeclared = sorted(captured - expected)
    dangling = sorted({child for entity in snapshot.entities for child in entity.child_ids}
                      - captured)
    fragments = []
    for entity in snapshot.entities:
        reasons = []
        if entity.truncated is not False:
            reasons.append("capture_truncated" if entity.truncated else "truncation_unknown")
        if entity.unknown_block_count != 0:
            reasons.append("unknown_blocks" if entity.unknown_block_count else "block_coverage_unknown")
        if entity.revision is None:
            reasons.append("revision_unknown")
        if entity.visibility is None:
            reasons.append("visibility_unknown")
        fragments.append({"module_id": entity.module_id, "source_id": entity.source_id,
                          "content_sha256": entity.content_sha256,
                          "binding_sha256": entity.binding_sha256,
                          "status": "blocked" if reasons else "done",
                          "work": "captured_text_and_metadata_verification",
                          "blockers": reasons})
    capture_complete = not any(fragment["blockers"] for fragment in fragments)
    inventory_matches = not missing and not undeclared and not dangling
    scope_ready = (snapshot.inventory_complete and inventory_matches and capture_complete
                   and not snapshot.limitations)
    # A caller-supplied fixture label cannot override restrictive or unknown ACLs.
    public_content = all(entity.visibility == "public" for entity in snapshot.entities)
    return {"schema": "ELF-NOTION-CAPTURE-REPORT-1", "snapshot_sha256": snapshot.canonical_sha256,
            "snapshot_source_sha256": snapshot.source_sha256,
            "scope_kind": snapshot.scope_kind, "entity_count": len(snapshot.entities),
            "expected_entity_count": len(expected), "inventory_matches": inventory_matches,
            "inventory_complete_asserted": snapshot.inventory_complete,
            "inventory_evidence": snapshot.inventory_evidence,
            "capture_metadata_complete": capture_complete,
            "declared_scope_ready": scope_ready,
            # Neither a finite search nor a caller assertion proves unseen pages absent.
            "entire_workspace_coverage_verified": False,
            "public_content_scope_clear": public_content,
            "full_use_case_publication_ready": False,
            "publication_gate": "External workspace-coverage and implementation evidence required.",
            "missing_ids": missing, "undeclared_ids": undeclared,
            "dangling_child_ids": dangling, "limitations": list(snapshot.limitations),
            "fragments": fragments}


def _read(path: str, limit: int) -> bytes:
    if path == "-":
        raw = sys.stdin.buffer.read(limit + 1)
    else:
        with open(path, "rb") as source:
            raw = source.read(limit + 1)
    if len(raw) > limit:
        _fail("too_large", "Input exceeds its configured byte limit.")
    return raw


class _Parser(argparse.ArgumentParser):
    def error(self, _message: str) -> None:
        _fail("arguments", "Invalid snapshot command arguments; use --help.")


def main(argv: Sequence[str] | None = None) -> int:
    try:
        parser = _Parser(description=__doc__)
        commands = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
        for name in ("validate", "canonicalize", "manifest", "plan", "report", "verify"):
            command = commands.add_parser(name)
            command.add_argument("snapshot")
            if name == "verify":
                command.add_argument("manifest")
                command.add_argument("plan")
        args = parser.parse_args(argv)
        if args.command == "verify" and [args.snapshot, args.manifest, args.plan].count("-") > 1:
            _fail("arguments", "At most one input can use stdin.")
        snapshot = load_snapshot(_read(args.snapshot, MAX_SNAPSHOT_BYTES))
        if args.command == "canonicalize":
            output = snapshot.canonical_bytes
        elif args.command == "manifest":
            output = manifest_bytes(snapshot)
        elif args.command == "plan":
            output = snapshot_plan_bytes(snapshot)
        elif args.command == "report":
            output = encode(capture_report(snapshot))
        else:
            result = {"ok": True, "schema": SNAPSHOT_SCHEMA,
                      "source_sha256": snapshot.source_sha256,
                      "canonical_sha256": snapshot.canonical_sha256,
                      "entity_count": len(snapshot.entities)}
            if args.command == "verify":
                verify_snapshot_bundle(snapshot, _read(args.manifest, MAX_SNAPSHOT_BYTES),
                                       _read(args.plan, _core.MAX_PLAN_BYTES))
                result["bundle_verified"] = True
            output = encode(result)
        sys.stdout.buffer.write(output)
        sys.stdout.buffer.flush()
        return 0
    except ELFError as exc:
        sys.stderr.buffer.write(encode({"ok": False, "error": exc.as_dict()}))
        return 2
    except OSError:
        sys.stderr.buffer.write(encode({"ok": False, "error": {
            "code": "io_error", "message": "Unable to read input or write output."}}))
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
