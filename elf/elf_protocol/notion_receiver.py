"""ELF-NOTION-RECEIVER-1: typed snapshot verification through a durable journal.

The existing Notion transformer and generic receiver are unchanged. This
profile admits one complete snapshot/part at a time, prevalidates every entity
and generated artifact, and fixes callback/reconciliation results to the
existing capture-report semantics. Source prose never selects operations.
"""
from __future__ import annotations

from dataclasses import dataclass
import hmac
import json
from pathlib import Path

from . import notion_snapshot as n
from . import receiver as r
from . import receiver_identity as identity
from . import receiver_journal as j

PROFILE = "ELF-NOTION-RECEIVER-1"
RECEIPT_SCHEMA = "ELF-NOTION-RECEIVER-RECEIPT-1"
TARGET = "ELF Notion snapshot verifier"
ADAPTER_ID = "notion_snapshot_verification_v1"
INPUT_ID = "snapshot"
INPUT_ROLES = ("snapshot",)
REPORT_DOMAIN = b"ELF-NOTION-RECEIVER-REPORT-1\0"
FRAGMENT_REPORT_DOMAIN = b"ELF-NOTION-RECEIVER-FRAGMENT-1\0"
RECEIPT_DOMAIN = b"ELF-NOTION-RECEIVER-RECEIPT-1\0"
SOURCE_DOMAIN = b"ELF-NOTION-RECEIVER-INSTALLED-SOURCES-1\0"
MAX_REPORT_BYTES = 64 * 1024 * 1024
SOURCE_FILES = tuple(sorted(set(identity.FILES) | {
    "elf_protocol/notion_snapshot.py",
    "elf_protocol/notion_receiver.py",
    "scripts/elf_notion_receiver.py",
}))


def _fail(code: str, message: str) -> None:
    r.fail("notion_" + code, message)


def installed_source_inventory() -> tuple[dict, ...]:
    """Fixed local execution sources, including transitive receiver identities.

    No input path chooses code. A stable trusted installation/interpreter is
    assumed; this is an identity assertion, not live-code authentication.
    """
    root = Path(__file__).resolve().parents[1]
    result = []
    for name in SOURCE_FILES:
        raw = r.capture_file(root / name, 1024 * 1024)
        result.append({"path": name, "bytes": len(raw), "sha256": r.sha256(raw)})
    return tuple(result)


def installed_implementation_identity() -> str:
    return r.sha256(SOURCE_DOMAIN + r.encode(installed_source_inventory()))


def _bounded_encode(value: object, limit: int) -> bytes:
    encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False, sort_keys=True,
                               separators=(",", ":"))
    output = bytearray()
    for part in encoder.iterencode(value):
        chunk = part.encode("utf-8", "strict")
        if len(output) + len(chunk) + 1 > limit:
            _fail("output_limit", "Derived typed evidence exceeds its byte budget.")
        output.extend(chunk)
    output.append(10)
    return bytes(output)


@dataclass(frozen=True, slots=True, init=False)
class PreparedNotionReceiver:
    receiver: r.PreparedReceiver
    snapshot_source: bytes
    snapshot: n.Snapshot
    report_bytes: bytes
    report_sha256: str
    adapter_implementation_sha256: str
    outcomes: tuple[r.AdapterResult, ...]
    capture_summary: tuple[tuple[str, object], ...]

    def __init__(self) -> None:
        raise TypeError("Use prepare_snapshot to validate the complete typed context.")

    def expected_result(self, sequence: int) -> r.AdapterResult:
        r.integer(sequence, minimum=1, maximum=len(self.outcomes))
        return self.outcomes[sequence - 1]


@dataclass(frozen=True, slots=True)
class _Material:
    snapshot_source: bytes
    snapshot: n.Snapshot
    report_bytes: bytes
    report_sha256: str
    outcomes: tuple[r.AdapterResult, ...]
    capture_summary: tuple[tuple[str, object], ...]
    registry: tuple[r.AdapterRegistration, ...]


