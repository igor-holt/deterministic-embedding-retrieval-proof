#!/usr/bin/env python3
"""Verify fixed ELF conformance artifacts; never regenerate expected values."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from elf_protocol import load_manifest, plan_bytes, verify_plan  # noqa: E402


def main() -> int:
    expected_dir = ROOT / "tests" / "golden"
    source = (ROOT / "examples" / "conformance.jsonl").read_bytes()
    manifest = load_manifest(source)
    expected_canonical = (expected_dir / "conformance.canonical.jsonl").read_bytes()
    expected_plan = (expected_dir / "conformance.plan.json").read_bytes()
    hashes = json.loads((expected_dir / "conformance.hashes.json").read_text(encoding="utf-8"))
    observed = {
        "source_sha256": hashlib.sha256(source).hexdigest(),
        "canonical_sha256": hashlib.sha256(b"ELF-C14N-1\x00" + expected_canonical).hexdigest(),
        "plan_sha256": hashlib.sha256(expected_plan).hexdigest(),
        "module_order": [fragment.module_id for fragment in manifest.fragments],
    }
    if observed != hashes or manifest.canonical_bytes != expected_canonical:
        print("ELF fixed conformance vector mismatch", file=sys.stderr)
        return 1
    if plan_bytes(manifest) != expected_plan or not verify_plan(manifest, expected_plan):
        print("ELF fixed plan mismatch", file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, "fixture": "synthetic-conformance", **observed}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
