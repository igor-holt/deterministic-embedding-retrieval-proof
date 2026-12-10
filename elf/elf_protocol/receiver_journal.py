"""ELF-RECEIVER-JOURNAL-1: local ordered dispatch with explicit recovery.

Linux-local, cooperative writers, trusted stable ancestors, and working file /
directory fsync semantics are prerequisites. A separate trusted anchor detects
log rollback to a shorter valid prefix. Rolling back or deleting every trusted
state component together cannot be detected without external monotonic state.
No exactly-once, callback authentication, or OS-confinement claim is made.
"""
from __future__ import annotations

from dataclasses import dataclass, fields
from contextlib import contextmanager
import errno
import os
from pathlib import Path
import stat
import sys
import threading

try:
    import fcntl
except ImportError:  # Import is harmless; unsupported platforms fail before I/O/effects.
    fcntl = None

from .receiver import (AdapterResult, PreparedReceiver, RESULT_LIMIT, decode, digest,
                       encode, fail, integer, keys, result_from_record, sha256,
                       validate_result)

PROFILE = "ELF-RECEIVER-JOURNAL-1"
ANCHOR_SCHEMA = "ELF-RECEIVER-ANCHOR-1"
RECEIPT_SCHEMA = "ELF-RECEIVER-RECEIPT-1"
RECORD_DOMAIN = b"ELF-RECEIVER-JOURNAL-RECORD-1\0"
RECEIPT_DOMAIN = b"ELF-RECEIVER-RECEIPT-1\0"
ZERO = "0" * 64
LOCK_BYTES = b"ELF-RECEIVER-PERMANENT-LOCK-1\n"
ANCHOR_LIMIT = 4096
EVIDENCE_LIMIT = 1024 * 1024
RECEIPT_LIMIT = 64 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class JournalLimits:
    max_journal_bytes: int = 96 * 1024 * 1024
    max_record_bytes: int = 4096
    max_records: int = 20_001

    def __post_init__(self) -> None:
        for field in fields(self):
            value = getattr(self, field.name)
            if type(value) is not int or not 1 <= value <= field.default:
                raise ValueError("Journal limits must be positive and within profile ceilings.")


DEFAULT_LIMITS = JournalLimits()


def _platform() -> None:
    needed = ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK", "O_CLOEXEC")
    if (sys.platform != "linux" or fcntl is None
            or not all(hasattr(os, name) for name in needed)):
        fail("journal_platform", "This durability profile requires supported local Linux primitives.")


def _flags() -> int:
    return os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC


def _write_all(fd: int, raw: bytes) -> None:
    view = memoryview(raw)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise OSError("write made no progress")
        view = view[written:]


def _read(fd: int, limit: int) -> bytes:
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
        fail("journal_file", "State must be bounded regular files with one link.")
    os.lseek(fd, 0, os.SEEK_SET)
    chunks = []
    size = 0
    while True:
        chunk = os.read(fd, min(1024 * 1024, limit + 1 - size))
        if not chunk:
            return b"".join(chunks)
        size += len(chunk)
        if size > limit:
            fail("journal_limit", "State exceeds its bounded input size.")
        chunks.append(chunk)


def _exists(parent: int, name: str) -> bool:
    try:
        os.stat(name, dir_fd=parent, follow_symlinks=False)
        return True
    except FileNotFoundError:
        return False


