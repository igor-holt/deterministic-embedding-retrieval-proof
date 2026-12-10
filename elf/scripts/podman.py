#!/usr/bin/env python3
"""Build, plan and verify fixed ELF targets with local rootless Podman.

This adapter never evaluates source prose or fetches an image. Receiver routes
capture and admit complete bounded input bytes before an engine probe; the
unchanged container CLI repeats preflight. Dry runs acquire no journal locks,
write no state and invoke no engine.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys


REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPOSITORY_ROOT))

from elf_protocol import receiver as receiver
from elf_protocol import receiver_identity
from elf_protocol import receiver_journal
from elf_protocol import notion_receiver
from elf_protocol.receiver_adapters import offline_registry

CONTAINER_MANIFEST = "/input/manifest.jsonl"
CONTAINER_JOURNAL = "/journal-parent/session"
CONTAINER_ANCHOR = "/anchor-parent/committed.json"
RECEIVER_MEMORY_MIN_MIB = 256
RECEIVER_MEMORY_MAX_MIB = 2048
MOUNTINFO_LIMIT = 1024 * 1024
MOUNTINFO_MAX_MOUNTS = 16_384
RECEIVER_SCRIPTS = {"artifact": "/opt/elf/scripts/elf_receiver.py",
                    "notion": "/opt/elf/scripts/elf_notion_receiver.py"}
STATE_OPERATIONS = frozenset(("create", "inspect", "resume", "reconcile"))
RECEIVER_OPERATIONS = frozenset(("identity", "bind", "result", "preflight",
                                 *STATE_OPERATIONS))
LOCAL_IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}\Z", re.ASCII)
PINNED_IMAGE = re.compile(
    r"(?P<registry>[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?(?::[0-9]{1,5})?)/"
    r"[a-z0-9]+(?:[._-][a-z0-9]+)*(?:/[a-z0-9]+(?:[._-][a-z0-9]+)*)*"
    r"@sha256:[0-9a-f]{64}\Z",
    re.ASCII,
)
SAFE_ENVIRONMENT_KEYS = (
    "PATH", "HOME", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
    "XDG_CACHE_HOME", "LANG", "LC_ALL", "TMPDIR",
)


class RunnerError(Exception):
    """A fail-closed input or engine precondition failure."""


class Parser(argparse.ArgumentParser):
    def error(self, _message):
        raise RunnerError("invalid arguments; use --help for the explicit runner contract")


def require_pinned_image(value: str, *, allow_local_id: bool) -> str:
    """Accept a full registry digest, or an explicit local image ID for run."""
    if allow_local_id and LOCAL_IMAGE_ID.fullmatch(value):
        return value
    match = PINNED_IMAGE.fullmatch(value)
    if match:
        registry = match.group("registry")
        if "." in registry or ":" in registry or registry == "localhost":
            return value
    accepted = "a fully qualified registry/path@sha256:<64 lowercase hex>"
    if allow_local_id:
        accepted += " or sha256:<64 lowercase hex> local image ID"
    raise RunnerError(f"image must be {accepted}; mutable tags are refused")


def require_manifest_path(value: str) -> Path:
    """Resolve a single regular file without rewriting its permissions/content."""
    if any(ord(char) < 32 or ord(char) == 127 or char in ',:"\\' for char in value):
        raise RunnerError("manifest path contains an unsupported mount delimiter or control character")
    candidate = Path(value).expanduser()
    try:
        if not stat.S_ISREG(candidate.lstat().st_mode):
            raise RunnerError("manifest must be a regular file, not a directory, symlink, device, or pipe")
        resolved = candidate.resolve(strict=True)
        if any(ord(char) < 32 or ord(char) == 127 or char in ',:"\\' for char in str(resolved)):
            raise RunnerError("resolved manifest path contains an unsupported mount delimiter or control character")
        if not stat.S_ISREG(resolved.stat().st_mode):
            raise RunnerError("resolved manifest must be a regular file")
    except OSError as error:
        raise RunnerError(f"cannot read manifest path: {error}") from error
    return resolved


def build_command(base_image: str) -> list[str]:
    base_image = require_pinned_image(base_image, allow_local_id=False)
    if not (REPOSITORY_ROOT / "Containerfile").is_file():
        raise RunnerError("repository Containerfile is missing")
    if not (REPOSITORY_ROOT / "elf_protocol").is_dir():
        raise RunnerError("repository elf_protocol package is missing")
    for name in ("scripts/elf_receiver.py", "scripts/elf_notion_receiver.py"):
        path = REPOSITORY_ROOT / name
        if path.is_symlink() or not path.is_file():
            raise RunnerError("a required installed receiver CLI is missing or is a symlink")
    return [
        "podman", "--remote=false", "--default-mounts-file=/dev/null",
        "build", "--pull=never", "--network=none",
        "--http-proxy=false", "--build-arg", f"ELF_PYTHON_IMAGE={base_image}",
        "--file", str(REPOSITORY_ROOT / "Containerfile"), str(REPOSITORY_ROOT),
    ]


def plan_command(image: str, manifest: str) -> list[str]:
    image = require_pinned_image(image, allow_local_id=True)
    manifest_path = require_manifest_path(manifest)
    return _run_prefix(256) + [
        "--mount", f"type=bind,src={manifest_path},dst={CONTAINER_MANIFEST},ro=true",
        image, "-m", "elf_protocol", "plan", CONTAINER_MANIFEST,
    ]


def _run_prefix(memory_mib: int) -> list[str]:
    return [
        "podman", "--remote=false", "--default-mounts-file=/dev/null",
        "run", "--rm", "--pull=never", "--restart=no", "--log-driver=none", "--no-healthcheck",
        "--network=none", "--http-proxy=false", "--read-only",
        "--read-only-tmpfs=false", "--image-volume=ignore", "--cap-drop=ALL",
        "--security-opt=no-new-privileges", "--pids-limit=64",
        f"--memory={memory_mib}m", "--cpus=1", "--user=65532:65532",
        "--userns=keep-id:uid=65532,gid=65532", "--ipc=none",
        "--pid=private", "--uts=private", "--workdir=/opt/elf", "--unsetenv-all",
        "--env=PATH=/usr/local/bin:/usr/bin:/bin",
        "--env=PYTHONDONTWRITEBYTECODE=1", "--env=PYTHONUNBUFFERED=1",
        "--env=PYTHONHASHSEED=0", "--entrypoint=python3",
    ]


@dataclass(frozen=True, slots=True)
class MountedFile:
    path: Path
    destination: str
    data: bytes
    identity: tuple[int, int]


def _safe_path(value: str) -> Path:
    """Require stable real ancestors; this is admission, not host confinement."""
    if (type(value) is not str or not value.strip()
            or any(ord(c) < 32 or ord(c) == 127 or c in ',:"\\' for c in value)):
        raise RunnerError("an explicit path without mount delimiters or control characters is required")
    try:
        expanded = Path(value).expanduser()
        if ".." in expanded.parts:
            raise RunnerError("parent traversal is unsupported in receiver mount paths")
        path = Path(os.path.abspath(expanded))
        for entry in (path, *path.parents):
            if stat.S_ISLNK(entry.lstat().st_mode):
                raise RunnerError("receiver mount paths and their ancestors must not be symlinks")
        resolved = path.resolve(strict=True)
        if any(ord(c) < 32 or ord(c) == 127 or c in ',:"\\' for c in str(resolved)):
            raise RunnerError("resolved receiver mount path contains unsupported characters")
        return resolved
    except (OSError, RuntimeError, ValueError) as error:
        raise RunnerError("a required receiver mount path is unavailable") from error


def _capture(value: str, destination: str, limit: int) -> MountedFile:
    path = _safe_path(value)
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > limit:
        raise RunnerError("receiver inputs require bounded regular files without hard links")
    if limit <= 64 * 1024 * 1024:
        raw = receiver.capture_file(path, limit)
    else:
        # The existing capture helper intentionally caps arguments at 64 MiB;
        # journal admission retains its independent 96 MiB ceiling.
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
                raise RunnerError("existing journal exceeds its regular-file admission bound")
            chunks, size = [], 0
            while True:
                chunk = os.read(fd, min(1024 * 1024, limit + 1 - size))
                if not chunk:
                    break
                size += len(chunk)
                if size > limit:
                    raise RunnerError("existing journal grew beyond its admission bound")
                chunks.append(chunk)
            raw = b"".join(chunks)
        finally:
            os.close(fd)
    after = path.lstat()
    fields = ("st_dev", "st_ino", "st_size", "st_mode", "st_nlink", "st_mtime_ns", "st_ctime_ns")
    if any(getattr(before, name) != getattr(after, name) for name in fields) or len(raw) != after.st_size:
        raise RunnerError("receiver input changed during immutable capture")
    return MountedFile(path, destination, raw, (after.st_dev, after.st_ino))


def _private_directory(value: str) -> Path:
    path = _safe_path(value)
    info = path.stat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise RunnerError("state parents require existing caller-owned mode-0700 directories")
    if path == Path(path.anchor) or path == Path.home().resolve():
        raise RunnerError("a root or home directory cannot be exposed as receiver state")
    return path


def _contains(parent: Path, candidate: Path) -> bool:
    """Also catch ancestor aliases exposed through another bind-mount path."""
    parent_info = parent.stat()
    identity = (parent_info.st_dev, parent_info.st_ino)
    for path in (candidate, *candidate.parents):
        info = path.stat()
        if (info.st_dev, info.st_ino) == identity:
            return True
    return False


def _unique_files(files: list[MountedFile]) -> None:
    if len({item.identity for item in files}) != len(files):
        raise RunnerError("receiver inputs and state must not alias the same file")


def _mountinfo() -> bytes:
    # This fixed kernel interface is read-only; it is not a supplied bind path.
    try:
        with open("/proc/self/mountinfo", "rb") as stream:
            return stream.read(MOUNTINFO_LIMIT + 1)
    except OSError as error:
        raise RunnerError("the bounded local Linux mount inventory is unavailable") from error


def _no_submounts(parents: tuple[Path, ...]) -> None:
    """A nonrecursive bind must expose the same state files admitted on host."""
    raw = _mountinfo()
    if not raw or len(raw) > MOUNTINFO_LIMIT or not raw.endswith(b"\n"):
        raise RunnerError("the local mount inventory is empty, incomplete or exceeds its bound")
    lines = raw[:-1].split(b"\n")
    if len(lines) > MOUNTINFO_MAX_MOUNTS:
        raise RunnerError("the local mount inventory exceeds its entry bound")
    for line in lines:
        fields = line.split(b" ")
        if (len(fields) < 10 or not all(fields) or b"-" not in fields[6:]
                or re.fullmatch(rb"[0-9]{1,20}", fields[0]) is None
                or re.fullmatch(rb"[0-9]{1,20}", fields[1]) is None
                or re.fullmatch(rb"[0-9]{1,20}:[0-9]{1,20}", fields[2]) is None
                or not fields[3].startswith(b"/") or not fields[4].startswith(b"/")):
            raise RunnerError("the local mount inventory cannot be interpreted safely")
        separator = fields.index(b"-", 6)
        if separator + 4 != len(fields):
            raise RunnerError("the local mount inventory has an unsupported record shape")
        token = fields[4]
        if b"\\" in re.sub(rb"\\(?:040|011|012|134)", b"", token):
            raise RunnerError("the local mount inventory has an unsupported path escape")
        point = Path(os.fsdecode(re.sub(rb"\\([0-7]{3})", lambda m: bytes([int(m[1], 8)]), token)))
        if any(point != parent and point.is_relative_to(parent) for parent in parents):
            raise RunnerError("state parents must not contain nested mounts; no unmount or repair is automatic")


def _state_mounts(operation: str, journal_parent: str, anchor_parent: str,
                  inputs: list[MountedFile]) -> list[str]:
    journal = _private_directory(journal_parent)
    anchor = _private_directory(anchor_parent)
    source = REPOSITORY_ROOT.parent
    if (_contains(journal, anchor) or _contains(anchor, journal)
            or any(_contains(parent, source) or _contains(source, parent)
                   for parent in (journal, anchor))):
        raise RunnerError("state parents must be disjoint and outside the source repository")
    if any(_contains(parent, item.path) for parent in (journal, anchor) for item in inputs):
        raise RunnerError("a writable state parent would expose a receiver input")
    _no_submounts((journal, anchor))
    if operation == "create":
        if any(journal.iterdir()) or any(anchor.iterdir()):
            raise RunnerError("create requires two empty dedicated state parents; existing state is preserved")
    else:
        if ({p.name for p in journal.iterdir()} != {"session"}
                or {p.name for p in anchor.iterdir()} != {"committed.json", "committed.json.lock"}):
            raise RunnerError("existing state inventory is incomplete or contains unsupported files; no repair is automatic")
        session = _private_directory(str(journal / "session"))
        if os.path.ismount(session) or {p.name for p in session.iterdir()} != {"journal.jsonl", "writer.lock"}:
            raise RunnerError("journal child must be an ordinary dedicated directory with its exact state inventory")
        state = []
        for path, limit in ((session / "journal.jsonl", receiver_journal.DEFAULT_LIMITS.max_journal_bytes),
                            (session / "writer.lock", 256),
                            (anchor / "committed.json", receiver_journal.ANCHOR_LIMIT),
                            (anchor / "committed.json.lock", 256)):
            item = _capture(str(path), "", limit)
            info = path.stat()
            if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o600 or not item.data:
                raise RunnerError("existing state requires nonempty caller-owned mode-0600 regular files")
            state.append(item)
        _unique_files([*inputs, *state])
    return ["--mount", f"type=bind,src={journal},dst=/journal-parent,ro=false,bind-nonrecursive,bind-propagation=rprivate",
            "--mount", f"type=bind,src={anchor},dst=/anchor-parent,ro=false,bind-nonrecursive,bind-propagation=rprivate"]


def _artifact_binding(manifest: bytes, plan: bytes, inputs: tuple[receiver.InputBytes, ...],
                      assignments: list[str], registry, trusted: str) -> bytes:
    parsed = receiver.core.load_manifest(manifest)
    if len(assignments) != len(parsed.fragments):
        raise RunnerError("artifact bind requires one explicit ordered fragment assignment per fragment")
    adapter = registry[0]
    rows = []
    for sequence, (fragment, argument) in enumerate(zip(parsed.fragments, assignments), 1):
        module, separator, references = argument.partition("=")
        ids = references.split(",")
        if separator != "=" or module != fragment.module_id or len(ids) != 2 or fragment.target != adapter.target:
            raise RunnerError("artifact fragment assignments must match the complete fixed target and authored order")
        rows.append({"sequence": sequence, "module_id": module, "target": adapter.target,
                     "adapter_id": adapter.adapter_id, "implementation_sha256": adapter.implementation_sha256,
                     "inputs": [{"role": role, "input_id": receiver.identifier(name)}
                                for role, name in zip(adapter.input_roles, ids)]})
    raw = receiver.encode({"schema": receiver.PROFILE, "receiver_implementation_sha256": trusted,
        "manifest_source_sha256": parsed.source_sha256, "manifest_canonical_sha256": parsed.canonical_sha256,
        "plan_sha256": receiver.sha256(plan), "inputs": [{"input_id": item.input_id,
        "bytes": len(item.data), "sha256": receiver.sha256(item.data)} for item in inputs], "fragments": rows})
    return receiver.preflight(manifest, plan, raw, inputs, registry,
        trusted_implementation_sha256=trusted).bindings_source


def receiver_command(image: str, profile: str, operation: str, memory_mib: int, **options) -> list[str]:
    """Admit a fixed operation without acquiring journal locks or writing state."""
    if sys.platform != "linux":
        raise RunnerError("the receiver Podman profile requires a local Linux host")
    image = require_pinned_image(image, allow_local_id=True)
    if profile not in RECEIVER_SCRIPTS or operation not in RECEIVER_OPERATIONS or (profile == "artifact" and operation == "result"):
        raise RunnerError("unsupported fixed receiver profile or operation")
    if type(memory_mib) is not int or not RECEIVER_MEMORY_MIN_MIB <= memory_mib <= RECEIVER_MEMORY_MAX_MIB:
        raise RunnerError("receiver memory requires an explicit integer from 256 to 2048 MiB; capacity is not certified")
    names = {"manifest", "plan", "bindings", "snapshot", "inputs", "fragments",
             "journal_parent", "anchor_parent", "sequence", "intent_sha256", "resolution", "evidence"}
    if set(options) - names:
        raise RunnerError("unsupported receiver argument")
    provided = {key for key, value in options.items() if value is not None}
    required = set() if operation == "identity" else {"manifest", "plan"}
    if operation != "identity":
        required.add("snapshot" if profile == "notion" else "inputs")
        if operation != "bind":
            required.add("bindings")
        elif profile == "artifact":
            required.add("fragments")
    if operation in STATE_OPERATIONS:
        required |= {"journal_parent", "anchor_parent"}
    if operation in ("result", "reconcile"):
        required.add("sequence")
    if operation == "reconcile":
        required |= {"intent_sha256", "resolution", "evidence"}
    if provided != required:
        raise RunnerError("receiver arguments must exactly match the selected profile and operation")
    if operation == "identity":
        return _run_prefix(memory_mib) + [image, RECEIVER_SCRIPTS[profile], operation]
    files = []
    def capture(name, destination, limit):
        item = _capture(options[name], destination, limit)
        files.append(item)
        return item.data
    limits = receiver.DEFAULT_LIMITS
    manifest = capture("manifest", CONTAINER_MANIFEST, limits.max_manifest_bytes)
    plan = capture("plan", "/input/plan.json", limits.max_plan_bytes)
    cli = [RECEIVER_SCRIPTS[profile], operation]
    external = []
    if profile == "notion":
        snapshot = capture("snapshot", "/input/snapshot.json", limits.max_input_file_bytes)
        cli.append("/input/snapshot.json")
    else:
        arguments = options["inputs"]
        if type(arguments) is not list or not 1 <= len(arguments) <= limits.max_inputs:
            raise RunnerError("artifact inputs require a bounded explicit ordered list")
        total = 0
        for sequence, argument in enumerate(arguments, 1):
            if type(argument) is not str:
                raise RunnerError("artifact inputs require INPUT_ID=PATH strings")
            name, separator, path = argument.partition("=")
            if separator != "=" or not path:
                raise RunnerError("each artifact input requires an explicit INPUT_ID=PATH")
            receiver.identifier(name)
            item = _capture(path, f"/input/external/{sequence:05d}.bin",
                            min(limits.max_input_file_bytes, limits.max_input_bytes - total))
            files.append(item)
            total += len(item.data)
            external.append(receiver.InputBytes(name, item.data))
        ids = [item.input_id for item in external]
        if ids != sorted(set(ids)):
            raise RunnerError("artifact input IDs must be unique and explicitly sorted")
    cli += [CONTAINER_MANIFEST, "/input/plan.json"]
    bindings = None
    if operation != "bind":
        bindings = capture("bindings", "/input/bindings.json", limits.max_binding_bytes)
        cli.append("/input/bindings.json")
    trusted = receiver_identity.installed_implementation_identity()
    if profile == "notion":
        trust = {"trusted_receiver_implementation_sha256": trusted,
                 "trusted_adapter_implementation_sha256": notion_receiver.installed_implementation_identity()}
        if operation == "bind":
            notion_receiver.bind_snapshot(snapshot, manifest, plan, **trust)
        else:
            prepared = notion_receiver.prepare_snapshot(snapshot, manifest, plan, bindings, **trust)
    else:
        registry = offline_registry()
        if operation == "bind":
            assignments = options["fragments"]
            if type(assignments) is not list or any(type(value) is not str for value in assignments):
                raise RunnerError("explicit artifact fragment assignments are required")
            bindings = _artifact_binding(manifest, plan, tuple(external), assignments, registry, trusted)
            for assignment in assignments:
                cli += ["--fragment", assignment]
        prepared = receiver.preflight(manifest, plan, bindings, tuple(external), registry,
                                      trusted_implementation_sha256=trusted)
        for sequence, item in enumerate(external, 1):
            cli += ["--input", f"{item.input_id}=/input/external/{sequence:05d}.bin"]
    if operation in ("result", "reconcile"):
        sequence = receiver.positive_decimal_token(options["sequence"])
        if profile == "notion":
            expected = prepared.expected_result(sequence)
        else:
            receiver.integer(sequence, minimum=1, maximum=len(prepared.invocations))
            expected = prepared.adapters[sequence - 1].callback(prepared.invocations[sequence - 1])
        cli += ["--sequence", str(sequence)]
    if operation == "reconcile":
        intent = receiver.digest(options["intent_sha256"])
        resolution = capture("resolution", "/input/resolution.json", receiver.RESULT_LIMIT)
        evidence = capture("evidence", "/input/evidence.bin", receiver_journal.EVIDENCE_LIMIT)
        result = receiver.result_from_record(receiver.decode(resolution, receiver.RESULT_LIMIT))
        if not evidence or receiver.encode(result.as_record()) != receiver.encode(expected.as_record()):
            raise RunnerError("reconciliation requires nonempty evidence and the exact recomputed fixed-target result")
        cli += ["--intent-sha256", intent, "--resolution", "/input/resolution.json",
                "--evidence", "/input/evidence.bin"]
    _unique_files(files)
    command = _run_prefix(memory_mib)
    for item in files:
        command += ["--mount", f"type=bind,src={item.path},dst={item.destination},ro=true,bind-nonrecursive,bind-propagation=rprivate"]
    if operation in STATE_OPERATIONS:
        command += _state_mounts(operation, options["journal_parent"], options["anchor_parent"], files)
        cli += ["--journal", CONTAINER_JOURNAL, "--anchor", CONTAINER_ANCHOR]
    return command + [image, *cli]


_PROBE_NUMBER = object()


def _probe_number(_token: str) -> object:
    """Ignore unrelated numeric magnitudes without creating a capability flag."""
    return _PROBE_NUMBER


def _probe_nonstandard_constant(_token: str) -> None:
    raise ValueError("Podman info must use standard JSON numeric syntax")


def rootless_podman(environment: dict[str, str]) -> str:
    executable = shutil.which("podman", path=environment.get("PATH"))
    if executable is None:
        raise RunnerError("Podman is not installed or is absent from PATH; no operation was executed")
    if not hasattr(os, "geteuid") or os.geteuid() == 0:
        raise RunnerError("execution requires a non-root local POSIX user and rootless Podman")
    try:
        probe = subprocess.run(
            [executable, "--remote=false", "info", "--format=json"],
            check=False, capture_output=True, text=True, timeout=15,
            env=environment,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RunnerError(f"could not inspect local rootless Podman: {error}") from error
    if probe.returncode != 0:
        raise RunnerError("Podman info failed; local rootless execution could not be confirmed")
    try:
        # Only the selected literal booleans authorize execution. Native info
        # may contain unrelated numbers; their conversion is neither needed
        # nor allowed to depend on the interpreter's global decimal-digit cap.
        details = json.loads(probe.stdout, parse_int=_probe_number,
                             parse_float=_probe_number,
                             parse_constant=_probe_nonstandard_constant)
        host = details["host"]
        is_rootless = host["security"]["rootless"] is True
        is_local = host["serviceIsRemote"] is False
    except (ValueError, KeyError, TypeError) as error:
        raise RunnerError("Podman info did not supply verifiable rootless/local flags") from error
    if not is_rootless or not is_local:
        raise RunnerError("execution requires local rootless Podman; rootful and remote engines are refused")
    return executable


def main(argv: list[str] | None = None) -> int:
    parser = Parser(description=__doc__, allow_abbrev=False)
    subparsers = parser.add_subparsers(dest="action", required=True, parser_class=Parser)
    build = subparsers.add_parser("build", help="build from an already staged base image")
    build.add_argument("--base-image", required=True)
    build.add_argument("--dry-run", action="store_true", help="print argv; do not invoke Podman")
    plan = subparsers.add_parser("plan", help="plan one read-only manifest with no network")
    plan.add_argument("--image", required=True)
    plan.add_argument("--manifest", required=True)
    plan.add_argument("--dry-run", action="store_true", help="print argv; do not invoke Podman")
    fixed = subparsers.add_parser("receiver", allow_abbrev=False, help="admit one fixed artifact or Notion verification context")
    fixed.add_argument("--image", required=True)
    fixed.add_argument("--profile", choices=sorted(RECEIVER_SCRIPTS), required=True)
    fixed.add_argument("--operation", choices=sorted(RECEIVER_OPERATIONS), required=True)
    fixed.add_argument("--memory-mib", required=True, help="explicit bounded receiver budget: 256 through 2048 MiB")
    for name in ("manifest", "plan", "bindings", "snapshot", "journal-parent", "anchor-parent",
                 "sequence", "intent-sha256", "resolution", "evidence"):
        fixed.add_argument("--" + name)
    fixed.add_argument("--input", dest="inputs", action="append", metavar="INPUT_ID=PATH")
    fixed.add_argument("--fragment", dest="fragments", action="append", metavar="MODULE_ID=EXPECTED_INPUT_ID,ARTIFACT_INPUT_ID")
    fixed.add_argument("--dry-run", action="store_true", help="admit host bytes and print argv; acquire no locks, write no state and invoke no engine")
    try:
        args = parser.parse_args(argv)
        if args.action == "receiver":
            if re.fullmatch(r"[1-9][0-9]{2,3}", args.memory_mib, re.ASCII) is None:
                raise RunnerError("receiver memory must be an explicit bounded ASCII decimal MiB value")
            values = vars(args)
            options = {name: values[name] for name in ("manifest", "plan", "bindings", "snapshot", "inputs", "fragments",
                "journal_parent", "anchor_parent", "sequence", "intent_sha256", "resolution", "evidence")}
            command = receiver_command(args.image, args.profile, args.operation, int(args.memory_mib), **options)
        else:
            command = build_command(args.base_image) if args.action == "build" else plan_command(args.image, args.manifest)
        if args.dry_run:
            print(json.dumps({"argv": command, "dry_run": True, "rootless_checked": False}, ensure_ascii=True, sort_keys=True))
            return 0
        environment = {key: os.environ[key] for key in SAFE_ENVIRONMENT_KEYS if key in os.environ}
        command[0] = rootless_podman(environment)
        return subprocess.run(command, check=False, env=environment).returncode
    except receiver.core.ELFError:
        print("ELF Podman error: complete fixed receiver input admission failed", file=sys.stderr)
        return 2
    except (RunnerError, OSError) as error:
        print(f"ELF Podman error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
