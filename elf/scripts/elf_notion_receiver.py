#!/usr/bin/env python3
"""Execute only bound Notion snapshot-verification work through a local journal."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Sequence

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elf_protocol import core
from elf_protocol import notion_receiver as n
from elf_protocol import receiver as r
from elf_protocol import receiver_identity as identity
from elf_protocol import receiver_journal as j


class Parser(argparse.ArgumentParser):
    def error(self, _message):
        r.fail("notion_arguments", "Invalid arguments; use --help for the explicit Notion profile.")


def main(argv: Sequence[str] | None = None) -> int:
    try:
        parser = Parser(description=__doc__)
        commands = parser.add_subparsers(dest="command", required=True, parser_class=Parser)
        commands.add_parser("identity", help="Show the fixed installed receiver and typed adapter identities")
        for name in ("bind", "preflight", "result", "create", "resume", "inspect", "reconcile"):
            command = commands.add_parser(name)
            command.add_argument("snapshot", help="Complete explicit snapshot/part, at most 16 MiB")
            command.add_argument("manifest", help="Exact complete generated Notion verification manifest")
            command.add_argument("plan", help="Exact complete generated plan")
            if name != "bind":
                command.add_argument("bindings", help="Explicit complete receiver binding document")
            if name in ("create", "resume", "inspect", "reconcile"):
                command.add_argument("--journal", required=True)
                command.add_argument("--anchor", required=True)
            if name in ("result", "reconcile"):
                command.add_argument("--sequence", required=True)
            if name == "reconcile":
                command.add_argument("--intent-sha256", required=True)
                command.add_argument("--resolution", required=True,
                                     help="Explicit result JSON; must equal the recomputed typed verdict")
                command.add_argument("--evidence", required=True,
                                     help="Explicit nonempty operator reconciliation evidence")
        args = parser.parse_args(argv)
        if args.command in ("result", "reconcile"):
            args.sequence = r.positive_decimal_token(args.sequence)
        trusted_receiver = identity.installed_implementation_identity()
        trusted_adapter = n.installed_implementation_identity()
        if args.command == "identity":
            output = {"profile": n.PROFILE,
                "receiver_implementation_sha256": trusted_receiver,
                "adapter_implementation_sha256": trusted_adapter,
                "adapter_sources": n.installed_source_inventory(),
                "authority": "trusted stable installed-source assertion; not authentication"}
            sys.stdout.buffer.write(r.encode(output))
            return 0
        snapshot = r.capture_file(args.snapshot,
            min(r.DEFAULT_LIMITS.max_input_file_bytes, r.DEFAULT_LIMITS.max_input_bytes))
        manifest = r.capture_file(args.manifest, r.DEFAULT_LIMITS.max_manifest_bytes)
        plan = r.capture_file(args.plan, r.DEFAULT_LIMITS.max_plan_bytes)
        trusted = {"trusted_receiver_implementation_sha256": trusted_receiver,
                   "trusted_adapter_implementation_sha256": trusted_adapter}
        if args.command == "bind":
            bindings = n.bind_snapshot(snapshot, manifest, plan, **trusted)
            sys.stdout.buffer.write(bindings)
            sys.stdout.buffer.flush()
            return 0
        bindings = r.capture_file(args.bindings, r.DEFAULT_LIMITS.max_binding_bytes)
        prepared = n.prepare_snapshot(snapshot, manifest, plan, bindings, **trusted)
        if args.command == "preflight":
            output = {"profile": n.PROFILE, "preflight": "PASS",
                "context_sha256": prepared.receiver.context_sha256,
                "receiver_implementation_sha256": trusted_receiver,
                "adapter_implementation_sha256": trusted_adapter,
                "snapshot_source_sha256": prepared.snapshot.source_sha256,
                "snapshot_canonical_sha256": prepared.snapshot.canonical_sha256,
                "capture_report_sha256": prepared.report_sha256,
                "fragments": len(prepared.outcomes),
                "capture_summary": dict(prepared.capture_summary),
                "full_use_case_publication_ready": False}
        elif args.command == "result":
            # A reviewable proposed result, not reconciliation or dispatch.
            output = prepared.expected_result(args.sequence).as_record()
        else:
            resolution = evidence = None
            if args.command == "reconcile":
                resolution = r.result_from_record(r.decode(r.capture_file(args.resolution, r.RESULT_LIMIT),
                                                           r.RESULT_LIMIT))
                # Reject a false resolution before opening any persistent state.
                if resolution != prepared.expected_result(args.sequence):
                    r.fail("notion_reconciliation_result",
                           "Resolution must equal the exact recomputed typed result.")
                evidence = r.capture_file(args.evidence, j.EVIDENCE_LIMIT)
                if not evidence:
                    r.fail("reconciliation_evidence", "Explicit nonempty evidence is required.")
            opener = n.NotionJournal.create if args.command == "create" else n.NotionJournal.resume
            with opener(prepared, args.journal, args.anchor) as journal:
                if args.command in ("create", "resume"):
                    output = journal.run()
                elif args.command == "reconcile":
                    output = journal.reconcile(sequence=args.sequence, intent_sha256=args.intent_sha256,
                                               resolution=resolution, evidence=evidence)
                else:
                    output = journal.receipt()
        sys.stdout.buffer.write(r.encode(output))
        sys.stdout.buffer.flush()
        state = output.get("deterministic_evidence", {})
        if state.get("dispatch_state") == "in_doubt":
            return 4
        if state.get("dispatch_state") == "complete" and not state["all_done"]:
            return 5
        return 0
    except core.ELFError as exc:
        sys.stderr.buffer.write(r.encode({"ok": False, "error": exc.as_dict()}))
        return 2
    except OSError:
        sys.stderr.buffer.write(r.encode({"ok": False, "error": {
            "code": "receiver_notion_io", "message": "Required local input, state or output I/O failed."}}))
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
