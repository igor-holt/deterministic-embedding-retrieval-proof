"""ELF-RECEIVER-BINDING-1: immutable, complete preflight for trusted adapters.

This local profile does not change ESF records. Neither directive prose nor
notes select code or parameters. Registry identities are assertions made by
the trusted operator; hashes do not authenticate arbitrary Python callbacks.
"""
from __future__ import annotations

from dataclasses import dataclass, fields
import hashlib
import hmac
import json
import os
import re
import stat
from typing import Callable, Sequence

from . import core
from .core import ELFError

PROFILE = "ELF-RECEIVER-BINDING-1"
CONTEXT_DOMAIN = b"ELF-RECEIVER-CONTEXT-1\0"
INVOCATION_DOMAIN = b"ELF-RECEIVER-INVOCATION-1\0"
RESULT_LIMIT = 2048
_HASH = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z", re.ASCII)
_ROLE = re.compile(r"[a-z][a-z0-9_]{0,31}\Z", re.ASCII)
_STATUSES = frozenset(("done", "blocked", "needs_owner_decision"))


def fail(code: str, message: str) -> None:
    raise ELFError("receiver_" + code, message)


def encode(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode("utf-8", "strict")


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def keys(value: object, expected: set[str]) -> dict:
    if type(value) is not dict or set(value) != expected:
        fail("fields", "Fields must exactly match the local receiver profile.")
    return value


def text(value: object, *, limit: int = 1024, blank: bool = False) -> str:
    if type(value) is not str or (not blank and not value.strip()):
        fail("string", "An explicit bounded string is required.")
    try:
        size = len(value.encode("utf-8", "strict"))
    except UnicodeError:
        fail("unicode", "Unpaired Unicode surrogates are not supported.")
    if size > limit:
        fail("string_limit", "A string exceeds its local byte limit.")
    return value


def digest(value: object) -> str:
    if type(value) is not str or _HASH.fullmatch(value) is None:
        fail("digest", "A lowercase SHA-256 identity is required.")
    return value


def identifier(value: object) -> str:
    if type(value) is not str or _IDENTIFIER.fullmatch(value) is None:
        fail("identifier", "An ASCII identifier of 1 to 128 characters is required.")
    return value


def integer(value: object, *, minimum: int = 0, maximum: int = (1 << 63) - 1) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        fail("integer", "An integer is outside the explicit local range.")
    return value


def _pairs(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            fail("duplicate_key", "Repeated JSON keys reject the entire input.")
        result[key] = value
    return result


def _integer_token(value: str) -> int:
    digits = value[1:] if value.startswith("-") else value
    ceiling = "9223372036854775807"
    if len(digits) > 19 or (len(digits) == 19 and digits > ceiling):
        fail("integer_range", "Integer magnitude exceeds the fixed 63-bit limit.")
    return int(value)


def positive_decimal_token(value: str) -> int:
    """Bound a CLI sequence before conversion, independent of Python digit limits."""
    if type(value) is not str or not value or len(value) > 19:
        fail("integer_range", "A positive sequence must fit the fixed 63-bit decimal limit.")
    if re.fullmatch(r"[0-9]+", value, re.ASCII) is None:
        fail("integer", "A sequence must use positive ASCII decimal digits.")
    return integer(_integer_token(value), minimum=1)


def _no_float(_value: str) -> None:
    fail("number", "Floating-point and non-finite numbers are unsupported.")


def decode(raw: bytes, limit: int, *, depth_limit: int = 8) -> object:
    if type(raw) is not bytes:
        fail("input_type", "Inputs must be immutable bytes.")
    if len(raw) > limit:
        fail("input_limit", "Input exceeds the declared byte budget.")
    if raw.startswith(b"\xef\xbb\xbf"):
        fail("bom", "A UTF-8 byte-order mark is unsupported.")
    try:
        source = raw.decode("utf-8", "strict")
        depth = 0
        quoted = escaped = False
        for char in source:
            if quoted:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    quoted = False
            elif char == '"':
                quoted = True
            elif char in "[{":
                depth += 1
                if depth > depth_limit:
                    fail("depth", "JSON nesting exceeds the explicit local limit.")
            elif char in "]}":
                depth -= 1
        return json.loads(source, object_pairs_hook=_pairs, parse_int=_integer_token,
                          parse_float=_no_float, parse_constant=_no_float)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ELFError("receiver_json", "Input is not valid bounded UTF-8 JSON.") from exc


@dataclass(frozen=True, slots=True)
class ReceiverLimits:
    max_manifest_bytes: int = 8 * 1024 * 1024
    max_plan_bytes: int = 64 * 1024 * 1024
    max_binding_bytes: int = 4 * 1024 * 1024
    max_input_bytes: int = 64 * 1024 * 1024
    max_input_file_bytes: int = 16 * 1024 * 1024
    max_inputs: int = 10_000
    max_fragments: int = 10_000

    def __post_init__(self) -> None:
        for field in fields(self):
            value = getattr(self, field.name)
            if type(value) is not int or not 1 <= value <= field.default:
                raise ValueError("Receiver limits must be positive and no larger than profile ceilings.")


DEFAULT_LIMITS = ReceiverLimits()


@dataclass(frozen=True, slots=True)
class InputBytes:
    input_id: str
    data: bytes


@dataclass(frozen=True, slots=True)
class BoundInput:
    role: str
    input_id: str
    data: bytes
    sha256: str


@dataclass(frozen=True, slots=True)
class Invocation:
    sequence: int
    module_id: str
    target: str
    adapter_id: str
    implementation_sha256: str
    inputs: tuple[BoundInput, ...]
    context_sha256: str
    invocation_sha256: str


@dataclass(frozen=True, slots=True)
class AdapterResult:
    status: str
    code: str
    details: tuple[tuple[str, str], ...] = ()

    def as_record(self) -> dict:
        return {"status": self.status, "code": self.code, "details": dict(self.details)}


def validate_result(value: AdapterResult) -> dict:
    if (type(value) is not AdapterResult or type(value.status) is not str
            or value.status not in _STATUSES):
        fail("result", "An adapter must return a supported terminal result.")
    identifier(value.code)
    if type(value.details) is not tuple or len(value.details) > 16:
        fail("result", "Result details must be a bounded immutable tuple.")
    names = []
    for item in value.details:
        if type(item) is not tuple or len(item) != 2:
            fail("result", "Result details require explicit name/value pairs.")
        names.append(identifier(item[0]))
        text(item[1], limit=512, blank=True)
    if names != sorted(set(names)):
        fail("result", "Result detail names must be unique and sorted.")
    record = value.as_record()
    if len(encode(record)) > RESULT_LIMIT:
        fail("result_limit", "The adapter result exceeds its byte budget.")
    return record


def result_from_record(value: object) -> AdapterResult:
    data = keys(value, {"status", "code", "details"})
    if type(data["details"]) is not dict or any(type(name) is not str for name in data["details"]):
        fail("result", "Explicit result details are required.")
    result = AdapterResult(data["status"], data["code"], tuple(sorted(data["details"].items())))
    validate_result(result)
    return result


@dataclass(frozen=True, slots=True)
class AdapterRegistration:
    target: str
    adapter_id: str
    implementation_sha256: str
    input_roles: tuple[str, ...]
    callback: Callable[[Invocation], AdapterResult]


def registry_map(registry: Sequence[AdapterRegistration]) -> dict[str, AdapterRegistration]:
    if type(registry) not in (tuple, list) or len(registry) > 1024:
        fail("registry", "A bounded explicit trusted registry is required.")
    result = {}
    ids = set()
    for adapter in registry:
        if type(adapter) is not AdapterRegistration or not callable(adapter.callback):
            fail("registry", "A trusted registration and callable are required.")
        text(adapter.target)
        identifier(adapter.adapter_id)
        digest(adapter.implementation_sha256)
        if (type(adapter.input_roles) is not tuple or len(adapter.input_roles) > 32
                or any(type(role) is not str or _ROLE.fullmatch(role) is None
                       for role in adapter.input_roles)
                or len(set(adapter.input_roles)) != len(adapter.input_roles)):
            fail("registry", "Input-role contracts must be explicit, unique and bounded.")
        if adapter.target in result or adapter.adapter_id in ids:
            fail("registry", "Targets and adapter identifiers must be unique in the registry.")
        result[adapter.target] = adapter
        ids.add(adapter.adapter_id)
    return result


@dataclass(frozen=True, slots=True, init=False)
class PreparedReceiver:
    manifest: core.Manifest
    manifest_source: bytes
    plan: bytes
    bindings_source: bytes
    bindings_canonical: bytes
    context_sha256: str
    receiver_implementation_sha256: str
    invocations: tuple[Invocation, ...]
    adapters: tuple[AdapterRegistration, ...]
    limits: ReceiverLimits

    def __init__(self) -> None:
        raise TypeError("Use preflight to construct a complete immutable receiver context.")


def _plan(manifest: core.Manifest, limit: int) -> bytes:
    encoder = json.JSONEncoder(ensure_ascii=False, sort_keys=True, allow_nan=False,
                               separators=(",", ":"))
    output = bytearray()
    for part in encoder.iterencode(core.make_plan(manifest)):
        chunk = part.encode("utf-8", "strict")
        if len(output) + len(chunk) + 1 > limit:
            fail("plan_limit", "The complete reconstructed plan exceeds its byte budget.")
        output.extend(chunk)
    if len(output) + 1 > limit:
        fail("plan_limit", "The complete reconstructed plan exceeds its byte budget.")
    output.append(10)
    return bytes(output)


def preflight(manifest_source: bytes, plan: bytes, bindings_source: bytes,
              inputs: Sequence[InputBytes], registry: Sequence[AdapterRegistration], *,
              trusted_implementation_sha256: str,
              limits: ReceiverLimits = DEFAULT_LIMITS) -> PreparedReceiver:
    """Validate every binding and capture every byte before exposing a callable plan."""
    if type(limits) is not ReceiverLimits:
        raise TypeError("limits must be ReceiverLimits")
    trusted_identity = digest(trusted_implementation_sha256)
    manifest = core.load_manifest(manifest_source, core.Limits(
        max_manifest_bytes=limits.max_manifest_bytes, max_records=limits.max_fragments))
    if type(plan) is not bytes or len(plan) > limits.max_plan_bytes:
        fail("plan_limit", "A complete immutable plan within the byte budget is required.")
    if not hmac.compare_digest(_plan(manifest, limits.max_plan_bytes), plan):
        fail("plan_mismatch", "The entire supplied plan differs from the reconstructed plan.")
    data = keys(decode(bindings_source, limits.max_binding_bytes), {
        "schema", "receiver_implementation_sha256", "manifest_source_sha256", "manifest_canonical_sha256", "plan_sha256",
        "inputs", "fragments"})
    if data["schema"] != PROFILE:
        fail("schema", "Unsupported receiver binding profile.")
    if digest(data["receiver_implementation_sha256"]) != trusted_identity:
        fail("implementation_mismatch", "Expected receiver implementation differs from the separately trusted identity.")
    for name, expected in (("manifest_source_sha256", manifest.source_sha256),
                           ("manifest_canonical_sha256", manifest.canonical_sha256),
                           ("plan_sha256", sha256(plan))):
        if not hmac.compare_digest(digest(data[name]), expected):
            fail("binding_mismatch", "The manifest or complete plan identity differs.")
    trusted = registry_map(registry)
    declarations = data["inputs"]
    if type(declarations) is not list or len(declarations) > limits.max_inputs:
        fail("input_count", "The external input inventory is missing or oversized.")
    if type(inputs) not in (tuple, list) or len(inputs) != len(declarations):
        fail("input_inventory", "Captured bytes must match the exact declared inventory.")
    declared = {}
    declared_ids = []
    declared_total = 0
    for item in declarations:
        item = keys(item, {"input_id", "bytes", "sha256"})
        identity = identifier(item["input_id"])
        size = integer(item["bytes"], maximum=limits.max_input_file_bytes)
        declared_total += size
        if declared_total > limits.max_input_bytes:
            fail("input_limit", "External inputs exceed the aggregate byte budget.")
        declared_ids.append(identity)
        declared[identity] = (size, digest(item["sha256"]))
    if declared_ids != sorted(set(declared_ids)):
        fail("input_order", "Declared input IDs must be unique and sorted.")
    captured = {}
    captured_ids = []
    total = 0
    for item in inputs:
        if type(item) is not InputBytes or type(item.data) is not bytes:
            fail("input_type", "Every captured external input must contain immutable bytes.")
        identity = identifier(item.input_id)
        captured_ids.append(identity)
        total += len(item.data)
        if len(item.data) > limits.max_input_file_bytes or total > limits.max_input_bytes:
            fail("input_limit", "Captured input bytes exceed their resource budget.")
        if identity not in declared:
            fail("input_inventory", "An undeclared external input was supplied.")
        if (len(item.data), sha256(item.data)) != declared[identity]:
            fail("input_mismatch", "An external input differs from its complete byte binding.")
        captured[identity] = item.data
    if captured_ids != declared_ids:
        fail("input_order", "Captured inputs must follow the complete unique declared order.")
    bindings = data["fragments"]
    if type(bindings) is not list or len(bindings) != len(manifest.fragments):
        fail("fragment_inventory", "Exactly one binding per manifest fragment is required.")
    invocations = []
    adapters = []
    used = set()
    for sequence, (fragment, item) in enumerate(zip(manifest.fragments, bindings), 1):
        item = keys(item, {"sequence", "module_id", "target", "adapter_id",
                           "implementation_sha256", "inputs"})
        if (integer(item["sequence"], minimum=1) != sequence
                or item["module_id"] != fragment.module_id or item["target"] != fragment.target):
            fail("fragment_order", "Bindings must match the complete authored fragment order and target.")
        adapter = trusted.get(fragment.target)
        if (adapter is None or item["adapter_id"] != adapter.adapter_id
                or digest(item["implementation_sha256"]) != adapter.implementation_sha256):
            fail("adapter_binding", "An explicit trusted target/adapter/implementation binding is required.")
        references = item["inputs"]
        if type(references) is not list or len(references) != len(adapter.input_roles):
            fail("input_roles", "The adapter's complete ordered input-role contract is required.")
        bound = []
        local_ids = set()
        for role, reference in zip(adapter.input_roles, references):
            reference = keys(reference, {"role", "input_id"})
            identity = identifier(reference["input_id"])
            if (reference["role"] != role or identity not in captured or identity in local_ids):
                fail("input_roles", "Input roles are reordered, repeated or unsupported.")
            local_ids.add(identity)
            used.add(identity)
            bound.append(BoundInput(role, identity, captured[identity], declared[identity][1]))
        invocation_hash = sha256(INVOCATION_DOMAIN + encode(item))
        invocations.append((sequence, fragment.module_id, fragment.target, adapter.adapter_id,
                            adapter.implementation_sha256, tuple(bound), invocation_hash))
        adapters.append(adapter)
    if used != set(declared):
        fail("unused_input", "Every declared external input must have an explicit fragment binding.")
    canonical = encode(data)
    if len(canonical) > limits.max_binding_bytes:
        fail("binding_limit", "Canonical bindings exceed the byte budget.")
    identity = {"profile": PROFILE, "receiver_implementation_sha256": trusted_identity,
                "manifest_source_sha256": manifest.source_sha256,
                "manifest_canonical_sha256": manifest.canonical_sha256, "plan_sha256": sha256(plan),
                "binding_source_sha256": sha256(bindings_source), "binding_canonical_sha256": sha256(canonical),
                "limits": {field.name: getattr(limits, field.name) for field in fields(limits)}}
    context_hash = sha256(CONTEXT_DOMAIN + encode(identity))
    calls = tuple(Invocation(*item[:-1], context_hash,
                             sha256(INVOCATION_DOMAIN + bytes.fromhex(context_hash)
                                    + bytes.fromhex(item[-1]))) for item in invocations)
    result = object.__new__(PreparedReceiver)
    for name, value in {"manifest": manifest, "manifest_source": manifest_source, "plan": plan,
                        "bindings_source": bindings_source, "bindings_canonical": canonical,
                        "context_sha256": context_hash,
                        "receiver_implementation_sha256": trusted_identity,
                        "invocations": calls, "adapters": tuple(adapters), "limits": limits}.items():
        object.__setattr__(result, name, value)
    return result


def capture_file(path: os.PathLike[str] | str, limit: int) -> bytes:
    """Capture a bounded regular file; final symlinks/FIFOs are never followed.

    Ancestors and the running host are trusted. This is not OS confinement.
    The byte snapshot, rather than a later path lookup, is used by preflight.
    """
    if os.name != "posix" or not all(hasattr(os, name) for name in ("O_NOFOLLOW", "O_NONBLOCK")):
        fail("platform", "This file-capture profile requires supported POSIX file flags.")
    integer(limit, minimum=0, maximum=64 * 1024 * 1024)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            fail("file_limit", "Input must be a bounded regular file.")
        chunks = []
        size = 0
        while True:
            chunk = os.read(fd, min(1024 * 1024, limit + 1 - size))
            if not chunk:
                return b"".join(chunks)
            size += len(chunk)
            if size > limit:
                fail("file_limit", "Input grew beyond its byte budget during capture.")
            chunks.append(chunk)
    finally:
        os.close(fd)
