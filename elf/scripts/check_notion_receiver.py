#!/usr/bin/env python3
"""Exercise fixed public Notion fixtures through the actual durable receiver CLI.

This is an evidence harness, not a registered adapter or production execution
dependency. Its source identity is recorded separately in every emitted report.
All state is temporary; only synthetic receipt data is emitted.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts/elf_notion_receiver.py"


def require(value: bool, message: str) -> None:
    if not value:
        raise RuntimeError(message)


def encode(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode("utf-8")


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def artifact(raw: bytes) -> dict:
    return {"bytes": len(raw), "sha256": digest(raw)}


def command(args: list[str], expected_exit: int = 0) -> bytes:
    completed = subprocess.run([sys.executable, "-B", *args], cwd=ROOT,
                               capture_output=True, timeout=30)
    require(completed.returncode == expected_exit,
            f"Unexpected exit {completed.returncode} for {args[0]} {args[1]}")
    require(completed.stderr == b"", "Successful verification command emitted stderr")
    return completed.stdout


def main() -> None:
    identity = json.loads(command([str(CLI), "identity"]))
    cases = []
    for name, filename, blocked in (
        ("complete", "notion-synthetic.snapshot.json", 0),
        ("metadata-blocked", "notion-receiver-blocked.snapshot.json", 1),
    ):
        source = ROOT / "examples" / filename
        source_before = source.read_bytes()
        with tempfile.TemporaryDirectory(prefix="elf-notion-evidence-") as temporary:
            run = Path(temporary)
            paths = [str(source), str(run / "manifest.jsonl"), str(run / "plan.json")]
            manifest = command(["-m", "elf_protocol.notion_snapshot", "manifest", str(source)])
            plan = command(["-m", "elf_protocol.notion_snapshot", "plan", str(source)])
            Path(paths[1]).write_bytes(manifest)
            Path(paths[2]).write_bytes(plan)
            binding = command([str(CLI), "bind", *paths])
            binding_path = run / "bindings.json"
            binding_path.write_bytes(binding)
            paths.append(str(binding_path))
            preflight_raw = command([str(CLI), "preflight", *paths])
            preflight = json.loads(preflight_raw)
            require(preflight["preflight"] == "PASS" and preflight["fragments"] == 3,
                    "Complete fixture preflight failed")
            require(preflight["full_use_case_publication_ready"] is False,
                    "Preflight must preserve publication gate")
            state = ["--journal", str(run / "journal"), "--anchor", str(run / "anchor.json")]
            exit_code = 5 if blocked else 0
            created = command([str(CLI), "create", *paths, *state], exit_code)
            journal_path = run / "journal" / "journal.jsonl"
            anchor_path = run / "anchor.json"
            journal_before, anchor_before = journal_path.read_bytes(), anchor_path.read_bytes()
            inspected = command([str(CLI), "inspect", *paths, *state], exit_code)
            resumed = command([str(CLI), "resume", *paths, *state], exit_code)
            require(created == inspected == resumed, "Complete receipt bytes changed on inspect/resume")
            require((journal_before, anchor_before) ==
                    (journal_path.read_bytes(), anchor_path.read_bytes()),
                    "Completed inspection or resume mutated persistent state")
            receipt = json.loads(created)
            evidence = receipt["deterministic_evidence"]
            rows = evidence["journal_evidence"]["fragments"]
            require(evidence["dispatch_state"] == "complete", "Journal did not complete dispatch")
            require(sum(row["result"]["status"] == "blocked" for row in rows) == blocked,
                    "Typed blocked outcome count differs")
            require(sum(row["result"]["status"] == "done" for row in rows) == 3 - blocked,
                    "Typed done outcome count differs")
            require(evidence["all_done"] is (blocked == 0), "Typed all_done differs")
            require(evidence["capture_summary"]["capture_metadata_complete"] is (blocked == 0),
                    "Metadata coverage gate differs")
            require(evidence["capture_summary"]["entire_workspace_coverage_verified"] is False
                    and evidence["full_use_case_publication_ready"] is False,
                    "Typed evidence must preserve workspace and publication gates")
            require(evidence["adapter_implementation_sha256"] == identity["adapter_implementation_sha256"],
                    "Unexpected adapter implementation identity")
            require(evidence["snapshot_source_sha256"] == digest(source_before),
                    "Receipt does not identify exact captured source bytes")
            require(receipt["evidence_sha256"] == digest(
                b"ELF-NOTION-RECEIVER-RECEIPT-1\0" + encode(evidence)),
                "Typed complete evidence digest differs")
            require(source.read_bytes() == source_before, "Synthetic source changed during verification")
            cases.append({
                "name": name, "source_path": "examples/" + filename,
                "source": artifact(source_before), "manifest": artifact(manifest),
                "plan": artifact(plan), "bindings": artifact(binding),
                "preflight": preflight, "terminal_exit_code": exit_code,
                "outcomes": {"done": 3 - blocked, "blocked": blocked},
                "inspection_complete_receipt_bytes_equal": True,
                "completed_resume_complete_receipt_bytes_equal": True,
                "completed_resume_journal_and_anchor_bytes_unchanged": True,
                "completed_journal": artifact(journal_before),
                "completed_anchor": artifact(anchor_before),
                "receipt_bytes": len(created), "receipt_sha256": digest(created),
                "receipt": receipt,
            })
    report = {
        "profile": "ELF-NOTION-RECEIVER-SYNTHETIC-VERIFICATION-1", "result": "PASS",
        "runtime": {"python": platform.python_version(), "implementation": platform.python_implementation(),
                    "system": platform.system(), "machine": platform.machine()},
        "hash_seed": os.environ.get("PYTHONHASHSEED"),
        "int_max_str_digits": sys.get_int_max_str_digits(),
        "review_harness": {"path": "scripts/check_notion_receiver.py", **artifact(Path(__file__).read_bytes())},
        "installed_identity": identity, "cases": cases,
        "claim_boundary": "Two fixed public synthetic captures through the actual local CLI; captured-byte/provenance verification only, not workspace completeness, production-specification implementation or final publication",
        "full_use_case_publication_ready": False,
    }
    sys.stdout.buffer.write(encode(report))


if __name__ == "__main__":
    main()
