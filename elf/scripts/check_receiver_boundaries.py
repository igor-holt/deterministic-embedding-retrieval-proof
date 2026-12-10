#!/usr/bin/env python3
"""Independent bounded receiver checks, against a frozen installed source copy."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import shutil
import sys
import tempfile
import threading

SOURCE = Path(__file__).resolve().parents[1]


def require(value, message):
    if not value:
        raise RuntimeError(message)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="elf-independent-review-") as temporary:
        root = Path(temporary)
        installed = root / "elf"
        shutil.copytree(SOURCE, installed, ignore=shutil.ignore_patterns("__pycache__", ".git"))
        sys.path.insert(0, str(installed))
        from elf_protocol import core
        from elf_protocol import receiver as r
        from elf_protocol import receiver_journal as j
        from elf_protocol.receiver_adapters import verify_artifact_bytes
        from elf_protocol.receiver_identity import (installed_source_inventory,
                                                    installed_implementation_identity)

        implementation = installed_implementation_identity()
        inventory = list(installed_source_inventory())
        fixture_identity = r.sha256(Path(__file__).read_bytes())
        checks = []

        def reject(call, code):
            try:
                call()
            except core.ELFError as error:
                require(error.code == code, f"Expected {code}, observed {error.code}")
                return error.code
            raise RuntimeError("Expected explicit rejection: " + code)

        def prepared(callback, *, implementation_identity=implementation, count=1,
                     mutate_binding=None, supplied_inputs=None):
            registration = r.AdapterRegistration("ELF Independent Review", "review_byte_verifier_v1",
                                                  fixture_identity, ("expected", "artifact"), callback)
            raw = b"".join(r.encode({"schema": core.SCHEMA, "module_id": f"REV-{i:02d}",
                                     "vector_type": "artifact_verification", "status": "CRYSTALLINE",
                                     "directive": f"REV-{i:02d} for ELF Independent Review: verify the bound artifact bytes.",
                                     "notes": "Owner decisions remain open and are not interpreted."})
                           for i in range(1, count + 1))
            manifest = core.load_manifest(raw)
            plan = core.plan_bytes(manifest)
            data = {"schema": r.PROFILE, "receiver_implementation_sha256": implementation_identity,
                    "manifest_source_sha256": manifest.source_sha256,
                    "manifest_canonical_sha256": manifest.canonical_sha256,
                    "plan_sha256": r.sha256(plan),
                    "inputs": [{"input_id": name, "bytes": 7, "sha256": r.sha256(b"fixture")}
                               for name in ("artifact", "expected")],
                    "fragments": [{"sequence": i, "module_id": f"REV-{i:02d}",
                                   "target": registration.target, "adapter_id": registration.adapter_id,
                                   "implementation_sha256": registration.implementation_sha256,
                                   "inputs": [{"role": "expected", "input_id": "expected"},
                                              {"role": "artifact", "input_id": "artifact"}]}
                                  for i in range(1, count + 1)]}
            if mutate_binding is not None:
                mutate_binding(data)
            inputs = supplied_inputs if supplied_inputs is not None else [
                r.InputBytes("artifact", b"fixture"), r.InputBytes("expected", b"fixture")]
            return r.preflight(raw, plan, r.encode(data), inputs, [registration],
                               trusted_implementation_sha256=implementation_identity)

        # The first callback is actively held; another thread must not run, expose
        # an inconsistent receipt, reconcile, or close the same live session.
        entered, release = threading.Event(), threading.Event()
        effects = []

        def held_callback(invocation):
            effects.append(invocation.sequence)
            entered.set()
            require(release.wait(5), "Review callback was not released")
            return verify_artifact_bytes(invocation)

        context = prepared(held_callback)
        directory, anchor = root / "contended", root / "contended.anchor"
        with j.Journal.create(context, directory, anchor) as session:
            with ThreadPoolExecutor(max_workers=1) as pool:
                running = pool.submit(session.run)
                require(entered.wait(5), "First callback never started")
                try:
                    denials = [reject(call, "receiver_journal_busy") for call in (
                        session.run, session.receipt, session.close,
                        lambda: session.reconcile(sequence=1, intent_sha256="0" * 64,
                                                  resolution=r.AdapterResult("done", "review_resolution"),
                                                  evidence=b"not accepted during dispatch"))]
                finally:
                    release.set()
                first_receipt = running.result(timeout=5)
        require(effects == [1], "Concurrent call repeated an effect")
        require(first_receipt["deterministic_evidence"]["all_done"] is True, "First run did not complete")
        with j.Journal.resume(context, directory, anchor) as resumed:
            resumed_receipt = resumed.run()
        require(effects == [1], "Completed resume repeated an effect")
        require(first_receipt["deterministic_evidence"] == resumed_receipt["deterministic_evidence"],
                "Completed resume changed deterministic evidence")
        checks.append({"name": "same_session_contention_and_completed_resume", "result": "PASS",
                       "rejected_operations": len(denials), "callback_count": len(effects),
                       "complete_evidence_equal": True})

        # A different, independently supplied execution identity creates a foreign
        # context even when all work and input bytes are otherwise unchanged.
        changed_context = prepared(held_callback, implementation_identity="f" * 64)
        reject(lambda: j.Journal.resume(changed_context, directory, anchor), "receiver_journal_context")
        checks.append({"name": "changed_receiver_identity_cannot_resume", "result": "PASS"})

        # Removing a complete final record leaves a valid hash-chain prefix. The
        # untouched separate anchor must still reject it before redispatch.
        journal_path = directory / "journal.jsonl"
        original_log = journal_path.read_bytes()
        journal_path.write_bytes(b"\n".join(original_log.split(b"\n")[:-2]) + b"\n")
        reject(lambda: j.Journal.resume(context, directory, anchor), "receiver_journal_anchor_mismatch")
        require(effects == [1], "Truncated resume executed a callback")
        checks.append({"name": "valid_record_prefix_rollback_rejected", "result": "PASS",
                       "callback_count_unchanged": True})

        # Reentrant use from within the trusted callback is refused, including an
        # otherwise syntactically valid explicit reconciliation request.
        holder, reentrant_errors, reentrant_effects = {}, [], []

        def reentrant(invocation):
            current = holder["session"]
            for call in (current.run, current.receipt, current.close,
                         lambda: current.reconcile(sequence=1, intent_sha256="0" * 64,
                                                    resolution=r.AdapterResult("done", "review_resolution"),
                                                    evidence=b"operator action cannot run within callback")):
                reentrant_errors.append(reject(call, "receiver_journal_busy"))
            reentrant_effects.append(invocation.sequence)
            return verify_artifact_bytes(invocation)

        reentrant_context = prepared(reentrant)
        with j.Journal.create(reentrant_context, root / "reentrant", root / "reentrant.anchor") as session:
            holder["session"] = session
            outcome = session.run()
        require(len(reentrant_errors) == 4 and reentrant_effects == [1], "Reentrancy was not excluded")
        require(outcome["deterministic_evidence"]["all_done"] is True, "Valid reentrant caller did not finish")
        checks.append({"name": "callback_reentrancy_rejected", "result": "PASS",
                       "rejected_operations": 4, "callback_count": 1})

        # Raw source files can change after capture; the prepared context continues
        # to use immutable captured bytes. Only the narrow byte-verification claim
        # is asserted here.
        inputs = []
        paths = []
        for name in ("artifact", "expected"):
            path = root / (name + ".bin")
            path.write_bytes(b"fixture")
            inputs.append(r.InputBytes(name, r.capture_file(path, 7)))
            paths.append(path)
        immutable_context = prepared(verify_artifact_bytes, supplied_inputs=inputs)
        paths[0].write_bytes(b"changed artifact")
        paths[1].write_bytes(b"changed expectation")
        inputs[0] = r.InputBytes("artifact", b"replaced caller mapping")
        with j.Journal.create(immutable_context, root / "immutable", root / "immutable.anchor") as session:
            result = session.run()
        require(result["deterministic_evidence"]["all_done"] is True, "Captured bytes were not immutable")
        checks.append({"name": "path_and_caller_mapping_changes_do_not_mutate_inputs", "result": "PASS"})

        calls = []

        def counting(invocation):
            calls.append(invocation.sequence)
            return verify_artifact_bytes(invocation)

        def malformed_last(data):
            data["fragments"][-1]["implementation_sha256"] = "0" * 64

        reject(lambda: prepared(counting, count=2, mutate_binding=malformed_last), "receiver_adapter_binding")
        require(not calls, "Invalid final binding exposed a prefix callback")
        checks.append({"name": "invalid_final_binding_rejects_whole_context", "result": "PASS", "callbacks": 0})

        report = {"profile": "ELF-INDEPENDENT-RECEIVER-BOUNDARY-REVIEW-1", "result": "PASS",
                  "runtime": sys.version.split()[0], "system": sys.platform,
                  "receiver_implementation_sha256": implementation,
                  "installed_source_inventory": inventory,
                  "adapter_source_sha256": r.sha256((installed / "elf_protocol" / "receiver_adapters.py").read_bytes()),
                  "review_harness_sha256": fixture_identity,
                  "checks": checks,
                  "claim_boundary": "Local live-session contention, input identity and recovery boundaries; not power-loss, hostile-host or external exactly-once proof"}
        print(json.dumps(report, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
