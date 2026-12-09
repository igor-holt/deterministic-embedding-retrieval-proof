from copy import deepcopy
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from elf_protocol import ELFError
from elf_protocol import receiver as r
from elf_protocol import receiver_journal as j
from receiver_support import altered, case, prepare

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "tests/receiver_process_worker.py"


@unittest.skipUnless(sys.platform == "linux", "ELF local durability profile requires Linux")
class JournalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.directory = self.root / "journal"
        self.anchor = self.root / "anchor.json"
        self.calls = []
        self.value = case(callback=lambda call: self.calls.append(call.sequence) or
                          r.AdapterResult("done", "fixture_verified"))
        self.context = prepare(self.value)

    def create(self, **kwargs):
        return j.Journal.create(self.context, self.directory, self.anchor, **kwargs)

    def resume(self, **kwargs):
        return j.Journal.resume(self.context, self.directory, self.anchor, **kwargs)

    def initialized(self, *, run=True):
        with self.create() as journal:
            return journal.run() if run else journal.receipt()

    def worker(self, action, *, directory=None, anchor=None):
        return subprocess.run([sys.executable, "-B", str(WORKER), action,
                               str(directory or self.directory), str(anchor or self.anchor),
                               str(self.root / "effects")], cwd=ROOT, capture_output=True, timeout=10)

    def test_ordered_terminal_results_do_not_change_fragment_status(self):
        statuses = ("done", "blocked", "needs_owner_decision")
        observed = []
        value = case(3, callback=lambda call: observed.append(call.sequence) or
                     r.AdapterResult(statuses[call.sequence - 1], "typed_verification"))
        context = prepare(value)
        with j.Journal.create(context, self.directory, self.anchor) as journal:
            receipt = journal.run()["deterministic_evidence"]
        self.assertEqual(observed, [1, 2, 3])
        self.assertEqual([x["result"]["status"] for x in receipt["fragments"]], list(statuses))
        self.assertEqual(receipt["dispatch_state"], "complete")
        self.assertFalse(receipt["all_done"])
        self.assertEqual([x.status for x in context.manifest.fragments], ["CRYSTALLINE"] * 3)

    def test_completed_resume_dispatches_zero_repeats_and_same_receipt(self):
        first = self.initialized()
        self.assertEqual(self.calls, [1, 2])
        with self.resume() as journal:
            second = journal.run()
        self.assertEqual(self.calls, [1, 2])
        self.assertEqual(first, second)

    def test_returned_receipt_cannot_mutate_cached_or_persisted_results(self):
        with self.create() as journal:
            receipt = journal.run()
            expected = deepcopy(receipt)
            receipt["deterministic_evidence"]["fragments"][0]["result"]["status"] = "blocked"
            receipt["deterministic_evidence"]["fragments"][0]["result"]["details"]["injected"] = "value"
            self.assertEqual(journal.receipt(), expected)
        with self.resume() as journal:
            self.assertEqual(journal.receipt(), expected)

    def test_new_instances_have_equal_deterministic_receipts_not_global_once(self):
        first = self.initialized()
        with j.Journal.create(self.context, self.root / "other", self.root / "other-anchor") as journal:
            second = journal.run()
        self.assertEqual(self.calls, [1, 2, 1, 2])
        self.assertEqual(first["deterministic_evidence"], second["deterministic_evidence"])
        self.assertEqual(first["evidence_sha256"], second["evidence_sha256"])
        self.assertNotEqual(first["journal_observation"]["instance_id"], second["journal_observation"]["instance_id"])

    def test_valid_full_record_prefix_truncation_is_rejected_by_unchanged_anchor(self):
        self.initialized()
        path = self.directory / "journal.jsonl"
        original = path.read_bytes()
        path.write_bytes(b"".join(original.splitlines(keepends=True)[:3]))
        with self.assertRaises(ELFError) as error: self.resume()
        self.assertEqual(error.exception.code, "receiver_journal_anchor_mismatch")
        self.assertEqual(self.calls, [1, 2])

    def test_truncated_corrupt_duplicated_and_reordered_logs_reject(self):
        self.initialized()
        path = self.directory / "journal.jsonl"
        raw = path.read_bytes()
        lines = raw.splitlines(keepends=True)
        variants = [raw[:-1], raw[:-5], raw.replace(b'"done"', b'"xxxx"', 1),
                    b"".join(lines[:2] + [lines[1]] + lines[2:]),
                    b"".join([lines[0], lines[2], lines[1]] + lines[3:]), raw + b"\n"]
        for damaged in variants:
            with self.subTest(length=len(damaged)):
                path.write_bytes(damaged)
                with self.assertRaises(ELFError): self.resume()
                self.assertEqual(self.calls, [1, 2])
        path.write_bytes(raw)

    def test_foreign_context_and_changed_receiver_implementation_reject(self):
        self.initialized()
        for change in ("implementation", "bytes"):
            value = altered(self.value)
            if change == "implementation":
                value["trusted"] = "d" * 64
                value["binding"]["receiver_implementation_sha256"] = value["trusted"]
            else:
                value["inputs"] = (r.InputBytes("artifact", b"changed"), value["inputs"][1])
                value["binding"]["inputs"][0].update(bytes=7, sha256=r.sha256(b"changed"))
            context = prepare(value)
            with self.subTest(change=change), self.assertRaises(ELFError):
                j.Journal.resume(context, self.directory, self.anchor)
        self.assertEqual(self.calls, [1, 2])

    def test_foreign_anchor_and_corrupt_anchor_reject(self):
        self.initialized()
        original = self.anchor.read_bytes()
        with j.Journal.create(self.context, self.root / "other", self.root / "other-anchor") as journal:
            journal.run()
        variants = [(self.root / "other-anchor").read_bytes(), original[:-1],
                    original.replace(b'"record_count":5', b'"record_count":4')]
        for raw in variants:
            self.anchor.write_bytes(raw)
            with self.assertRaises(ELFError): self.resume()
        self.assertEqual(self.calls, [1, 2, 1, 2])

    def test_resume_never_creates_missing_state(self):
        with self.assertRaises(ELFError): self.resume()
        self.assertFalse(self.directory.exists())
        self.initialized(run=False)
        for path in (self.anchor, self.root / "anchor.json.lock",
                     self.directory / "journal.jsonl", self.directory / "writer.lock"):
            raw = path.read_bytes()
            path.unlink()
            with self.subTest(name=path.name), self.assertRaises(ELFError): self.resume()
            self.assertFalse(path.exists())
            path.write_bytes(raw)
        self.assertEqual(self.calls, [])

    def test_create_is_explicit_and_will_not_replace_existing_state(self):
        self.initialized(run=False)
        original = self.anchor.read_bytes()
        with self.assertRaises(ELFError): self.create()
        self.assertEqual(self.anchor.read_bytes(), original)
        self.assertEqual(self.calls, [])

    def test_extra_files_final_symlinks_and_hardlinks_are_rejected(self):
        self.initialized(run=False)
        extra = self.directory / "unexpected"
        extra.write_bytes(b"x")
        with self.assertRaises(ELFError): self.resume()
        extra.unlink()
        lock = self.directory / "writer.lock"
        saved = self.root / "saved-lock"
        lock.rename(saved)
        lock.symlink_to(saved)
        with self.assertRaises(ELFError): self.resume()
        lock.unlink()
        os.link(saved, lock)
        with self.assertRaises(ELFError): self.resume()
        self.assertEqual(self.calls, [])

    def test_anchor_must_be_outside_journal_directory(self):
        with self.assertRaises(ELFError):
            j.Journal.create(self.context, self.directory, self.directory / "anchor")
        self.assertFalse(self.directory.exists())

    def test_whole_plan_capacity_is_reserved_before_effects(self):
        for limits in (j.JournalLimits(max_records=4), j.JournalLimits(max_journal_bytes=4 * 4096),
                       j.JournalLimits(max_record_bytes=3071)):
            with self.subTest(limits=limits), self.assertRaises(ELFError): self.create(limits=limits)
            self.assertFalse(self.directory.exists())
        self.assertEqual(self.calls, [])

    def test_changed_journal_limit_policy_is_rejected_on_resume(self):
        self.initialized(run=False)
        with self.assertRaises(ELFError): self.resume(limits=j.JournalLimits(max_records=20_000))
        self.assertEqual(self.calls, [])

    def test_unsupported_platform_and_directory_fsync_fail_before_effects(self):
        with patch.object(j.sys, "platform", "unsupported"), self.assertRaises(ELFError): self.create()
        self.assertFalse(self.directory.exists())
        with patch.object(j.os, "fsync", side_effect=OSError("unsupported")), self.assertRaises(ELFError): self.create()
        self.assertFalse(self.directory.exists())
        self.assertEqual(self.calls, [])

    def test_partial_create_is_preserved_and_cannot_be_silently_resumed(self):
        with patch.object(j.Journal, "_store_anchor", side_effect=OSError("disk failure")), self.assertRaises(ELFError): self.create()
        self.assertTrue((self.directory / "journal.jsonl").exists())
        self.assertFalse(self.anchor.exists())
        with self.assertRaises(ELFError): self.resume()
        with self.assertRaises(ELFError): self.create()
        self.assertEqual(self.calls, [])

    def test_intent_fsync_failure_blocks_without_callback_or_auto_repair(self):
        with self.create() as journal:
            original = j.os.fsync
            def fail_journal(fd):
                if fd == journal._journal_fd: raise OSError("injected fsync failure")
                return original(fd)
            with patch.object(j.os, "fsync", side_effect=fail_journal), self.assertRaises(ELFError): journal.run()
            with self.assertRaises(ELFError): journal.run()
        self.assertEqual(self.calls, [])
        with self.assertRaises(ELFError) as error: self.resume()
        self.assertEqual(error.exception.code, "receiver_journal_anchor_mismatch")

    def test_anchor_replace_failure_preserves_uncommitted_state(self):
        with self.create() as journal:
            with patch.object(j.os, "replace", side_effect=OSError("injected rename failure")), self.assertRaises(ELFError): journal.run()
        self.assertTrue((self.root / "anchor.json.next").exists())
        with self.assertRaises(ELFError): self.resume()
        self.assertEqual(self.calls, [])

    def test_effect_then_outcome_anchor_failure_never_repeats(self):
        with self.create() as journal:
            original = journal._store_anchor
            def fail_outcome(raw, *, initial):
                if journal._pending is not None: raise OSError("outcome anchor failed")
                return original(raw, initial=initial)
            with patch.object(journal, "_store_anchor", side_effect=fail_outcome), self.assertRaises(ELFError): journal.run()
        self.assertEqual(self.calls, [1])
        with self.assertRaises(ELFError): self.resume()
        self.assertEqual(self.calls, [1])

    def test_exception_after_effect_requires_exact_explicit_reconciliation(self):
        calls = []
        def callback(call):
            calls.append(call.sequence)
            if call.sequence == 1: raise RuntimeError("effect may have happened")
            return r.AdapterResult("done", "fixture_verified")
        context = prepare(case(callback=callback))
        with j.Journal.create(context, self.directory, self.anchor) as journal:
            with self.assertRaises(ELFError): journal.run()
            pending = journal.run()
            self.assertEqual(calls, [1])
            self.assertEqual(pending["deterministic_evidence"]["dispatch_state"], "in_doubt")
            intent = pending["journal_observation"]["pending_intent_sha256"]
            before = (self.directory / "journal.jsonl").read_bytes()
            for sequence, identity, evidence in ((2, intent, b"proof"), (1, "0" * 64, b"proof"), (1, intent, b"")):
                with self.assertRaises(ELFError):
                    journal.reconcile(sequence=sequence, intent_sha256=identity,
                                      resolution=r.AdapterResult("done", "operator_verified"), evidence=evidence)
            self.assertEqual((self.directory / "journal.jsonl").read_bytes(), before)
            report = journal.reconcile(sequence=1, intent_sha256=intent,
                                       resolution=r.AdapterResult("done", "operator_verified"), evidence=b"proof")
            self.assertEqual(calls, [1])
            self.assertEqual(report["deterministic_evidence"]["fragments"][0]["result_origin"], "reconciliation")
            self.assertEqual(report["deterministic_evidence"]["fragments"][0]["reconciliation_evidence_sha256"], r.sha256(b"proof"))
            self.assertEqual(journal.run()["deterministic_evidence"]["dispatch_state"], "complete")
        with j.Journal.resume(context, self.directory, self.anchor) as journal: journal.run()
        self.assertEqual(calls, [1, 2])

    def test_invalid_or_oversized_adapter_result_is_in_doubt(self):
        for result in (None, r.AdapterResult("unknown", "bad"),
                       r.AdapterResult("done", "bad", (("large", "x" * 3000),))):
            with tempfile.TemporaryDirectory() as tmp:
                calls = []
                value = case(1, callback=lambda call: calls.append(call.sequence) or result)
                context = prepare(value)
                with j.Journal.create(context, Path(tmp) / "journal", Path(tmp) / "anchor") as journal:
                    with self.assertRaises(ELFError): journal.run()
                    self.assertEqual(journal.run()["deterministic_evidence"]["dispatch_state"], "in_doubt")
                self.assertEqual(calls, [1])

    def test_same_session_thread_contention_rejects_before_a_second_effect(self):
        entered, release = threading.Event(), threading.Event()
        calls, reports, errors = [], [], []
        def callback(call):
            calls.append(call.sequence)
            entered.set()
            if not release.wait(5): raise RuntimeError("test release missing")
            return r.AdapterResult("done", "verified")
        context = prepare(case(1, callback=callback))
        with j.Journal.create(context, self.directory, self.anchor) as journal:
            def run():
                try: reports.append(journal.run())
                except Exception as error: errors.append(error)
            first = threading.Thread(target=run)
            first.start()
            try:
                self.assertTrue(entered.wait(5))
                with self.assertRaises(ELFError) as denied: journal.run()
                self.assertEqual(denied.exception.code, "receiver_journal_busy")
                with self.assertRaises(ELFError): journal.close()
            finally:
                release.set()
                first.join(5)
            self.assertFalse(first.is_alive())
            self.assertEqual(errors, [])
            self.assertEqual(calls, [1])
            self.assertTrue(reports[0]["deterministic_evidence"]["all_done"])
        with j.Journal.resume(context, self.directory, self.anchor) as journal: journal.run()
        self.assertEqual(calls, [1])

    def test_reentrant_callback_cannot_reconcile_close_or_dispatch(self):
        denied = []
        holder = {}
        def callback(call):
            self.calls.append(call.sequence)
            journal = holder["journal"]
            operations = [journal.run, journal.close,
                          lambda: journal.reconcile(sequence=1, intent_sha256="0" * 64,
                              resolution=r.AdapterResult("done", "bad"), evidence=b"bad")]
            for operation in operations:
                try: operation()
                except ELFError as error: denied.append(error.code)
            return r.AdapterResult("done", "verified")
        context = prepare(case(1, callback=callback))
        with j.Journal.create(context, self.directory, self.anchor) as journal:
            holder["journal"] = journal
            self.assertTrue(journal.run()["deterministic_evidence"]["all_done"])
        self.assertEqual(denied, ["receiver_journal_busy"] * 3)
        with j.Journal.resume(context, self.directory, self.anchor) as journal: journal.run()
        self.assertEqual(self.calls, [1])

    def test_fresh_process_crashes_after_intent_and_after_effect_do_not_retry(self):
        for stage, expected_effects in (("crash_after_intent", b""), ("crash_after_effect", b"1\n")):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as tmp:
                directory, anchor = Path(tmp) / "journal", Path(tmp) / "anchor"
                effects = self.root / "effects"
                if effects.exists(): effects.unlink()
                crashed = self.worker(stage, directory=directory, anchor=anchor)
                self.assertEqual(crashed.returncode, 41 if stage == "crash_after_intent" else 42, crashed.stderr)
                self.assertEqual(effects.read_bytes() if effects.exists() else b"", expected_effects)
                blocked = self.worker("resume", directory=directory, anchor=anchor)
                self.assertEqual(blocked.returncode, 4, blocked.stderr)
                self.assertEqual(effects.read_bytes() if effects.exists() else b"", expected_effects)
                resolved = self.worker("reconcile", directory=directory, anchor=anchor)
                self.assertEqual(resolved.returncode, 0, resolved.stderr)
                self.assertEqual(effects.read_bytes() if effects.exists() else b"", expected_effects)
                resumed = self.worker("resume", directory=directory, anchor=anchor)
                self.assertEqual(resumed.returncode, 0, resumed.stderr)
                self.assertEqual(effects.read_bytes(), expected_effects + b"2\n")
                again = self.worker("resume", directory=directory, anchor=anchor)
                self.assertEqual(again.returncode, 0, again.stderr)
                self.assertEqual(again.stdout, resumed.stdout)
                self.assertEqual(effects.read_bytes(), expected_effects + b"2\n")

    def test_fresh_process_lock_contention_rejects_before_effects(self):
        process = subprocess.Popen([sys.executable, "-B", str(WORKER), "hold_lock", str(self.directory),
                                    str(self.anchor), str(self.root / "effects")], cwd=ROOT,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            ready, _, _ = select.select([process.stdout], [], [], 5)
            self.assertTrue(ready)
            self.assertEqual(process.stdout.readline(), b"locked\n")
            blocked = self.worker("resume")
            self.assertEqual(blocked.returncode, 2)
            self.assertEqual(json.loads(blocked.stderr)["error"]["code"], "receiver_journal_locked")
            self.assertFalse((self.root / "effects").exists())
            process.communicate(b"x", timeout=5)
            self.assertEqual(process.returncode, 0)
        finally:
            if process.poll() is None: process.kill()
            process.communicate(timeout=5)
        complete = self.worker("resume")
        self.assertEqual(complete.returncode, 0, complete.stderr)
        self.assertEqual((self.root / "effects").read_bytes(), b"1\n2\n")

    def test_simultaneous_log_and_anchor_rollback_is_explicitly_not_detectable(self):
        saved = {}
        with self.create() as journal:
            original = journal._commit
            def capture(event, data, **kwargs):
                original(event, data, **kwargs)
                if event == "outcome" and data["sequence"] == 1:
                    saved["log"] = (self.directory / "journal.jsonl").read_bytes()
                    saved["anchor"] = self.anchor.read_bytes()
            with patch.object(journal, "_commit", side_effect=capture): journal.run()
        (self.directory / "journal.jsonl").write_bytes(saved["log"])
        self.anchor.write_bytes(saved["anchor"])
        with self.resume() as journal: journal.run()
        # This control prevents an unsupported global exactly-once/anti-rollback claim.
        self.assertEqual(self.calls, [1, 2, 2])
