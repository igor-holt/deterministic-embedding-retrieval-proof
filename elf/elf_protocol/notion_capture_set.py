"""Bounded, deterministic sets of Notion snapshots.

ELF-NOTION-CAPTURE-SOURCE-1 and ELF-NOTION-CAPTURE-SET-1 are local adapter
profiles. They do not widen ELF-NOTION-SNAPSHOT-1 or amend the ELF protocol.
All source records are validated before any artifact is returned or written.
Source text remains data; this adapter performs no network or directive dispatch.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hmac
import json
import os
from pathlib import Path
import sys
from typing import Any, Sequence

from .core import ELFError
from . import notion_snapshot as n

SOURCE_SCHEMA = "ELF-NOTION-CAPTURE-SOURCE-1"
SET_SCHEMA = "ELF-NOTION-CAPTURE-SET-1"
SOURCE_DOMAIN = b"ELF-NOTION-CAPTURE-SOURCE-1\x00"
MAX_SOURCE_BYTES = 256 * 1024 * 1024
MAX_SET_ENTITIES = 100_000
MAX_OUTPUT_BYTES = 512 * 1024 * 1024
DEFAULT_PART_ENTITIES = 2_000
DEFAULT_PART_BYTES = 32 * 1024 * 1024


def _fail(code: str, message: str) -> None:
    raise ELFError("notion_set_" + code, message)


@dataclass(frozen=True, slots=True, init=False)
class CaptureSet:
    source_sha256: str
    canonical_sha256: str
    entity_count: int
    parts: tuple[n.Snapshot, ...]
    index_bytes: bytes
    report_bytes: bytes
    files: tuple[tuple[str, bytes], ...]

    def __init__(self) -> None:
        raise TypeError("Use build_capture_set to construct a validated capture set.")

    def file_map(self) -> dict[str, bytes]:
        return dict(self.files)


def _scope(value: Any) -> dict[str, Any]:
    n._keys(value, {"kind", "inventory_complete", "inventory_evidence",
                    "expected_ids", "limitations"})
    kind = n._string(value["kind"])
    if kind not in n._SCOPE_KINDS or type(value["inventory_complete"]) is not bool:
        _fail("scope", "The source scope and inventory assertion must be explicit.")
    return {"kind": kind, "inventory_complete": value["inventory_complete"],
            "inventory_evidence": n._string(value["inventory_evidence"]),
            "expected_ids": sorted(n._strings(value["expected_ids"])),
            "limitations": list(n._strings(value["limitations"], unique=False))}


def _global_report(parts: tuple[n.Snapshot, ...], scope: dict[str, Any],
                   source_hash: str, canonical_hash: str) -> dict[str, Any]:
    entities = tuple(entity for part in parts for entity in part.entities)
    captured = {entity.source_id for entity in entities}
    expected = set(scope["expected_ids"])
    missing, undeclared = sorted(expected - captured), sorted(captured - expected)
    dangling = sorted({child for entity in entities for child in entity.child_ids} - captured)
    fragments = []
    for sequence, part in enumerate(parts, 1):
        for fragment in n.capture_report(part)["fragments"]:
            fragments.append({**fragment, "part_sequence": sequence})
    metadata_complete = not any(fragment["blockers"] for fragment in fragments)
    inventory_matches = not missing and not undeclared and not dangling
    return {"schema": "ELF-NOTION-CAPTURE-SET-REPORT-1",
            "source_sha256": source_hash, "canonical_source_sha256": canonical_hash,
            "scope_kind": scope["kind"], "part_count": len(parts),
            "entity_count": len(entities), "expected_entity_count": len(expected),
            "inventory_complete_asserted": scope["inventory_complete"],
            "inventory_evidence": scope["inventory_evidence"],
            "inventory_matches": inventory_matches,
            "capture_metadata_complete": metadata_complete,
            "declared_scope_ready": bool(scope["inventory_complete"] and inventory_matches
                                        and metadata_complete and not scope["limitations"]),
            "entire_workspace_coverage_verified": False,
            "public_content_scope_clear": all(entity.visibility == "public" for entity in entities),
            "full_use_case_publication_ready": False,
            "publication_gate": "External acquisition, access and implementation evidence required.",
            "missing_ids": missing, "undeclared_ids": undeclared,
            "dangling_child_ids": dangling, "limitations": scope["limitations"],
            "fragments": fragments}


def build_capture_set(raw: bytes, *, max_part_entities: int = DEFAULT_PART_ENTITIES,
                      max_part_bytes: int = DEFAULT_PART_BYTES) -> CaptureSet:
    """Validate the entire source and return immutable files in deterministic order.

    Partition boundaries use exact ID order, entity count and encoded byte size.
    Every part retains the same explicit source scope. Cross-part references are
    resolved only by the global report; a part is not called a complete workspace.
    """
    if type(raw) is not bytes or len(raw) > MAX_SOURCE_BYTES:
        _fail("input", "Source requires immutable bytes within the 256 MiB limit.")
    if (type(max_part_entities) is not int or not 1 <= max_part_entities <= n.MAX_ENTITIES
            or type(max_part_bytes) is not int or not 1 <= max_part_bytes <= n.MAX_SNAPSHOT_BYTES):
        _fail("limits", "Part limits must stay within the existing snapshot profile.")
    if raw.startswith(b"\xef\xbb\xbf"):
        _fail("bom", "A UTF-8 BOM is not accepted.")
    try:
        value = json.loads(raw.decode("utf-8", "strict"), object_pairs_hook=n._object,
                           parse_int=n._integer, parse_float=n._no_number,
                           parse_constant=n._no_number)
    except (UnicodeError, json.JSONDecodeError, RecursionError, ValueError) as exc:
        if isinstance(exc, ELFError):
            raise
        _fail("json", "Source is not valid bounded UTF-8 JSON.")
    n._keys(value, {"schema", "scope", "entities"})
    if value["schema"] != SOURCE_SCHEMA:
        _fail("schema", "The larger input requires the distinct capture-source schema.")
    scope = _scope(value["scope"])
    records = value["entities"]
    if type(records) is not list or not 1 <= len(records) <= MAX_SET_ENTITIES:
        _fail("entity_count", "A capture source must contain 1 to 100000 entities.")
    ids: set[str] = set()
    normalized = []
    fields = {"id", "url", "kind", "title", "visibility", "revision", "content",
              "truncated", "unknown_block_count", "child_ids"}
    for record in records:
        n._keys(record, fields)
        source_id = n._string(record["id"])
        if source_id in ids:
            _fail("duplicate_id", "Duplicate source IDs invalidate the entire capture set.")
        ids.add(source_id)
        # Other field validation is performed by the unchanged part validator.
        normalized.append({**record, "child_ids": sorted(n._strings(record["child_ids"]))})
    normalized.sort(key=lambda record: record["id"])
    frame = {"schema": n.SNAPSHOT_SCHEMA, "scope": scope, "entities": []}
    overhead = len(n.encode(frame))
    parts_list: list[n.Snapshot] = []
    pending: list[dict[str, Any]] = []
    used = overhead
    snapshot_bytes = 0

    def finish_part(records: list[dict[str, Any]], encoded_size: int) -> None:
        nonlocal snapshot_bytes
        # Every part repeats the complete scope. Bound their cumulative bytes
        # before materializing another part, including max_part_entities=1.
        if snapshot_bytes + encoded_size > MAX_OUTPUT_BYTES:
            _fail("output_too_large", "Capture-set artifacts exceed the 512 MiB output limit.")
        part = n.load_snapshot(n.encode({**frame, "entities": records}))
        snapshot_bytes += len(part.canonical_bytes)
        if snapshot_bytes > MAX_OUTPUT_BYTES:
            _fail("output_too_large", "Capture-set artifacts exceed the 512 MiB output limit.")
        parts_list.append(part)

    for record in normalized:
        try:
            size = len(n.encode(record)) - 1  # Exclude this object's final LF.
        except (UnicodeError, TypeError, ValueError, RecursionError):
            _fail("entity", "A captured entity cannot be encoded under the snapshot profile.")
        if overhead + size > max_part_bytes:
            _fail("entity_too_large", "An entity and its scope cannot fit the declared part budget.")
        additional = size + bool(pending)  # One comma between array elements.
        if pending and (len(pending) == max_part_entities or used + additional > max_part_bytes):
            finish_part(pending, used)
            pending, used, additional = [], overhead, size
        pending.append(record)
        used += additional
    if pending:
        finish_part(pending, used)
    parts = tuple(parts_list)
    # All records, including the final part, are validated before artifact creation.
    entities = tuple(entity for part in parts for entity in part.entities)
    if len({entity.module_id for entity in entities}) != len(entities):
        _fail("module_collision", "Generated module identifiers must be globally unique.")
    canonical = n.encode({"schema": SOURCE_SCHEMA, "scope": scope,
                          "entities": [entity.as_record() for entity in entities]})
    if len(canonical) > MAX_SOURCE_BYTES:
        _fail("canonical_too_large", "Canonical source exceeds its independent byte limit.")
    source_hash, canonical_hash = n.sha256(raw), n.sha256(SOURCE_DOMAIN + canonical)
    artifacts: dict[str, bytes] = {}
    descriptors = []
    output_bytes = 0
    for sequence, part in enumerate(parts, 1):
        prefix = f"part-{sequence:05d}"
        # Generate both artifacts from one fully validated manifest. External
        # verification still compares every byte supplied by the caller.
        parsed = n._snapshot_manifest(part)
        manifest, plan = parsed.canonical_bytes, n._bounded_plan_bytes(parsed)
        blobs = ((prefix + ".snapshot.json", part.canonical_bytes),
                 (prefix + ".manifest.jsonl", manifest), (prefix + ".plan.json", plan))
        output_bytes += sum(len(data) for _, data in blobs)
        if output_bytes > MAX_OUTPUT_BYTES:
            _fail("output_too_large", "Capture-set artifacts exceed the 512 MiB output limit.")
        artifacts.update(blobs)
        descriptors.append({"sequence": sequence, "entity_count": len(part.entities),
                            "canonical_snapshot_sha256": part.canonical_sha256,
                            "files": [{"path": name, "bytes": len(data), "sha256": n.sha256(data)}
                                      for name, data in blobs]})
    report = n.encode(_global_report(parts, scope, source_hash, canonical_hash))
    index = n.encode({"schema": SET_SCHEMA, "source_schema": SOURCE_SCHEMA,
                      "source_sha256": source_hash, "canonical_source_sha256": canonical_hash,
                      "entity_count": len(entities),
                      "partition": {"order": "exact_source_id", "max_entities": max_part_entities,
                                    "max_snapshot_bytes": max_part_bytes},
                      "parts": descriptors,
                      "coverage": {"path": "coverage.private.json", "bytes": len(report),
                                   "sha256": n.sha256(report)}})
    if output_bytes + len(report) + len(index) > MAX_OUTPUT_BYTES:
        _fail("output_too_large", "Capture-set artifacts exceed the 512 MiB output limit.")
    artifacts["coverage.private.json"], artifacts["index.json"] = report, index
    result = object.__new__(CaptureSet)
    for key, item in {"source_sha256": source_hash, "canonical_sha256": canonical_hash,
                      "entity_count": len(entities), "parts": parts, "index_bytes": index,
                      "report_bytes": report, "files": tuple(sorted(artifacts.items()))}.items():
        object.__setattr__(result, key, item)
    return result


def verify_files(capture: CaptureSet, actual: dict[str, bytes]) -> bool:
    """Compare the complete expected inventory and every byte; never trust an index alone."""
    expected = capture.file_map()
    if type(actual) is not dict or set(actual) != set(expected):
        _fail("inventory_mismatch", "The complete capture-set file inventory must match.")
    for name, data in expected.items():
        if type(actual[name]) is not bytes or not hmac.compare_digest(data, actual[name]):
            _fail("artifact_mismatch", "A capture-set artifact differs from its bound source.")
    return True


def verify_directory(capture: CaptureSet, directory: Path) -> bool:
    """Read generated filenames, never paths supplied by an untrusted index.

    The operator must supply trusted, stable directory ancestors. Final directory
    and artifact symlinks are rejected; this is not a filesystem confinement
    primitive against hostile ancestor links or concurrent directory replacement.
    Exact byte verification still applies to every artifact actually read.
    """
    if directory.is_symlink() or not directory.is_dir():
        _fail("directory", "A capture set requires a real directory.")
    expected = capture.file_map()
    with os.scandir(directory) as entries:
        observed = {entry.name: entry.is_file(follow_symlinks=False) for entry in entries}
    if set(observed) != set(expected) or not all(observed.values()):
        _fail("inventory_mismatch", "Missing, extra or nonregular artifacts invalidate the set.")
    actual = {}
    for name, data in expected.items():
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(directory / name, flags), "rb") as source:
            actual[name] = source.read(len(data) + 1)
    return verify_files(capture, actual)


def write_directory(capture: CaptureSet, destination: Path) -> None:
    """Create a new private directory, with index.json written last as the completion marker.

    Existing destinations are never reused. An I/O failure may leave an incomplete
    directory for inspection; it is never reported as successful or automatically
    deleted. Verification rejects missing files, a missing index and extra files.
    """
    destination.mkdir(mode=0o700)
    for name, raw in sorted(capture.files, key=lambda item: (item[0] == "index.json", item[0])):
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(destination / name, flags, 0o600), "wb") as target:
            target.write(raw)
            target.flush()
            os.fsync(target.fileno())
    verify_directory(capture, destination)


class _Parser(argparse.ArgumentParser):
    def error(self, _message: str) -> None:
        _fail("arguments", "Invalid capture-set arguments; use --help.")


def main(argv: Sequence[str] | None = None) -> int:
    try:
        parser = _Parser(description=__doc__)
        commands = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
        for name in ("index", "report", "build", "verify"):
            command = commands.add_parser(name)
            command.add_argument("source")
            if name in ("build", "verify"):
                command.add_argument("directory", type=Path)
            command.add_argument("--part-entities", type=int, default=DEFAULT_PART_ENTITIES)
            command.add_argument("--part-bytes", type=int, default=DEFAULT_PART_BYTES)
        args = parser.parse_args(argv)
        raw = n._read(args.source, MAX_SOURCE_BYTES)
        capture = build_capture_set(raw, max_part_entities=args.part_entities,
                                    max_part_bytes=args.part_bytes)
        if args.command == "index":
            output = capture.index_bytes
        elif args.command == "report":
            output = capture.report_bytes
        else:
            if args.command == "build":
                write_directory(capture, args.directory)
            else:
                verify_directory(capture, args.directory)
            output = n.encode({"schema": SET_SCHEMA, "ok": True,
                               "entity_count": capture.entity_count,
                               "part_count": len(capture.parts),
                               "source_sha256": capture.source_sha256,
                               "canonical_source_sha256": capture.canonical_sha256,
                               "index_sha256": n.sha256(capture.index_bytes),
                               "entire_workspace_coverage_verified": False,
                               "full_use_case_publication_ready": False})
        sys.stdout.buffer.write(output)
        sys.stdout.buffer.flush()
        return 0
    except ELFError as exc:
        sys.stderr.buffer.write(n.encode({"ok": False, "error": exc.as_dict()}))
        return 2
    except OSError:
        sys.stderr.buffer.write(n.encode({"ok": False, "error": {
            "code": "io_error", "message": "Unable to read or write capture-set artifacts."}}))
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
