#!/usr/bin/env python3
"""Offline artifact verification through explicitly bound, durable ELF dispatch."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Sequence

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elf_protocol import core
from elf_protocol.receiver import (DEFAULT_LIMITS, PROFILE, InputBytes, capture_file,
                                   decode, encode, fail, identifier, preflight,
                                   positive_decimal_token, result_from_record, sha256)
from elf_protocol.receiver_adapters import TARGET, offline_registry
from elf_protocol.receiver_identity import installed_implementation_identity, installed_source_inventory
from elf_protocol.receiver_journal import EVIDENCE_LIMIT, Journal


class Parser(argparse.ArgumentParser):
    def error(self, _message):
        fail("arguments", "Invalid arguments; use --help for this explicit local profile.")


def _inputs(arguments: list[str]) -> tuple[InputBytes, ...]:
    if len(arguments) > DEFAULT_LIMITS.max_inputs:
        fail("input_count", "Too many external inputs.")
    paths = []
    for value in arguments:
        name, separator, path = value.partition("=")
        if separator != "=" or not path:
            fail("arguments", "Each input requires INPUT_ID=PATH.")
        paths.append((identifier(name), path))
    names = [x[0] for x in paths]
    if names != sorted(set(names)):
        fail("input_order", "Input arguments must be unique and in sorted ID order.")
    result = []
    total = 0
    for name, path in paths:
        data = capture_file(path, min(DEFAULT_LIMITS.max_input_file_bytes,
                                       DEFAULT_LIMITS.max_input_bytes - total))
        total += len(data)
        result.append(InputBytes(name, data))
    return tuple(result)


def _binding(manifest, plan, inputs, assignments, registry, trusted):
    parsed = core.load_manifest(manifest)
    if len(assignments) != len(parsed.fragments):
        fail("fragment_inventory", "Bind requires one explicit --fragment per manifest record.")
    adapter = registry[0]
    bindings = []
    for sequence, (fragment, argument) in enumerate(zip(parsed.fragments, assignments), 1):
        module_id, separator, references = argument.partition("=")
        ids = references.split(",")
        if (separator != "=" or module_id != fragment.module_id or len(ids) != 2
                or fragment.target != TARGET):
            fail("fragment_order", "Bind supports only the explicit artifact verifier target and authored module order.")
        bindings.append({"sequence": sequence, "module_id": module_id, "target": TARGET,
                         "adapter_id": adapter.adapter_id,
                         "implementation_sha256": adapter.implementation_sha256,
                         "inputs": [{"role": role, "input_id": identity}
                                    for role, identity in zip(adapter.input_roles, ids)]})
    return encode({"schema": PROFILE, "receiver_implementation_sha256": trusted,
                   "manifest_source_sha256": parsed.source_sha256,
                   "manifest_canonical_sha256": parsed.canonical_sha256,
                   "plan_sha256": sha256(plan),
                   "inputs": [{"input_id": item.input_id, "bytes": len(item.data),
                               "sha256": sha256(item.data)} for item in inputs],
                   "fragments": bindings})


def main(argv: Sequence[str] | None = None) -> int:
    try:
        parser = Parser(description=__doc__)
        commands = parser.add_subparsers(dest="command", required=True, parser_class=Parser)
        commands.add_parser("identity", help="Show the fixed installed-source identity and inventory")
        for name in ("bind", "preflight", "create", "resume", "inspect", "reconcile"):
            command = commands.add_parser(name)
            command.add_argument("manifest")
            command.add_argument("plan")
            if name != "bind":
                command.add_argument("bindings")
            command.add_argument("--input", action="append", default=[], metavar="INPUT_ID=PATH")
            if name == "bind":
                command.add_argument("--fragment", action="append", default=[],
                                     metavar="MODULE_ID=EXPECTED_INPUT_ID,ARTIFACT_INPUT_ID")
            if name in ("create", "resume", "inspect", "reconcile"):
                command.add_argument("--journal", required=True)
                command.add_argument("--anchor", required=True)
            if name == "reconcile":
                command.add_argument("--sequence", required=True)
                command.add_argument("--intent-sha256", required=True)
                command.add_argument("--resolution", required=True, help="Explicit terminal result JSON file")
                command.add_argument("--evidence", required=True, help="Operator reconciliation evidence file")
        args = parser.parse_args(argv)
        if args.command == "reconcile":
            args.sequence = positive_decimal_token(args.sequence)
        trusted = installed_implementation_identity()
        if args.command == "identity":
            output = {"profile": PROFILE, "receiver_implementation_sha256": trusted,
                      "sources": installed_source_inventory(),
                      "authority": "trusted installed-source assertion; not authentication"}
            sys.stdout.buffer.write(encode(output))
            return 0
        registry = offline_registry()
        manifest = capture_file(args.manifest, DEFAULT_LIMITS.max_manifest_bytes)
        plan = capture_file(args.plan, DEFAULT_LIMITS.max_plan_bytes)
        inputs = _inputs(args.input)
        bindings = (_binding(manifest, plan, inputs, args.fragment, registry, trusted)
                    if args.command == "bind" else capture_file(args.bindings, DEFAULT_LIMITS.max_binding_bytes))
        context = preflight(manifest, plan, bindings, inputs, registry,
                            trusted_implementation_sha256=trusted)
        if args.command == "bind":
            sys.stdout.buffer.write(bindings)
            return 0
        if args.command == "preflight":
            output = {"profile": PROFILE, "preflight": "PASS", "context_sha256": context.context_sha256,
                      "receiver_implementation_sha256": trusted, "fragments": len(context.invocations)}
        else:
            resolution = evidence = None
            if args.command == "reconcile":
                resolution = result_from_record(decode(capture_file(args.resolution, 2048), 2048))
                evidence = capture_file(args.evidence, EVIDENCE_LIMIT)
            opener = Journal.create if args.command == "create" else Journal.resume
            with opener(context, args.journal, args.anchor) as journal:
                if args.command in ("create", "resume"):
                    output = journal.run()
                elif args.command == "reconcile":
                    output = journal.reconcile(sequence=args.sequence, intent_sha256=args.intent_sha256,
                                                resolution=resolution, evidence=evidence)
                else:
                    output = journal.receipt()
        sys.stdout.buffer.write(encode(output))
        sys.stdout.buffer.flush()
        state = output.get("deterministic_evidence", {})
        if state.get("dispatch_state") == "in_doubt":
            return 4
        if state.get("dispatch_state") == "complete" and not state["all_done"]:
            return 5
        return 0
    except core.ELFError as exc:
        sys.stderr.buffer.write(encode({"ok": False, "error": exc.as_dict()}))
        return 2
    except OSError:
        sys.stderr.buffer.write(encode({"ok": False, "error": {
            "code": "receiver_io", "message": "Required local input, state or output I/O failed."}}))
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