def _materialize(snapshot_source: bytes, manifest: bytes, plan: bytes, *,
                 trusted_receiver_implementation_sha256: str,
                 trusted_adapter_implementation_sha256: str,
                 limits: r.ReceiverLimits) -> _Material:
    if type(limits) is not r.ReceiverLimits:
        raise TypeError("limits must be ReceiverLimits")
    r.digest(trusted_receiver_implementation_sha256)
    r.digest(trusted_adapter_implementation_sha256)
    if (trusted_receiver_implementation_sha256 != identity.installed_implementation_identity()
            or trusted_adapter_implementation_sha256 != installed_implementation_identity()):
        _fail("implementation", "Separately trusted identities must match the fixed installed sources.")
    if type(snapshot_source) is not bytes:
        _fail("input_type", "An explicit immutable snapshot byte string is required.")
    if len(snapshot_source) > min(limits.max_input_file_bytes, limits.max_input_bytes):
        _fail("snapshot_limit", "The complete snapshot exceeds the unchanged receiver input budget.")
    if type(manifest) is not bytes or len(manifest) > limits.max_manifest_bytes:
        _fail("manifest_limit", "The entire generated manifest must fit the receiver byte budget.")
    if type(plan) is not bytes or len(plan) > limits.max_plan_bytes:
        _fail("plan_limit", "The entire generated plan must fit the receiver byte budget.")
    snapshot = n.load_snapshot(snapshot_source)
    if len(snapshot.entities) > limits.max_fragments:
        _fail("fragment_limit", "Every captured entity must fit the unchanged fragment ceiling.")
    # This exact reconstruction checks every generated target, module, directive
    # and note, including all source/provenance hashes, before any callback.
    n.verify_snapshot_bundle(snapshot, manifest, plan)
    report = n.capture_report(snapshot)
    if (type(report["fragments"]) is not list
            or len(report["fragments"]) != len(snapshot.entities)
            or report["entity_count"] != len(snapshot.entities)):
        _fail("report", "The capture report must account for every captured entity.")
    if (report["entire_workspace_coverage_verified"] is not False
            or report["full_use_case_publication_ready"] is not False):
        _fail("scope", "This profile cannot certify complete workspace coverage or publication.")
    report_bytes = _bounded_encode(report, MAX_REPORT_BYTES)
    report_hash = r.sha256(REPORT_DOMAIN + report_bytes)
    outcomes = []
    for entity, row in zip(snapshot.entities, report["fragments"]):
        if (row["module_id"] != entity.module_id or row["source_id"] != entity.source_id
                or row["content_sha256"] != entity.content_sha256
                or row["binding_sha256"] != entity.binding_sha256
                or type(row["blockers"]) is not list
                or any(type(value) is not str for value in row["blockers"])
                or row["status"] != ("blocked" if row["blockers"] else "done")
                or row["work"] != "captured_text_and_metadata_verification"):
            _fail("report", "A capture-report outcome does not match its exact entity binding.")
        result = r.AdapterResult(row["status"],
            "notion_capture_verified" if row["status"] == "done" else "notion_capture_blocked",
            tuple(sorted({
                "blockers": n.encode(row["blockers"]).decode("utf-8").removesuffix("\n"),
                "capture_report_sha256": report_hash,
                "content_sha256": entity.content_sha256,
                "entity_binding_sha256": entity.binding_sha256,
                "fragment_report_sha256": r.sha256(FRAGMENT_REPORT_DOMAIN + n.encode(row)),
                "full_use_case_publication_ready": "false",
                "snapshot_canonical_sha256": snapshot.canonical_sha256,
                "snapshot_source_sha256": snapshot.source_sha256,
                "work": "captured_text_and_metadata_verification",
            }.items())))
        r.validate_result(result)
        outcomes.append(result)
    frozen_outcomes = tuple(outcomes)
    modules = tuple(entity.module_id for entity in snapshot.entities)

    def verify(invocation: r.Invocation) -> r.AdapterResult:
        if (type(invocation) is not r.Invocation or type(invocation.sequence) is not int
                or not 1 <= invocation.sequence <= len(frozen_outcomes)
                or invocation.module_id != modules[invocation.sequence - 1]
                or invocation.target != TARGET or invocation.adapter_id != ADAPTER_ID
                or invocation.implementation_sha256 != trusted_adapter_implementation_sha256
                or type(invocation.inputs) is not tuple or len(invocation.inputs) != 1):
            _fail("invocation", "Invocation does not match the complete prepared entity inventory.")
        bound = invocation.inputs[0]
        if (type(bound) is not r.BoundInput or bound.role != "snapshot"
                or bound.input_id != INPUT_ID or bound.sha256 != snapshot.source_sha256
                or type(bound.data) is not bytes or bound.data != snapshot_source):
            _fail("snapshot_binding", "Invocation does not carry the exact immutable snapshot.")
        return frozen_outcomes[invocation.sequence - 1]

    summary = {name: report[name] for name in (
        "scope_kind", "entity_count", "expected_entity_count", "inventory_matches",
        "inventory_complete_asserted", "capture_metadata_complete", "declared_scope_ready",
        "entire_workspace_coverage_verified", "public_content_scope_clear",
        "full_use_case_publication_ready")}
    summary.update({"missing_expected_count": len(report["missing_ids"]),
                    "undeclared_count": len(report["undeclared_ids"]),
                    "dangling_child_count": len(report["dangling_child_ids"]),
                    "limitations_count": len(report["limitations"])})
    registry = (r.AdapterRegistration(TARGET, ADAPTER_ID, trusted_adapter_implementation_sha256,
                                      INPUT_ROLES, verify),)
    return _Material(snapshot_source, snapshot, report_bytes, report_hash,
                     frozen_outcomes, tuple(sorted(summary.items())), registry)


