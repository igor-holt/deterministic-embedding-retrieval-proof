"""Read-only CLI for ELF-STRICT-1. No command executes a directive."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from .core import (
    CANONICALIZATION, DEFAULT_LIMITS, MAX_PLAN_BYTES, PROFILE, SCHEMA,
    ELFError, load_manifest, plan_bytes, verify_plan,
)


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        # Avoid including user-controlled paths or argument contents in errors.
        raise ELFError("arguments", "Invalid CLI arguments; use --help for usage.")


def _read(path: str, limit: int, kind: str) -> bytes:
    if path == "-":
        raw = sys.stdin.buffer.read(limit + 1)
    else:
        with open(path, "rb") as stream:
            raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ELFError(f"{kind}_too_large", f"The {kind} exceeds its input byte limit.")
    return raw


def _encode(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    try:
        parser = _ArgumentParser(
            prog="python -m elf_protocol",
            description="Validate and plan ELF manifests without executing directives.",
        )
        subparsers = parser.add_subparsers(dest="command", required=True,
                                         parser_class=_ArgumentParser)
        for command in ("validate", "canonicalize", "plan"):
            command_parser = subparsers.add_parser(command)
            command_parser.add_argument("manifest", help="UTF-8 JSONL path, or - for stdin")
        verify_parser = subparsers.add_parser("verify")
        verify_parser.add_argument("manifest", help="UTF-8 JSONL path, or - for stdin")
        verify_parser.add_argument("plan", help="ELF-PLAN-1 path, or - for stdin")
        args = parser.parse_args(argv)
        if args.command == "verify" and args.manifest == "-" and args.plan == "-":
            raise ELFError("arguments", "Only one input may use standard input.")
        manifest = load_manifest(_read(args.manifest, DEFAULT_LIMITS.max_manifest_bytes,
                                       "manifest"))
        if args.command == "canonicalize":
            output = manifest.canonical_bytes
        elif args.command == "plan":
            output = plan_bytes(manifest)
        else:
            result: dict[str, object] = {
                "ok": True,
                "schema": SCHEMA,
                "validation_profile": PROFILE,
                "canonicalization": CANONICALIZATION,
                "fragment_count": len(manifest.fragments),
                "source_sha256": manifest.source_sha256,
                "canonical_sha256": manifest.canonical_sha256,
            }
            if args.command == "verify":
                verify_plan(manifest, _read(args.plan, MAX_PLAN_BYTES, "plan"))
                result["plan_verified"] = True
            output = _encode(result)
        sys.stdout.buffer.write(output)
        sys.stdout.buffer.flush()
        return 0
    except ELFError as exc:
        sys.stderr.buffer.write(_encode({"ok": False, "error": exc.as_dict()}))
        return 2
    except OSError:
        # I/O diagnostics do not disclose arbitrary local path names or OS text.
        sys.stderr.buffer.write(_encode({
            "ok": False,
            "error": {"code": "io_error", "message": "Unable to read input or write output."},
        }))
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
