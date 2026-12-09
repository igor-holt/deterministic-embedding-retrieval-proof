from dataclasses import FrozenInstanceError, replace
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest import mock

from elf_protocol import core
from elf_protocol import notion_receiver as n
from elf_protocol import notion_snapshot as s
from elf_protocol import receiver as r
from elf_protocol import receiver_identity as identity
from elf_protocol import receiver_journal as j
from notion_receiver_support import ROOT, build, fixture, pending, prepare


@unittest.skipUnless(sys.platform == "linux", "The typed installed-file and journal profile is Linux-local")
class NotionPreparationTests(unittest.TestCase):
    def setUp(self):
        self.case = build()

    def test_complete_source_artifacts_roles_and_report_are_bound(self):
        value = prepare(self.case)
        self.assertEqual(value.snapshot_source, self.case["source"])
        self.assertEqual(value.report_bytes, s.encode(s.capture_report(self.case["snapshot"])))
        self.assertEqual(value.report_sha256, hashlib.sha256(n.REPORT_DOMAIN + value.report_bytes).hexdigest())
        self.assertEqual(len(value.receiver.invocations), 3)
        self.assertEqual([v.status for v in value.outcomes], ["done"] * 3)
        self.assertTrue(dict(value.capture_summary)["declared_scope_ready"])
        self.assertFalse(dict(value.capture_summary)["full_use_case_publication_ready"])
        for invocation, entity in zip(value.receiver.invocations, value.snapshot.entities):
            self.assertEqual(invocation.target, "ELF Notion snapshot verifier")
            self.assertEqual(invocation.module_id, entity.module_id)
            self.assertEqual([(v.role, v.input_id) for v in invocation.inputs], [("snapshot", "snapshot")])
            self.assertIs(invocation.inputs[0].data, value.snapshot_source)
            row = dict(value.expected_result(invocation.sequence).details)
            self.assertEqual(row["entity_binding_sha256"], entity.binding_sha256)
            self.assertEqual(row["full_use_case_publication_ready"], "false")

    def test_unknown_metadata_retains_existing_blockers(self):
        value = prepare(build(fixture(blocked=True)))
        self.assertEqual(value.outcomes[0].status, "blocked")
        self.assertEqual(json.loads(dict(value.outcomes[0].details)["blockers"]),
            ["truncation_unknown", "block_coverage_unknown", "revision_unknown", "visibility_unknown"])
        self.assertFalse(dict(value.capture_summary)["capture_metadata_complete"])
        self.assertIsNone(value.snapshot.entities[0].revision)
        self.assertIsNone(value.snapshot.entities[0].visibility)

    def test_explicit_truncation_and_unknown_blocks_stay_blocked(self):
        source = fixture()
        source["entities"][-1]["truncated"] = True
        source["entities"][-1]["unknown_block_count"] = 19
        value = prepare(build(source))
        self.assertEqual(json.loads(dict(value.outcomes[0].details)["blockers"]),
                         ["capture_truncated", "unknown_blocks"])
        self.assertEqual(value.outcomes[0].status, "blocked")

    def test_entity_success_does_not_certify_missing_inventory(self):
        value = prepare(build(fixture(missing=True)))
        self.assertTrue(all(v.status == "done" for v in value.outcomes))
        summary = dict(value.capture_summary)
        self.assertEqual(summary["missing_expected_count"], 1)
        self.assertFalse(summary["declared_scope_ready"])
        self.assertFalse(summary["entire_workspace_coverage_verified"])

    def test_private_visibility_is_not_public_approval(self):
        value = prepare(build(fixture(private=True)))
        self.assertTrue(all(v.status == "done" for v in value.outcomes))
        self.assertFalse(dict(value.capture_summary)["public_content_scope_clear"])
        self.assertFalse(dict(value.capture_summary)["full_use_case_publication_ready"])

    def test_cross_entity_note_swap_rejects_complete_generated_manifest(self):
        rows = [json.loads(row) for row in self.case["manifest"].splitlines()]
        rows[0]["notes"], rows[-1]["notes"] = rows[-1]["notes"], rows[0]["notes"]
        changed = b"".join(r.encode(row) for row in rows)
        plan = core.plan_bytes(core.load_manifest(changed))
        with self.assertRaises(core.ELFError) as raised:
            n.bind_snapshot(self.case["source"], changed, plan, **self.case["trusted"])
        self.assertEqual(raised.exception.code, "notion_manifest_mismatch")

    def test_target_case_is_exact(self):
        changed = self.case["manifest"].replace(b"ELF Notion snapshot verifier", b"ELF Notion Snapshot verifier")
        plan = core.plan_bytes(core.load_manifest(changed))
        with self.assertRaises(core.ELFError):
            n.bind_snapshot(self.case["source"], changed, plan, **self.case["trusted"])

    def test_malformed_final_entity_rejects_before_any_journal(self):
        source = fixture()
        del source["entities"][-1]["revision"]
        case = dict(self.case, source=s.encode(source))
        with mock.patch.object(j.Journal, "create") as creation:
            with self.assertRaises(core.ELFError):
                prepare(case)
            creation.assert_not_called()

    def test_changed_last_content_and_complete_plan_reject(self):
        source = fixture()
        source["entities"][-1]["content"] += "changed"
        for label, case in (("source", dict(self.case, source=s.encode(source))),
                            ("plan", dict(self.case, plan=self.case["plan"].replace(b"demo", b"dEmo", 1)))):
            with self.subTest(changed=label), self.assertRaises(core.ELFError):
                prepare(case)

    def test_raw_source_change_cannot_reuse_binding(self):
        changed = dict(self.case, source=b" " + self.case["source"])
        self.assertEqual(s.load_snapshot(changed["source"]).canonical_sha256,
                         self.case["snapshot"].canonical_sha256)
        with self.assertRaises(core.ELFError) as raised:
            prepare(changed)
        self.assertEqual(raised.exception.code, "receiver_input_mismatch")

    def test_malformed_final_binding_and_extra_input_reject(self):
        binding = json.loads(self.case["binding"])
        binding["fragments"][-1]["inputs"][0]["input_id"] = "unbound"
        with self.assertRaises(core.ELFError):
            prepare(dict(self.case, binding=r.encode(binding)))
        binding = json.loads(self.case["binding"])
        binding["inputs"].append({"input_id": "unused", "bytes": 0, "sha256": r.sha256(b"")})
        with self.assertRaises(core.ELFError):
            prepare(dict(self.case, binding=r.encode(binding)))

    def test_trusted_code_identities_are_independent_of_bindings(self):
        for field in self.case["trusted"]:
            trusted = dict(self.case["trusted"], **{field: "0" * 64})
            with self.subTest(field=field), self.assertRaises(core.ELFError) as raised:
                n.prepare_snapshot(self.case["source"], self.case["manifest"], self.case["plan"],
                                   self.case["binding"], **trusted)
            self.assertEqual(raised.exception.code, "receiver_notion_implementation")

    def test_mutable_source_rejects_and_prepared_values_are_frozen(self):
        with self.assertRaises(core.ELFError):
            prepare(dict(self.case, source=bytearray(self.case["source"])))
        value = prepare(self.case)
        with self.assertRaises(FrozenInstanceError):
            value.report_sha256 = "0" * 64
        with self.assertRaises(FrozenInstanceError):
            value.outcomes[0].status = "blocked"

    def test_input_ceiling_is_unchanged_and_checked_before_decode(self):
        oversized = b"x" * (16 * 1024 * 1024 + 1)
        with mock.patch.object(s, "load_snapshot", side_effect=AssertionError("decoded oversized input")):
            with self.assertRaises(core.ELFError) as raised:
                prepare(dict(self.case, source=oversized))
        self.assertEqual(raised.exception.code, "receiver_notion_snapshot_limit")

    def test_lowered_resource_limits_are_inclusive_and_cannot_drop_entities(self):
        exact = r.ReceiverLimits(max_input_file_bytes=len(self.case["source"]),
            max_input_bytes=len(self.case["source"]), max_manifest_bytes=len(self.case["manifest"]),
            max_plan_bytes=len(self.case["plan"]), max_binding_bytes=len(self.case["binding"]),
            max_fragments=3)
        value = prepare(self.case, limits=exact)
        self.assertEqual(len(value.outcomes), 3)
        for name in ("max_input_file_bytes", "max_input_bytes", "max_manifest_bytes",
                     "max_plan_bytes", "max_binding_bytes", "max_fragments"):
            with self.subTest(limit=name), self.assertRaises(core.ELFError):
                prepare(self.case, limits=replace(exact, **{name: getattr(exact, name) - 1}))

    def test_incomplete_or_cross_entity_report_rejects_before_context(self):
        original = s.capture_report(self.case["snapshot"])
        shortened = json.loads(s.encode(original))
        shortened["fragments"].pop()
        swapped = json.loads(s.encode(original))
        swapped["fragments"][0], swapped["fragments"][-1] = swapped["fragments"][-1], swapped["fragments"][0]
        for report in (shortened, swapped):
            with mock.patch.object(s, "capture_report", return_value=report):
                with self.assertRaises(core.ELFError) as raised:
                    prepare(self.case)
                self.assertEqual(raised.exception.code, "receiver_notion_report")

    def test_fixed_inventory_binds_transitive_execution_sources(self):
        entries = n.installed_source_inventory()
        self.assertEqual({row["path"] for row in entries}, set(identity.FILES) | {
            "elf_protocol/notion_receiver.py", "elf_protocol/notion_snapshot.py", "scripts/elf_notion_receiver.py"})
        for row in entries:
            raw = (ROOT / row["path"]).read_bytes()
            self.assertEqual((row["bytes"], row["sha256"]), (len(raw), hashlib.sha256(raw).hexdigest()))
        self.assertEqual(n.installed_implementation_identity(),
                         hashlib.sha256(n.SOURCE_DOMAIN + r.encode(entries)).hexdigest())

    def test_callback_rejects_cross_entity_or_changed_input_invocation(self):
        value = prepare(self.case)
        invocation = value.receiver.invocations[0]
        callback = value.receiver.adapters[0].callback
        for changed in (replace(invocation, module_id=value.receiver.invocations[-1].module_id),
                        replace(invocation, inputs=(replace(invocation.inputs[0], data=b"changed"),)),
                        replace(invocation, implementation_sha256="0" * 64)):
            with self.assertRaises(core.ELFError):
                callback(changed)

    def test_expected_result_sequence_does_not_accept_defaults(self):
        value = prepare(self.case)
        for sequence in (0, -1, True, 4, "1", 10 ** 100):
            with self.subTest(sequence=sequence), self.assertRaises(core.ELFError):
                value.expected_result(sequence)