def _finish(material: _Material, manifest: bytes, plan: bytes, bindings: bytes, *,
            trusted_receiver_implementation_sha256: str,
            limits: r.ReceiverLimits) -> PreparedNotionReceiver:
    context = r.preflight(manifest, plan, bindings,
        (r.InputBytes(INPUT_ID, material.snapshot_source),), material.registry,
        trusted_implementation_sha256=trusted_receiver_implementation_sha256, limits=limits)
    # The transform's reconstruction has already fixed every entity and target;
    # the generic preflight has now fixed all roles, code and external bytes.
    result = object.__new__(PreparedNotionReceiver)
    for name, value in {
        "receiver": context, "snapshot_source": material.snapshot_source,
        "snapshot": material.snapshot, "report_bytes": material.report_bytes,
        "report_sha256": material.report_sha256,
        "adapter_implementation_sha256": material.registry[0].implementation_sha256,
        "outcomes": material.outcomes, "capture_summary": material.capture_summary,
    }.items():
        object.__setattr__(result, name, value)
    return result


def prepare_snapshot(snapshot_source: bytes, manifest: bytes, plan: bytes, bindings: bytes, *,
                     trusted_receiver_implementation_sha256: str,
                     trusted_adapter_implementation_sha256: str,
                     limits: r.ReceiverLimits = r.DEFAULT_LIMITS) -> PreparedNotionReceiver:
    """Validate every source/entity/artifact/binding before any journal exists."""
    material = _materialize(snapshot_source, manifest, plan,
        trusted_receiver_implementation_sha256=trusted_receiver_implementation_sha256,
        trusted_adapter_implementation_sha256=trusted_adapter_implementation_sha256, limits=limits)
    return _finish(material, manifest, plan, bindings,
        trusted_receiver_implementation_sha256=trusted_receiver_implementation_sha256, limits=limits)


def bind_snapshot(snapshot_source: bytes, manifest: bytes, plan: bytes, *,
                  trusted_receiver_implementation_sha256: str,
                  trusted_adapter_implementation_sha256: str,
                  limits: r.ReceiverLimits = r.DEFAULT_LIMITS) -> bytes:
    """Emit a complete explicit binding only after both preflight layers pass."""
    material = _materialize(snapshot_source, manifest, plan,
        trusted_receiver_implementation_sha256=trusted_receiver_implementation_sha256,
        trusted_adapter_implementation_sha256=trusted_adapter_implementation_sha256, limits=limits)
    parsed = r.core.load_manifest(manifest, r.core.Limits(
        max_manifest_bytes=limits.max_manifest_bytes, max_records=limits.max_fragments))
    binding = {"schema": r.PROFILE,
        "receiver_implementation_sha256": trusted_receiver_implementation_sha256,
        "manifest_source_sha256": parsed.source_sha256,
        "manifest_canonical_sha256": parsed.canonical_sha256, "plan_sha256": r.sha256(plan),
        "inputs": [{"input_id": INPUT_ID, "bytes": len(snapshot_source),
                    "sha256": material.snapshot.source_sha256}],
        "fragments": [{"sequence": sequence, "module_id": fragment.module_id, "target": TARGET,
            "adapter_id": ADAPTER_ID, "implementation_sha256": trusted_adapter_implementation_sha256,
            "inputs": [{"role": "snapshot", "input_id": INPUT_ID}]}
            for sequence, fragment in enumerate(parsed.fragments, 1)]}
    raw = _bounded_encode(binding, limits.max_binding_bytes)
    return _finish(material, manifest, plan, raw,
        trusted_receiver_implementation_sha256=trusted_receiver_implementation_sha256,
        limits=limits).receiver.bindings_source


def _validate_journal(prepared: PreparedNotionReceiver, receipt: dict) -> None:
    """Reject generic/manual state that contradicts this profile's typed result."""
    evidence = receipt["deterministic_evidence"]
    if (evidence["schema"] != j.RECEIPT_SCHEMA
            or evidence["context_sha256"] != prepared.receiver.context_sha256
            or evidence["receiver_implementation_sha256"] != prepared.receiver.receiver_implementation_sha256
            or len(evidence["fragments"]) != len(prepared.outcomes)
            or receipt["evidence_sha256"] != r.sha256(j.RECEIPT_DOMAIN + r.encode(evidence))):
        _fail("journal_context", "Journal evidence does not match the complete typed context.")
    for invocation, expected, row in zip(prepared.receiver.invocations, prepared.outcomes,
                                         evidence["fragments"]):
        if any(row[name] != getattr(invocation, name) for name in (
                "sequence", "module_id", "target", "adapter_id", "implementation_sha256",
                "invocation_sha256")):
            _fail("journal_context", "A journal row does not match the typed invocation.")
        if row["dispatch_state"] == "committed":
            if row["result"] != expected.as_record():
                _fail("journal_result", "A committed result contradicts the bound capture-report verdict.")
        elif row["result"] is not None:
            _fail("journal_result", "An uncommitted invocation cannot carry a typed terminal result.")


