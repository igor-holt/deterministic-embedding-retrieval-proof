"""One statically registered offline adapter; no source-prose execution."""
from pathlib import Path

from .receiver import (AdapterRegistration, AdapterResult, Invocation, capture_file,
                       sha256)

TARGET = "ELF Offline Artifact Verifier"
ADAPTER_ID = "artifact_bytes_v1"
INPUT_ROLES = ("expected", "artifact")


def verify_artifact_bytes(invocation: Invocation) -> AdapterResult:
    expected, artifact = invocation.inputs
    equal = expected.data == artifact.data
    return AdapterResult("done" if equal else "blocked",
                         "artifact_bytes_equal" if equal else "artifact_bytes_differ", (
        ("artifact_bytes", str(len(artifact.data))),
        ("artifact_sha256", artifact.sha256),
        ("expected_bytes", str(len(expected.data))),
        ("expected_sha256", expected.sha256),
    ))


def offline_registry() -> tuple[AdapterRegistration, ...]:
    """Operator-selected installed source identity; not callback authentication."""
    implementation = sha256(capture_file(Path(__file__), 1024 * 1024))
    return (AdapterRegistration(TARGET, ADAPTER_ID, implementation, INPUT_ROLES,
                                verify_artifact_bytes),)
