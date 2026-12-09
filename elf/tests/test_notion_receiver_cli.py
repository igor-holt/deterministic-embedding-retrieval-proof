import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from elf_protocol import notion_receiver as n
from elf_protocol import receiver as r
from notion_receiver_support import ROOT, build, fixture, write_case


@unittest.skipUnless(sys.platform == "linux", "The typed installed-file and journal CLI is Linux-local")
class NotionReceiverCLITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.case = build()
        self.inputs = write_case(self.root, self.case)
        self.journal = self.root / "journal"
        self.anchor = self.root / "anchor"

    def cli(self, command, *extra, inputs=None, source_root=ROOT, env=None):
        args = [] if command == "identity" else (self.inputs if inputs is None else inputs)
        if command == "bind":
            args = args[:3]
        return subprocess.run([sys.executable, "-B", str(source_root / "scripts/elf_notion_receiver.py"),
                               command, *args, *extra], capture_output=True, timeout=20, env=env)

    def state_args(self):
        return ["--journal", str(self.journal), "--anchor", str(self.anchor)]

    def assert_rejected_without_state(self, result, code=2):
        self.assertEqual(result.returncode, code, result.stderr.decode())
        self.assertEqual(result.stdout, b"")
        self.assertFalse(self.journal.exists())
        self.assertFalse(self.anchor.exists())

    def test_identity_and_bind_preflight_create_inspect_resume(self):
        identity = self.cli("identity")
        self.assertEqual(identity.returncode, 0, identity.stderr)
        self.assertEqual(json.loads(identity.stdout)["adapter_implementation_sha256"],
                         n.installed_implementation_identity())
        binding = self.cli("bind")
        self.assertEqual(binding.returncode, 0, binding.stderr)
        self.assertEqual(binding.stdout, self.case["binding"])
        preflight = self.cli("preflight")
        self.assertEqual(preflight.returncode, 0, preflight.stderr)
        self.assertEqual(json.loads(preflight.stdout)["fragments"], 3)
        self.assertFalse(json.loads(preflight.stdout)["full_use_case_publication_ready"])
        created = self.cli("create", *self.state_args())
        self.assertEqual(created.returncode, 0, created.stderr)
        result = json.loads(created.stdout)["deterministic_evidence"]
        self.assertTrue(result["all_done"])
        self.assertTrue(result["capture_summary"]["declared_scope_ready"])
        self.assertFalse(result["full_use_case_publication_ready"])
        before = (self.journal / "journal.jsonl").read_bytes(), self.anchor.read_bytes()
        for command in ("inspect", "resume"):
            actual = self.cli(command, *self.state_args())
            self.assertEqual(actual.returncode, 0, actual.stderr)
            self.assertEqual(actual.stdout, created.stdout)
            self.assertEqual(actual.stderr, b"")
        self.assertEqual(((self.journal / "journal.jsonl").read_bytes(), self.anchor.read_bytes()), before)

    def test_unknown_metadata_completes_dispatch_with_blocked_exit(self):
        self.case = build(fixture(blocked=True))
        self.inputs = write_case(self.root, self.case)
        result = self.cli("create", *self.state_args())
        self.assertEqual(result.returncode, 5, result.stderr)
        evidence = json.loads(result.stdout)["deterministic_evidence"]
        self.assertEqual(evidence["dispatch_state"], "complete")
        self.assertFalse(evidence["all_done"])
        self.assertFalse(evidence["capture_summary"]["capture_metadata_complete"])
        row = evidence["journal_evidence"]["fragments"][0]["result"]
        self.assertEqual(row["status"], "blocked")
        self.assertIn("revision_unknown", json.loads(row["details"]["blockers"]))
        resumed = self.cli("resume", *self.state_args())
        self.assertEqual(resumed.returncode, 5)
        self.assertEqual(resumed.stdout, result.stdout)

    def test_invalid_tail_and_artifact_cases_create_no_state(self):
        variants = []
        malformed = fixture()
        del malformed["entities"][-1]["revision"]
        variants.append(("snapshot.json", r.encode(malformed)))
        binding = json.loads(self.case["binding"])
        binding["fragments"][-1]["inputs"][0]["input_id"] = "wrong"
        variants.append(("bindings.json", r.encode(binding)))
        rows = [json.loads(row) for row in self.case["manifest"].splitlines()]
        rows[-1]["notes"] = rows[0]["notes"]
        variants.append(("manifest.jsonl", b"".join(r.encode(row) for row in rows)))
        variants.append(("plan.json", self.case["plan"] + b" "))
        variants.append(("snapshot.json", b" " + self.case["source"]))
        for name, changed in variants:
            with self.subTest(changed=name):
                write_case(self.root, self.case)
                (self.root / name).write_bytes(changed)
                self.assert_rejected_without_state(self.cli("create", *self.state_args()))

    def test_missing_input_is_io_failure_without_state(self):
        (self.root / "snapshot.json").unlink()
        self.assert_rejected_without_state(self.cli("create", *self.state_args()), code=3)

    def test_oversized_snapshot_regular_file_rejects_without_read_or_state(self):
        with (self.root / "snapshot.json").open("wb") as file:
            file.truncate(16 * 1024 * 1024 + 1)
        self.assert_rejected_without_state(self.cli("create", *self.state_args()))

    def test_changed_installed_adapter_source_rejects_old_binding(self):
        copied = self.root / "installation"
        for name in n.SOURCE_FILES:
            destination = copied / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, destination)
        original_identity = self.cli("identity", source_root=copied)
        self.assertEqual(original_identity.returncode, 0, original_identity.stderr)
        with (copied / "elf_protocol/notion_snapshot.py").open("ab") as file:
            file.write(b"\n# Actual installed-source mutation control.\n")
        changed_identity = self.cli("identity", source_root=copied)
        self.assertEqual(changed_identity.returncode, 0, changed_identity.stderr)
        self.assertNotEqual(json.loads(original_identity.stdout)["adapter_implementation_sha256"],
                            json.loads(changed_identity.stdout)["adapter_implementation_sha256"])
        self.assert_rejected_without_state(self.cli("create", *self.state_args(), source_root=copied))

    def test_actual_process_exit_requires_exact_explicit_reconciliation(self):
        self.case = build(fixture(blocked=True))
        self.inputs = write_case(self.root, self.case)
        worker = subprocess.run([sys.executable, "-B", str(ROOT / "tests/notion_receiver_process_worker.py"),
            *self.inputs, str(self.journal), str(self.anchor)], capture_output=True, timeout=20)
        self.assertEqual(worker.returncode, 61, worker.stderr)
        pending = self.cli("resume", *self.state_args())
        self.assertEqual(pending.returncode, 4, pending.stderr)
        observed = json.loads(pending.stdout)
        self.assertEqual(observed["deterministic_evidence"]["dispatch_state"], "in_doubt")
        self.assertTrue(all(row["result"] is None for row in
                            observed["deterministic_evidence"]["journal_evidence"]["fragments"]))
        result = self.cli("result", "--sequence", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = json.loads(result.stdout)
        self.assertEqual(expected["status"], "blocked")
        resolution = self.root / "resolution.json"
        evidence = self.root / "evidence.txt"
        evidence.write_bytes(b"Explicitly reviewed immutable snapshot and computed typed outcome.\n")
        args = [*self.state_args(), "--sequence", "1", "--intent-sha256",
            observed["journal_observation"]["pending_intent_sha256"],
            "--resolution", str(resolution), "--evidence", str(evidence)]
        false_result = dict(expected, status="done", code="notion_capture_verified")
        resolution.write_bytes(r.encode(false_result))
        before = (self.journal / "journal.jsonl").read_bytes(), self.anchor.read_bytes()
        refused = self.cli("reconcile", *args)
        self.assertEqual(refused.returncode, 2, refused.stderr)
        self.assertEqual(refused.stdout, b"")
        self.assertEqual(((self.journal / "journal.jsonl").read_bytes(), self.anchor.read_bytes()), before)
        resolution.write_bytes(result.stdout)
        reconciled = self.cli("reconcile", *args)
        self.assertEqual(reconciled.returncode, 0, reconciled.stderr)
        rows = json.loads(reconciled.stdout)["deterministic_evidence"]["journal_evidence"]["fragments"]
        self.assertEqual(rows[0]["result"]["status"], "blocked")
        self.assertEqual(rows[0]["result_origin"], "reconciliation")
        self.assertEqual([row["dispatch_state"] for row in rows[1:]], ["not_started", "not_started"])
        completed = self.cli("resume", *self.state_args())
        self.assertEqual(completed.returncode, 5, completed.stderr)
        self.assertEqual(json.loads(completed.stdout)["deterministic_evidence"]["dispatch_state"], "complete")

    def test_reconciliation_requires_nonempty_evidence(self):
        result = self.cli("result", "--sequence", "1")
        resolution, evidence = self.root / "resolution.json", self.root / "evidence.txt"
        resolution.write_bytes(result.stdout)
        evidence.write_bytes(b"")
        rejected = self.cli("reconcile", *self.state_args(), "--sequence", "1",
            "--intent-sha256", "0" * 64, "--resolution", str(resolution), "--evidence", str(evidence))
        self.assert_rejected_without_state(rejected)

    def test_sequence_limits_are_independent_of_python_digit_setting(self):
        results = []
        for setting in ("640", "4300", "0"):
            env = dict(os.environ, PYTHONINTMAXSTRDIGITS=setting)
            result = self.cli("result", "--sequence", "9" * 5000, env=env)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertEqual(result.stdout, b"")
            results.append(result.stderr)
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[1], results[2])


if __name__ == "__main__":
    unittest.main()