class Journal:
    """One locked journal session; use explicit create() or resume(), then with.

    Locks are held for the whole session, including callbacks. close() releases
    descriptors, never removes state or lock files. A failed commit poisons the
    session; it must be closed and independently reopened/assessed.
    """

    def __init__(self) -> None:
        raise TypeError("Use Journal.create or Journal.resume")

    @classmethod
    def create(cls, context: PreparedReceiver, directory: os.PathLike[str] | str,
               anchor: os.PathLike[str] | str, *, limits: JournalLimits = DEFAULT_LIMITS) -> Journal:
        return cls._open(context, directory, anchor, limits, create=True)

    @classmethod
    def resume(cls, context: PreparedReceiver, directory: os.PathLike[str] | str,
               anchor: os.PathLike[str] | str, *, limits: JournalLimits = DEFAULT_LIMITS) -> Journal:
        return cls._open(context, directory, anchor, limits, create=False)

    @classmethod
    def _open(cls, context, directory, anchor, limits, *, create):
        if type(context) is not PreparedReceiver or type(limits) is not JournalLimits:
            raise TypeError("A complete preflight context and JournalLimits are required")
        _platform()
        required = 1 + 2 * len(context.invocations)
        if (limits.max_record_bytes < RESULT_LIMIT + 1024
                or limits.max_records < required
                or limits.max_journal_bytes < required * limits.max_record_bytes):
            fail("journal_capacity", "Reserve bounded intent and terminal-result capacity for the whole plan.")
        directory = Path(os.path.abspath(os.fspath(directory)))
        anchor = Path(os.path.abspath(os.fspath(anchor)))
        if (directory.name in ("", ".", "..") or anchor.name in ("", ".", "..")
                or os.path.commonpath((str(directory), str(anchor))) == str(directory)):
            fail("anchor_location", "The trusted anchor must be outside the journal directory.")
        obj = object.__new__(cls)
        obj.context, obj.limits = context, limits
        obj.directory, obj.anchor_path = directory, anchor
        obj._fds = []
        obj._operation_lock = threading.Lock()
        obj._closed = obj._poisoned = False
        obj._records = []
        obj._outcomes = []
        obj._pending = None
        obj._head, obj._length = ZERO, 0
        obj._anchor_raw = None
        obj._anchor_name = anchor.name
        obj._anchor_lock_name = anchor.name + ".lock"
        obj._anchor_next_name = anchor.name + ".next"
        try:
            obj._parent_fd = obj._fd(os.open(directory.parent, os.O_RDONLY | os.O_DIRECTORY | _flags()))
            obj._anchor_parent_fd = obj._fd(os.open(anchor.parent, os.O_RDONLY | os.O_DIRECTORY | _flags()))
            # Probe directory durability before any callback or state creation.
            os.fsync(obj._parent_fd)
            os.fsync(obj._anchor_parent_fd)
            if create:
                if (any(_exists(obj._anchor_parent_fd, name) for name in
                        (obj._anchor_name, obj._anchor_lock_name, obj._anchor_next_name))
                        or _exists(obj._parent_fd, directory.name)):
                    fail("state_exists", "Create requires absent journal and trusted anchor state.")
                os.mkdir(directory.name, mode=0o700, dir_fd=obj._parent_fd)
                os.fsync(obj._parent_fd)
            obj._directory_fd = obj._fd(os.open(directory.name, os.O_RDONLY | os.O_DIRECTORY | _flags(),
                                                dir_fd=obj._parent_fd))
            obj._lock_fd = obj._open_lock(obj._directory_fd, "writer.lock", create)
            obj._anchor_lock_fd = obj._open_lock(obj._anchor_parent_fd, obj._anchor_lock_name, create)
            flags = os.O_RDWR | os.O_APPEND | _flags()
            if create:
                flags |= os.O_CREAT | os.O_EXCL
            obj._journal_fd = obj._fd(os.open("journal.jsonl", flags, 0o600, dir_fd=obj._directory_fd))
            if set(os.listdir(obj._directory_fd)) != {"writer.lock", "journal.jsonl"}:
                fail("journal_inventory", "Journal directory contains missing or unsupported state files.")
            if _exists(obj._anchor_parent_fd, obj._anchor_next_name):
                fail("anchor_uncommitted", "An uncommitted anchor file requires explicit forensic assessment.")
            _read(obj._journal_fd, limits.max_journal_bytes)
            os.fsync(obj._journal_fd)
            os.fsync(obj._directory_fd)
            if create:
                obj._instance = os.urandom(32).hex()
                obj._commit("created", {"fragment_count": len(context.invocations),
                                         "limits": {f.name: getattr(limits, f.name) for f in fields(limits)}},
                            initial=True)
            else:
                raw = _read(obj._journal_fd, limits.max_journal_bytes)
                obj._load(raw)
                obj._anchor_raw = obj._read_anchor()
                obj._check_anchor(obj._anchor_raw)
                # Reaffirm all observed state/directory bytes before enabling effects.
                fd = obj._fd(os.open(obj._anchor_name, os.O_RDONLY | _flags(), dir_fd=obj._anchor_parent_fd))
                os.fsync(fd)
                os.fsync(obj._anchor_parent_fd)
            return obj
        except BaseException as exc:
            obj.close()
            if isinstance(exc, OSError):
                fail("journal_io", "Required journal state or durability primitives are unavailable.")
            raise

    def _fd(self, fd):
        self._fds.append(fd)
        return fd

    def _open_lock(self, parent, name, create):
        flags = os.O_RDWR | _flags()
        if create:
            flags |= os.O_CREAT | os.O_EXCL
        fd = self._fd(os.open(name, flags, 0o600, dir_fd=parent))
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN):
                fail("journal_locked", "Another writer holds this journal or trusted anchor.")
            fail("journal_locking", "Required advisory locking is unsupported.")
        if create:
            _write_all(fd, LOCK_BYTES)
            os.fsync(fd)
            os.fsync(parent)
        if _read(fd, 256) != LOCK_BYTES:
            fail("journal_lock", "The permanent lock file is invalid.")
        return fd

    def _load(self, raw):
        if not raw or not raw.endswith(b"\n"):
            fail("journal_truncated", "Journal must contain complete LF-terminated records.")
        lines = raw.split(b"\n")[:-1]
        if len(lines) > self.limits.max_records:
            fail("journal_limit", "Journal exceeds the record-count budget.")
        for line in lines:
            framed = line + b"\n"
            record = keys(decode(framed, self.limits.max_record_bytes), {
                "schema", "context_sha256", "instance_id", "record", "previous",
                "event", "data", "record_sha256"})
            if encode(record) != framed:
                fail("journal_encoding", "Journal records must use the exact canonical encoding.")
            if not self._records:
                self._instance = digest(record["instance_id"])
            self._validate_record(record)
            self._accept(record)
            self._length += len(framed)

    def _validate_record(self, record):
        if (record["schema"] != PROFILE or record["context_sha256"] != self.context.context_sha256
                or record["instance_id"] != self._instance):
            fail("journal_context", "Journal belongs to another context or instance.")
        if (integer(record["record"], minimum=1) != len(self._records) + 1
                or digest(record["previous"]) != self._head):
            fail("journal_order", "Journal order or predecessor binding is invalid.")
        payload = {key: value for key, value in record.items() if key != "record_sha256"}
        if digest(record["record_sha256"]) != sha256(RECORD_DOMAIN + encode(payload)):
            fail("journal_hash", "A journal record differs from its hash binding.")
        event, data = record["event"], record["data"]
        if not self._records:
            keys(data, {"fragment_count", "limits"})
            if (event != "created" or integer(data["fragment_count"], minimum=1) != len(self.context.invocations)
                    or data["limits"] != {f.name: getattr(self.limits, f.name) for f in fields(self.limits)}):
                fail("journal_created", "The initial journal binding is invalid.")
        elif self._pending is None:
            keys(data, {"sequence", "invocation_sha256"})
            sequence = len(self._outcomes) + 1
            if (event != "intent" or sequence > len(self.context.invocations)
                    or integer(data["sequence"], minimum=1) != sequence
                    or digest(data["invocation_sha256"]) != self.context.invocations[sequence - 1].invocation_sha256):
                fail("journal_intent", "Only the next bound invocation may acquire an intent.")
        else:
            expected = {"sequence", "intent_sha256", "result"}
            if event == "reconciled":
                expected |= {"evidence_sha256", "evidence_bytes"}
            elif event != "outcome":
                fail("journal_outcome", "An unresolved intent requires one terminal outcome or reconciliation.")
            keys(data, expected)
            if (integer(data["sequence"], minimum=1) != self._pending["data"]["sequence"]
                    or digest(data["intent_sha256"]) != self._pending["record_sha256"]):
                fail("journal_intent", "Terminal result does not bind the pending intent and sequence.")
            result_from_record(data["result"])
            if event == "reconciled":
                digest(data["evidence_sha256"])
                integer(data["evidence_bytes"], minimum=1, maximum=EVIDENCE_LIMIT)

    def _accept(self, record):
        if record["event"] == "intent":
            self._pending = record
        elif record["event"] in ("outcome", "reconciled"):
            data = record["data"]
            self._outcomes.append({"result": data["result"],
                                   "origin": "adapter" if record["event"] == "outcome" else "reconciliation",
                                   "evidence_sha256": data.get("evidence_sha256"),
                                   "evidence_bytes": data.get("evidence_bytes")})
            self._pending = None
        self._records.append(record)
        self._head = record["record_sha256"]

    def _anchor_value(self, *, length=None, count=None, head=None):
        return {"schema": ANCHOR_SCHEMA, "context_sha256": self.context.context_sha256,
                "instance_id": self._instance,
                "committed_bytes": self._length if length is None else length,
                "record_count": len(self._records) if count is None else count,
                "head_sha256": self._head if head is None else head}

    def _read_anchor(self):
        fd = os.open(self._anchor_name, os.O_RDONLY | _flags(), dir_fd=self._anchor_parent_fd)
        try:
            return _read(fd, ANCHOR_LIMIT)
        finally:
            os.close(fd)

    def _check_anchor(self, raw):
        value = keys(decode(raw, ANCHOR_LIMIT), {"schema", "context_sha256", "instance_id",
                                                "committed_bytes", "record_count", "head_sha256"})
        integer(value["committed_bytes"], minimum=1, maximum=self.limits.max_journal_bytes)
        integer(value["record_count"], minimum=1, maximum=self.limits.max_records)
        digest(value["context_sha256"])
        digest(value["instance_id"])
        digest(value["head_sha256"])
        if encode(value) != raw or value != self._anchor_value():
            fail("journal_anchor_mismatch", "Journal and trusted committed length/count/head disagree; no repair is automatic.")

    def _check_live(self):
        if self._closed or self._poisoned:
            fail("journal_session", "The closed or uncertain journal session cannot dispatch.")
        for parent, name, fd in ((self._directory_fd, "writer.lock", self._lock_fd),
                                 (self._directory_fd, "journal.jsonl", self._journal_fd),
                                 (self._anchor_parent_fd, self._anchor_lock_name, self._anchor_lock_fd)):
            current = os.stat(name, dir_fd=parent, follow_symlinks=False)
            opened = os.fstat(fd)
            if (not stat.S_ISREG(current.st_mode) or current.st_nlink != 1
                    or (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino)):
                fail("journal_changed", "A permanent state or lock file was replaced.")
        if os.fstat(self._journal_fd).st_size != self._length:
            fail("journal_changed", "Journal length changed outside the locked session.")
        if _exists(self._anchor_parent_fd, self._anchor_next_name):
            fail("anchor_uncommitted", "Uncommitted anchor state blocks dispatch.")
        if self._anchor_raw is not None:
            raw = self._read_anchor()
            if raw != self._anchor_raw:
                fail("journal_anchor_changed", "The trusted anchor changed outside this session.")
            self._check_anchor(raw)

    def _store_anchor(self, raw, *, initial):
        name = self._anchor_name if initial else self._anchor_next_name
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _flags(), 0o600,
                     dir_fd=self._anchor_parent_fd)
        try:
            _write_all(fd, raw)
            os.fsync(fd)
        finally:
            os.close(fd)
        if not initial:
            os.replace(self._anchor_next_name, self._anchor_name,
                       src_dir_fd=self._anchor_parent_fd, dst_dir_fd=self._anchor_parent_fd)
        os.fsync(self._anchor_parent_fd)

    def _commit(self, event, data, *, initial=False):
        self._check_live()
        payload = {"schema": PROFILE, "context_sha256": self.context.context_sha256,
                   "instance_id": self._instance, "record": len(self._records) + 1,
                   "previous": self._head, "event": event, "data": data}
        record = dict(payload, record_sha256=sha256(RECORD_DOMAIN + encode(payload)))
        framed = encode(record)
        self._validate_record(record)
        if (len(framed) > self.limits.max_record_bytes
                or self._length + len(framed) > self.limits.max_journal_bytes
                or len(self._records) + 1 > self.limits.max_records):
            fail("journal_limit", "The next complete record exceeds the journal budget.")
        anchor = encode(self._anchor_value(length=self._length + len(framed),
                                          count=len(self._records) + 1, head=record["record_sha256"]))
        try:
            _write_all(self._journal_fd, framed)
            os.fsync(self._journal_fd)
            self._store_anchor(anchor, initial=initial)
        except BaseException:
            self._poisoned = True
            fail("journal_commit_uncertain", "Append or anchor durability is uncertain; close and assess without retrying effects.")
        self._length += len(framed)
        self._accept(record)
        self._anchor_raw = anchor

    @contextmanager
    def _operation(self):
        if not self._operation_lock.acquire(blocking=False):
            fail("journal_busy", "A concurrent or reentrant operation already owns this session.")
        try:
            yield
        finally:
            self._operation_lock.release()

    def run(self) -> dict:
        with self._operation():
            return self._run()

    def _run(self) -> dict:
        """Dispatch in authored order; a prior durable intent performs zero callbacks."""
        self._check_live()
        if self._pending is not None:
            return self._receipt()
        while len(self._outcomes) < len(self.context.invocations):
            sequence = len(self._outcomes) + 1
            invocation = self.context.invocations[sequence - 1]
            self._commit("intent", {"sequence": sequence,
                                     "invocation_sha256": invocation.invocation_sha256})
            try:
                outcome = self.context.adapters[sequence - 1].callback(invocation)
                result = validate_result(outcome)
            except Exception:
                fail("adapter_in_doubt", "Adapter did not supply a valid terminal result; explicit reconciliation is required.")
            self._commit("outcome", {"sequence": sequence,
                                      "intent_sha256": self._pending["record_sha256"], "result": result})
        return self._receipt()

    def reconcile(self, *, sequence: int, intent_sha256: str, resolution: AdapterResult,
                  evidence: bytes) -> dict:
        """Record an operator's explicit terminal resolution; never invoke/retry an adapter."""
        with self._operation():
            return self._reconcile(sequence=sequence, intent_sha256=intent_sha256,
                                   resolution=resolution, evidence=evidence)

    def _reconcile(self, *, sequence, intent_sha256, resolution, evidence):
        self._check_live()
        result = validate_result(resolution)
        integer(sequence, minimum=1)
        digest(intent_sha256)
        if type(evidence) is not bytes or not 1 <= len(evidence) <= EVIDENCE_LIMIT:
            fail("reconciliation_evidence", "Explicit bounded immutable reconciliation evidence is required.")
        if (self._pending is None or sequence != self._pending["data"]["sequence"]
                or intent_sha256 != self._pending["record_sha256"]):
            fail("reconciliation_intent", "Resolution must name the exact pending sequence and intent.")
        self._commit("reconciled", {"sequence": sequence, "intent_sha256": intent_sha256,
                                     "result": result, "evidence_sha256": sha256(evidence),
                                     "evidence_bytes": len(evidence)})
        return self._receipt()

    def receipt(self) -> dict:
        with self._operation():
            return self._receipt()

    def _receipt(self) -> dict:
        self._check_live()
        rows = []
        for invocation in self.context.invocations:
            sequence = invocation.sequence
            completed = self._outcomes[sequence - 1] if sequence <= len(self._outcomes) else None
            pending = self._pending is not None and self._pending["data"]["sequence"] == sequence
            rows.append({"sequence": sequence, "module_id": invocation.module_id,
                         "target": invocation.target, "adapter_id": invocation.adapter_id,
                         "implementation_sha256": invocation.implementation_sha256,
                         "invocation_sha256": invocation.invocation_sha256,
                         "dispatch_state": "committed" if completed else "in_doubt" if pending else "not_started",
                         "result": result_from_record(completed["result"]).as_record() if completed else None,
                         "result_origin": completed["origin"] if completed else None,
                         "reconciliation_evidence_sha256": completed["evidence_sha256"] if completed else None,
                         "reconciliation_evidence_bytes": completed["evidence_bytes"] if completed else None})
        state = ("in_doubt" if self._pending is not None else
                 "complete" if len(self._outcomes) == len(rows) else "ready")
        evidence = {"schema": RECEIPT_SCHEMA, "context_sha256": self.context.context_sha256,
                    "receiver_implementation_sha256": self.context.receiver_implementation_sha256,
                    "dispatch_state": state, "all_done": state == "complete" and
                    all(row["result"]["status"] == "done" for row in rows), "fragments": rows}
        raw = encode(evidence)
        if len(raw) > RECEIPT_LIMIT:
            fail("receipt_limit", "Receipt exceeds the local output budget.")
        return {"deterministic_evidence": evidence,
                "evidence_sha256": sha256(RECEIPT_DOMAIN + raw),
                "journal_observation": {"instance_id": self._instance, "head_sha256": self._head,
                    "committed_bytes": self._length, "record_count": len(self._records),
                    "pending_sequence": self._pending["data"]["sequence"] if self._pending else None,
                    "pending_intent_sha256": self._pending["record_sha256"] if self._pending else None}}

    def close(self) -> None:
        with self._operation():
            self._close()

    def _close(self) -> None:
        if getattr(self, "_closed", True):
            return
        self._closed = True
        for fd in reversed(self._fds):
            try:
                os.close(fd)
            except OSError:
                pass
        self._fds.clear()

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()
