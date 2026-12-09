#!/usr/bin/env python3
"""Build and plan ELF manifests with explicitly local, rootless Podman.

This adapter never evaluates manifest directives or fetches an image. It is
outside the network-free protocol core. Dry runs inspect arguments only.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys


REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
CONTAINER_MANIFEST = "/input/manifest.jsonl"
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
    return [
        "podman", "--remote=false", "--default-mounts-file=/dev/null",
        "build", "--pull=never", "--network=none",
        "--http-proxy=false", "--build-arg", f"ELF_PYTHON_IMAGE={base_image}",
        "--file", str(REPOSITORY_ROOT / "Containerfile"), str(REPOSITORY_ROOT),
    ]


def plan_command(image: str, manifest: str) -> list[str]:
    image = require_pinned_image(image, allow_local_id=True)
    manifest_path = require_manifest_path(manifest)
    return [
        "podman", "--remote=false", "--default-mounts-file=/dev/null",
        "run", "--rm", "--pull=never",
        "--network=none", "--http-proxy=false", "--read-only",
        "--read-only-tmpfs=false", "--image-volume=ignore", "--cap-drop=ALL",
        "--security-opt=no-new-privileges", "--pids-limit=64",
        "--memory=256m", "--cpus=1", "--user=65532:65532",
        "--userns=keep-id:uid=65532,gid=65532", "--ipc=none",
        "--pid=private", "--uts=private", "--workdir=/opt/elf", "--unsetenv-all",
        "--env=PATH=/usr/local/bin:/usr/bin:/bin",
        "--env=PYTHONDONTWRITEBYTECODE=1", "--env=PYTHONUNBUFFERED=1",
        "--env=PYTHONHASHSEED=0", "--entrypoint=python3",
        "--mount", f"type=bind,src={manifest_path},dst={CONTAINER_MANIFEST},ro=true",
        image, "-m", "elf_protocol", "plan", CONTAINER_MANIFEST,
    ]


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
        details = json.loads(probe.stdout)
        host = details["host"]
        is_rootless = host["security"]["rootless"] is True
        is_local = host["serviceIsRemote"] is False
    except (json.JSONDecodeError, KeyError, TypeError) as error:
        raise RunnerError("Podman info did not supply verifiable rootless/local flags") from error
    if not is_rootless or not is_local:
        raise RunnerError("execution requires local rootless Podman; rootful and remote engines are refused")
    return executable


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="action", required=True)
    build = subparsers.add_parser("build", help="build from an already staged base image")
    build.add_argument("--base-image", required=True)
    build.add_argument("--dry-run", action="store_true", help="print argv; do not invoke Podman")
    plan = subparsers.add_parser("plan", help="plan one read-only manifest with no network")
    plan.add_argument("--image", required=True)
    plan.add_argument("--manifest", required=True)
    plan.add_argument("--dry-run", action="store_true", help="print argv; do not invoke Podman")
    args = parser.parse_args(argv)
    try:
        command = build_command(args.base_image) if args.action == "build" else plan_command(args.image, args.manifest)
        if args.dry_run:
            print(json.dumps({"argv": command, "dry_run": True, "rootless_checked": False}, ensure_ascii=True, sort_keys=True))
            return 0
        environment = {key: os.environ[key] for key in SAFE_ENVIRONMENT_KEYS if key in os.environ}
        command[0] = rootless_podman(environment)
        return subprocess.run(command, check=False, env=environment).returncode
    except (RunnerError, OSError) as error:
        print(f"ELF Podman error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