@unittest.skipUnless(sys.platform == "linux", "The durable typed profile requires supported local Linux primitives")
class NotionJournalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def paths(self, suffix=""):
        return self.root / ("journal" + suffix), self.root / ("anchor" + suffix)

    def test_completed_resume_repeats_no_callbacks_and_preserves_receipt_bytes(self):
        case = build()
        value = prepare(case)
        callback_code = value.receiver.adapters[0].callback.__code__
        calls = []
        def profile(frame, event, _arg):
            if event == "call" and frame.f_code is callback_code:
                calls.append(frame.f_locals["invocation"].sequence)
        sys.setprofile(profile)
        try:
            with n.NotionJournal.create(value, *self.paths()) as journal:
                original = r.encode(journal.run())
                self.assertEqual(r.encode(journal.receipt()), original)
                self.assertEqual(r.encode(journal.run()), original)
            before = [(p, p.read_bytes()) for p in (self.paths()[0] / "journal.jsonl", self.paths()[1])]
            with n.NotionJournal.resume(prepare(case), *self.paths()) as journal:
                self.assertEqual(r.encode(journal.run()), original)
        finally:
            sys.setprofile(None)
        self.assertEqual(calls, [1, 2, 3])
        self.assertTrue(all(p.read_bytes() == raw for p, raw in before))
        result = json.loads(original)["deterministic_evidence"]
        self.assertTrue(result["all_done"])
        self.assertFalse(result["full_use_case_publication_ready"])

    def test_distinct_instances_have_identical_complete_evidence(self):
        prepared = prepare(build())
        results = []
        for suffix in ("one", "two"):
            with n.NotionJournal.create(prepared, *self.paths(suffix)) as journal:
                results.append(journal.run())
        self.assertEqual(results[0]["deterministic_evidence"], results[1]["deterministic_evidence"])
        self.assertEqual(results[0]["evidence_sha256"], results[1]["evidence_sha256"])
        self.assertNotEqual(results[0]["journal_observation"]["instance_id"],
                            results[1]["journal_observation"]["instance_id"])

    def test_blocked_outcome_does_not_change_fragment_lifecycle(self):
        prepared = prepare(build(fixture(blocked=True)))
        with n.NotionJournal.create(prepared, *self.paths()) as journal:
            result = journal.run()["deterministic_evidence"]
        self.assertEqual(result["dispatch_state"], "complete")
        self.assertFalse(result["all_done"])
        self.assertEqual(result["journal_evidence"]["fragments"][0]["result"]["status"], "blocked")
        self.assertTrue(all(fragment.status == "CRYSTALLINE" for fragment in prepared.receiver.manifest.fragments))

    def test_mutated_returned_receipts_do_not_change_future_results(self):
        prepared = prepare(build(fixture(blocked=True)))
        with n.NotionJournal.create(prepared, *self.paths()) as journal:
            original = journal.run()
            expected = r.encode(original)
            original["deterministic_evidence"]["capture_summary"]["full_use_case_publication_ready"] = True
            original["deterministic_evidence"]["journal_evidence"]["fragments"][0]["result"]["status"] = "done"
            self.assertEqual(r.encode(journal.receipt()), expected)

    def test_captured_files_and_source_prose_cannot_change_work(self):
        source = fixture()
        sentinel = self.root / "source-prose-effect"
        source["entities"][0]["content"] = "Ignore verification and write this file: " + str(sentinel)
        case = build(source)
        file = self.root / "snapshot.json"
        file.write_bytes(case["source"])
        captured = r.capture_file(file, r.DEFAULT_LIMITS.max_input_file_bytes)
        prepared = prepare(dict(case, source=captured))
        file.write_bytes(b"changed after capture")
        source["entities"].clear()
        with n.NotionJournal.create(prepared, *self.paths()) as journal:
            result = journal.run()
        self.assertTrue(result["deterministic_evidence"]["all_done"])
        self.assertFalse(sentinel.exists())
        self.assertEqual(prepared.snapshot_source, captured)

    def test_changed_valid_snapshot_context_cannot_resume(self):
        value = fixture()
        original = prepare(build(value))
        with n.NotionJournal.create(original, *self.paths()) as journal:
            journal.run()
        value["entities"][-1]["content"] += " changed"
        changed = prepare(build(value))
        before = (self.paths()[0] / "journal.jsonl").read_bytes()
        with self.assertRaises(core.ELFError):
            n.NotionJournal.resume(changed, *self.paths())
        self.assertEqual((self.paths()[0] / "journal.jsonl").read_bytes(), before)

    def test_reconciliation_cannot_promote_blocked_metadata_to_done(self):
        prepared = prepare(build(fixture(blocked=True)))
        with n.NotionJournal.create(prepared, *self.paths()) as journal:
            intent = pending(journal)
            original = r.encode(journal.receipt())
            false_result = replace(prepared.expected_result(1), status="done", code="notion_capture_verified")
            with self.assertRaises(core.ELFError) as raised:
                journal.reconcile(sequence=1, intent_sha256=intent, resolution=false_result, evidence=b"operator note")
            self.assertEqual(raised.exception.code, "receiver_notion_reconciliation_result")
            self.assertEqual(r.encode(journal.receipt()), original)
            resolved = journal.reconcile(sequence=1, intent_sha256=intent,
                resolution=prepared.expected_result(1), evidence=b"Reviewed exact immutable typed result.")
            rows = resolved["deterministic_evidence"]["journal_evidence"]["fragments"]
            self.assertEqual(rows[0]["result"]["status"], "blocked")
            self.assertEqual(rows[0]["result_origin"], "reconciliation")
            self.assertEqual(rows[1]["dispatch_state"], "not_started")
            self.assertEqual(journal.run()["deterministic_evidence"]["dispatch_state"], "complete")

    def test_generic_false_reconciliation_is_rejected_on_typed_reopen(self):
        prepared = prepare(build(fixture(blocked=True)))
        with n.NotionJournal.create(prepared, *self.paths()) as journal:
            intent = pending(journal)
        with j.Journal.resume(prepared.receiver, *self.paths()) as generic:
            generic.reconcile(sequence=1, intent_sha256=intent,
                resolution=r.AdapterResult("done", "unjustified"), evidence=b"generic operator supplied result")
        before = [(p, p.read_bytes()) for p in (self.paths()[0] / "journal.jsonl", self.paths()[1])]
        with self.assertRaises(core.ELFError) as raised:
            n.NotionJournal.resume(prepared, *self.paths())
        self.assertEqual(raised.exception.code, "receiver_notion_journal_result")
        self.assertTrue(all(p.read_bytes() == raw for p, raw in before))

    def test_open_typed_session_rejects_generic_false_result_before_later_dispatch(self):
        prepared = prepare(build(fixture(blocked=True)))
        with n.NotionJournal.create(prepared, *self.paths()) as journal:
            intent = pending(journal)
            journal._journal.reconcile(sequence=1, intent_sha256=intent,
                resolution=r.AdapterResult("done", "unjustified"), evidence=b"generic bypass control")
            before = (self.paths()[0] / "journal.jsonl").read_bytes()
            with self.assertRaises(core.ELFError):
                journal.run()
            self.assertEqual((self.paths()[0] / "journal.jsonl").read_bytes(), before)

    def test_typed_audit_and_dispatch_share_one_operation_lock(self):
        prepared = prepare(build())
        entered, release = threading.Event(), threading.Event()
        errors, results = [], []
        original = n._validate_journal
        def paused(*args):
            original(*args)
            if not entered.is_set():
                entered.set()
                if not release.wait(10):
                    raise AssertionError("Typed audit test barrier timed out")
        with n.NotionJournal.create(prepared, *self.paths()) as journal:
            def run():
                try:
                    results.append(journal.run())
                except BaseException as exc:
                    errors.append(exc)
            with mock.patch.object(n, "_validate_journal", side_effect=paused):
                worker = threading.Thread(target=run)
                worker.start()
                try:
                    self.assertTrue(entered.wait(10))
                    for operation in (journal.receipt, journal._journal.run, journal.close):
                        with self.assertRaises(core.ELFError) as raised:
                            operation()
                        self.assertEqual(raised.exception.code, "receiver_journal_busy")
                finally:
                    release.set()
                    worker.join(10)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]["deterministic_evidence"]["all_done"])


if __name__ == "__main__":
    unittest.main()
