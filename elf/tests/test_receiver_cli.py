import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from elf_protocol import core
from elf_protocol import receiver as r
from elf_protocol.receiver_adapters import TARGET, offline_registry
from elf_protocol.receiver_identity import installed_implementation_identity
from elf_protocol.receiver_journal import Journal

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts/elf_receiver.py"


@unittest.skipUnless(sys.platform == "linux", "Receiver CLI journal profile requires Linux")
class ReceiverCLITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.manifest = self.root / "manifest.jsonl"
        self.plan = self.root / "plan.json"
        self.bindings = self.root / "bindings.json"
        self.directory = self.root / "journal"
        self.anchor = self.root / "anchor.json"
        self.artifact = self.root / "artifact.bin"
        self.expected = self.root / "expected.bin"
        self.artifact.write_bytes(b"artifact fixture\n")
        self.expected.write_bytes(b"artifact fixture\n")
        self.records = [{"schema": core.SCHEMA, "module_id": f"ART-{i:02d}",
                         "vector_type": "artifact_verification", "status": "CRYSTALLINE",
                         "directive": f"AV-{i:02d} for {TARGET}: Verify the explicitly bound artifact bytes.",
                         "notes": "Synthetic fixture; owner decisions remain opaque."} for i in (1, 2)]
        self.write_source()

    def write_source(self):
        raw = b"".join(r.encode(x) for x in self.records)
        self.manifest.write_bytes(raw)
        self.plan.write_bytes(core.plan_bytes(core.load_manifest(raw)))

    def command(self, name, extra=(), *, digit_limit=None):
        prefix = [sys.executable]
        if digit_limit is not None: prefix += ["-X", f"int_max_str_digits={digit_limit}"]
        args = prefix + ["-B", str(CLI), name, str(self.manifest), str(self.plan)]
        if name != "bind": args.append(str(self.bindings))
        args += ["--input", "artifact=" + str(self.artifact), "--input", "expected=" + str(self.expected)]
        if name == "bind": args += ["--fragment", "ART-01=expected,artifact", "--fragment", "ART-02=expected,artifact"]
        if name in ("create", "resume", "inspect", "reconcile"):
            args += ["--journal", str(self.directory), "--anchor", str(self.anchor)]
        args += list(extra)
        return subprocess.run(args, cwd=ROOT, capture_output=True, timeout=10)

    def bind(self):
        result = self.command("bind")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.bindings.write_bytes(result.stdout)

    def test_bind_preflight_create_inspect_and_completed_resume(self):
        self.bind()
        preflight = self.command("preflight")
        self.assertEqual(preflight.returncode, 0, preflight.stderr)
        first = self.command("create")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertTrue(json.loads(first.stdout)["deterministic_evidence"]["all_done"])
        for name in ("inspect", "resume", "resume"):
            result = self.command(name)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, first.stdout)

    def test_byte_difference_is_a_durable_blocked_result(self):
        self.artifact.write_bytes(b"different bytes")
        self.bind()
        first = self.command("create")
        self.assertEqual(first.returncode, 5, first.stderr)
        rows = json.loads(first.stdout)["deterministic_evidence"]["fragments"]
        self.assertEqual([x["result"]["status"] for x in rows], ["blocked", "blocked"])
        self.assertEqual([x["result"]["code"] for x in rows], ["artifact_bytes_differ"] * 2)
        again = self.command("resume")
        self.assertEqual(again.returncode, 5)
        self.assertEqual(again.stdout, first.stdout)

    def test_bad_final_binding_and_changed_input_have_zero_output_or_state(self):
        self.bind()
        original = self.bindings.read_bytes()
        value = json.loads(original)
        value["fragments"][-1]["target"] = "Claude Opus"
        self.bindings.write_bytes(r.encode(value))
        bad = self.command("create")
        self.assertEqual(bad.returncode, 2)
        self.assertEqual(bad.stdout, b"")
        self.assertFalse(self.directory.exists())
        self.assertFalse(self.anchor.exists())
        self.bindings.write_bytes(original)
        self.artifact.write_bytes(b"changed after binding")
        bad = self.command("create")
        self.assertEqual(bad.returncode, 2)
        self.assertEqual(bad.stdout, b"")
        self.assertFalse(self.directory.exists())

    def test_cli_never_maps_a_production_target_to_byte_verification(self):
        self.records[1]["directive"] = "CLA-02 for Claude Opus: Build the production artifact."
        self.write_source()
        result = self.command("bind")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")
        self.assertFalse(self.directory.exists())

    def test_resume_missing_state_does_not_create_it(self):
        self.bind()
        result = self.command("resume")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")
        self.assertFalse(self.directory.exists())
        self.assertFalse(self.anchor.exists())

    def test_reconciliation_cli_commits_a_resolution_without_dispatch(self):
        self.bind()
        inputs = (r.InputBytes("artifact", self.artifact.read_bytes()),
                  r.InputBytes("expected", self.expected.read_bytes()))
        context = r.preflight(self.manifest.read_bytes(), self.plan.read_bytes(), self.bindings.read_bytes(),
                              inputs, offline_registry(), trusted_implementation_sha256=installed_implementation_identity())
        with Journal.create(context, self.directory, self.anchor) as journal:
            journal._commit("intent", {"sequence": 1, "invocation_sha256": context.invocations[0].invocation_sha256})
        blocked = self.command("resume")
        self.assertEqual(blocked.returncode, 4)
        pending = json.loads(blocked.stdout)["journal_observation"]
        resolution = self.root / "resolution.json"
        evidence = self.root / "evidence.txt"
        resolution.write_bytes(r.encode({"status": "done", "code": "operator_verified", "details": {}}))
        evidence.write_bytes(b"synthetic explicit resolution evidence\n")
        result = self.command("reconcile", ["--sequence", "1", "--intent-sha256", pending["pending_intent_sha256"],
                                            "--resolution", str(resolution), "--evidence", str(evidence)])
        self.assertEqual(result.returncode, 0, result.stderr)
        receipt = json.loads(result.stdout)
        self.assertEqual(receipt["journal_observation"]["record_count"], 3)
        self.assertEqual(receipt["deterministic_evidence"]["fragments"][1]["dispatch_state"], "not_started")
        complete = self.command("resume")
        self.assertEqual(complete.returncode, 0, complete.stderr)
        self.assertEqual(json.loads(complete.stdout)["journal_observation"]["record_count"], 5)

    def test_oversized_cli_sequence_is_identical_across_process_digit_limits(self):
        # Deliberately absent bindings/state: the sequence must reject first.
        diagnostics = []
        for limit in (640, 4300, 0):
            result = self.command("reconcile", ["--sequence", "9" * 5000,
                "--intent-sha256", "0" * 64, "--resolution", str(self.root / "missing-result"),
                "--evidence", str(self.root / "missing-evidence")], digit_limit=limit)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b"")
            self.assertEqual(json.loads(result.stderr)["error"]["code"], "receiver_integer_range")
            diagnostics.append(result.stderr)
        self.assertEqual(len(set(diagnostics)), 1)
        self.assertFalse(self.directory.exists())
        self.assertEqual(r.positive_decimal_token("9223372036854775807"), (1 << 63) - 1)
        for value in ("0", "-1", "+1", "9223372036854775808", "١"):
            with self.subTest(value=value), self.assertRaises(core.ELFError): r.positive_decimal_token(value)
