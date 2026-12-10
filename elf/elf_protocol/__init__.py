"""ELF v0.1.0 validation and planning, without executing directives.

ELF-STRICT-1 is a local conformance profile, not an amendment to the draft
protocol. It defines the otherwise unspecified input types and resource bounds,
rejects unknown fields, and accepts only the owner-defined CRYSTALLINE status.
ELF-C14N-1 canonicalizes this string-only record subset; it is not a general
RFC 8785 implementation. Owner decisions in notes remain unchanged data.
"""

from .core import (
    CANONICALIZATION,
    CANONICAL_DOMAIN,
    DEFAULT_LIMITS,
    MAX_PLAN_BYTES,
    PLAN_SCHEMA,
    PROFILE,
    PROTOCOL_VERSION,
    SCHEMA,
    ELFError,
    Fragment,
    Limits,
    Manifest,
    load_manifest,
    make_plan,
    plan_bytes,
    verify_plan,
)

__all__ = [
    "CANONICALIZATION", "CANONICAL_DOMAIN", "DEFAULT_LIMITS", "MAX_PLAN_BYTES",
    "PLAN_SCHEMA", "PROFILE", "PROTOCOL_VERSION", "SCHEMA", "ELFError",
    "Fragment", "Limits", "Manifest", "load_manifest", "make_plan",
    "plan_bytes", "verify_plan",
]