def _receipt(prepared: PreparedNotionReceiver, receipt: dict) -> dict:
    _validate_journal(prepared, receipt)
    evidence = {"schema": RECEIPT_SCHEMA, "profile": PROFILE,
        "context_sha256": prepared.receiver.context_sha256,
        "receiver_implementation_sha256": prepared.receiver.receiver_implementation_sha256,
        "adapter_implementation_sha256": prepared.adapter_implementation_sha256,
        "snapshot_source_sha256": prepared.snapshot.source_sha256,
        "snapshot_canonical_sha256": prepared.snapshot.canonical_sha256,
        "snapshot_bytes": len(prepared.snapshot_source),
        "capture_report_sha256": prepared.report_sha256,
        "capture_report_bytes": len(prepared.report_bytes),
        "capture_summary": dict(prepared.capture_summary),
        "dispatch_state": receipt["deterministic_evidence"]["dispatch_state"],
        "all_done": receipt["deterministic_evidence"]["all_done"],
        "full_use_case_publication_ready": False,
        "journal_evidence": receipt["deterministic_evidence"]}
    raw = _bounded_encode(evidence, j.RECEIPT_LIMIT)
    return {"deterministic_evidence": evidence,
            "evidence_sha256": r.sha256(RECEIPT_DOMAIN + raw),
            "journal_observation": receipt["journal_observation"]}


@dataclass(frozen=True, slots=True, init=False)
class NotionJournal:
    """Typed guard around the unchanged journal's exclusive operation boundary.

    Receipt validation and dispatch/reconciliation share its operation lock, so
    a generic operation cannot interleave between the typed check and dispatch.
    Direct generic access is not an authority to change this profile's verdict.
    """
    prepared: PreparedNotionReceiver
    _journal: j.Journal

    def __init__(self) -> None:
        raise TypeError("Use explicit NotionJournal.create or NotionJournal.resume.")

    @classmethod
    def _open(cls, prepared, directory, anchor, *, create, limits):
        if type(prepared) is not PreparedNotionReceiver:
            raise TypeError("A completely prepared typed Notion context is required.")
        opener = j.Journal.create if create else j.Journal.resume
        journal = opener(prepared.receiver, directory, anchor, limits=limits)
        try:
            with journal._operation():
                _validate_journal(prepared, journal._receipt())
        except BaseException:
            journal.close()
            raise
        result = object.__new__(cls)
        object.__setattr__(result, "prepared", prepared)
        object.__setattr__(result, "_journal", journal)
        return result

    @classmethod
    def create(cls, prepared: PreparedNotionReceiver, directory, anchor, *,
               limits: j.JournalLimits = j.DEFAULT_LIMITS) -> NotionJournal:
        return cls._open(prepared, directory, anchor, create=True, limits=limits)

    @classmethod
    def resume(cls, prepared: PreparedNotionReceiver, directory, anchor, *,
               limits: j.JournalLimits = j.DEFAULT_LIMITS) -> NotionJournal:
        return cls._open(prepared, directory, anchor, create=False, limits=limits)

    def run(self) -> dict:
        with self._journal._operation():
            _validate_journal(self.prepared, self._journal._receipt())
            return _receipt(self.prepared, self._journal._run())

    def receipt(self) -> dict:
        with self._journal._operation():
            return _receipt(self.prepared, self._journal._receipt())

    def reconcile(self, *, sequence: int, intent_sha256: str,
                  resolution: r.AdapterResult, evidence: bytes) -> dict:
        with self._journal._operation():
            _validate_journal(self.prepared, self._journal._receipt())
            expected = self.prepared.expected_result(sequence)
            actual = r.validate_result(resolution)
            if not hmac.compare_digest(r.encode(actual), r.encode(expected.as_record())):
                _fail("reconciliation_result", "Resolution must equal the exact recomputed typed result.")
            result = self._journal._reconcile(sequence=sequence, intent_sha256=intent_sha256,
                                              resolution=resolution, evidence=evidence)
            return _receipt(self.prepared, result)

    def close(self) -> None:
        self._journal.close()

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()
