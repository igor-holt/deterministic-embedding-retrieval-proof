"""Native packaging/admission controls. No test invokes a container engine."""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from elf_protocol import core, notion_receiver as nr, receiver as r
from elf_protocol import receiver_identity as identity, receiver_journal as j
from elf_protocol.receiver_adapters import TARGET
from notion_receiver_support import build, fixture, pending, prepare, write_case

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("elf_podman_test_runner", ROOT / "scripts/podman.py")
p = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = p
SPEC.loader.exec_module(p)
IMAGE = "sha256:" + "1" * 64  # Synthetic argument only; never an asserted image.
BASE = "registry.example/fixture/python@sha256:" + "2" * 64


def state_bytes(*parents):
    return {(index, str(path.relative_to(parent))): path.read_bytes()
            for index, parent in enumerate(parents) for path in parent.rglob("*") if path.is_file()}


@unittest.skipUnless(sys.platform == "linux", "The receiver deployment profile is Linux-local")
class PodmanReceiverAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="elf-podman-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "inputs with spaces"
        self.source.mkdir(mode=0o700)
        self.case = build(fixture(blocked=True))
        paths = write_case(self.source, self.case)
        self.options = dict(zip(("snapshot", "manifest", "plan", "bindings"), paths))
        self.jp, self.ap = self.root / "journal-parent", self.root / "anchor-parent"
        self.jp.mkdir(mode=0o700)
        self.ap.mkdir(mode=0o700)

    def options_for(self, operation, **changes):
        values = dict(self.options)
        if operation == "identity":
            values.clear()
        if operation == "bind":
            values.pop("bindings")
        if operation in p.STATE_OPERATIONS:
            values.update(journal_parent=str(self.jp), anchor_parent=str(self.ap))
        if operation == "result":
            values["sequence"] = "1"
        values.update(changes)
        return values

    def command(self, operation="preflight", **changes):
        return p.receiver_command(IMAGE, "notion", operation, 512,
                                  **self.options_for(operation, **changes))

    def cli_args(self, operation="preflight", **changes):
        args = ["receiver", "--image", IMAGE, "--profile", "notion", "--operation", operation,
                "--memory-mib", "512"]
        for name, value in self.options_for(operation, **changes).items():
            args += ["--" + name.replace("_", "-"), str(value)]
        return args

    def completed(self):
        with nr.NotionJournal.create(prepare(self.case), self.jp / "session", self.ap / "committed.json") as journal:
            return journal.run()

    def unresolved(self):
        value = prepare(self.case)
        with nr.NotionJournal.create(value, self.jp / "session", self.ap / "committed.json") as journal:
            intent = pending(journal)
        return value, intent

    def assert_no_engine(self, arguments):
        with mock.patch.object(p, "rootless_podman") as engine, mock.patch.object(p.subprocess, "run") as process:
            with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
                code = p.main(arguments)
        self.assertEqual(code, 2)
        engine.assert_not_called()
        process.assert_not_called()

    def test_identity_has_fixed_cli_and_no_mounts(self):
        for profile, script in p.RECEIVER_SCRIPTS.items():
            command = p.receiver_command(IMAGE, profile, "identity", 256)
            self.assertEqual(command[-3:], [IMAGE, script, "identity"])
            self.assertNotIn("--mount", command)

    def test_complete_host_admission_does_not_open_journals(self):
        with mock.patch.object(j.Journal, "create") as create, mock.patch.object(j.Journal, "resume") as resume:
            for operation in ("bind", "result", "preflight"):
                command = self.command(operation)
                self.assertNotIn("--journal", command)
                self.assertTrue(all("ro=true" in command[i + 1] for i, arg in enumerate(command) if arg == "--mount"))
        create.assert_not_called()
        resume.assert_not_called()
        self.assertEqual(list(self.jp.iterdir()), [])
        self.assertEqual(list(self.ap.iterdir()), [])

    def test_create_mounts_only_dedicated_writable_parents(self):
        command = self.command("create")
        mounts = [command[i + 1] for i, value in enumerate(command) if value == "--mount"]
        self.assertEqual(len(mounts), 6)
        self.assertEqual(sum("ro=true" in mount for mount in mounts), 4)
        self.assertEqual(sum("ro=false" in mount for mount in mounts), 2)
        self.assertTrue(all("bind-nonrecursive" in mount and "bind-propagation=rprivate" in mount for mount in mounts))
        self.assertIn(f"src={self.jp},dst=/journal-parent,ro=false", mounts[-2])
        self.assertIn(f"src={self.ap},dst=/anchor-parent,ro=false", mounts[-1])
        self.assertEqual(command[-4:], ["--journal", "/journal-parent/session", "--anchor", "/anchor-parent/committed.json"])
        self.assertEqual(state_bytes(self.jp, self.ap), {})

    def test_inspect_and_resume_require_writable_parent_mounts_without_host_writes(self):
        self.completed()
        before = state_bytes(self.jp, self.ap)
        with mock.patch.object(j.Journal, "create") as create, mock.patch.object(j.Journal, "resume") as resume:
            for operation in ("inspect", "resume"):
                command = self.command(operation)
                self.assertEqual(sum("ro=false" in value for value in command), 2)
        create.assert_not_called()
        resume.assert_not_called()
        self.assertEqual(state_bytes(self.jp, self.ap), before)

    def test_hardening_is_preserved_with_explicit_memory(self):
        required = {"--remote=false", "--default-mounts-file=/dev/null", "--rm", "--pull=never",
            "--restart=no", "--log-driver=none", "--no-healthcheck", "--network=none", "--http-proxy=false", "--read-only",
            "--read-only-tmpfs=false", "--image-volume=ignore", "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--pids-limit=64", "--memory=512m", "--cpus=1", "--user=65532:65532",
            "--userns=keep-id:uid=65532,gid=65532", "--ipc=none", "--pid=private", "--uts=private",
            "--workdir=/opt/elf", "--unsetenv-all", "--entrypoint=python3", "--env=PYTHONHASHSEED=0"}
        command = self.command()
        self.assertTrue(required <= set(command))
        self.assertNotIn("--privileged", command)
        self.assertNotIn("--security-opt=label=disable", command)
        self.assertEqual(command[0], "podman")

    def test_memory_budget_is_required_bounded_and_not_inferred(self):
        for value in (255, 2049, True, 512.0, "512"):
            with self.subTest(value=value), self.assertRaises(p.RunnerError):
                p.receiver_command(IMAGE, "notion", "identity", value)
        for value in (256, 2048):
            self.assertIn(f"--memory={value}m", p.receiver_command(IMAGE, "notion", "identity", value))
        args = self.cli_args()
        del args[args.index("--memory-mib"):args.index("--memory-mib") + 2]
        self.assert_no_engine(args)

    def test_large_decimal_memory_and_sequence_tokens_fail_before_engine(self):
        for option, operation in (("--memory-mib", "preflight"), ("--sequence", "result")):
            args = self.cli_args(operation)
            args[args.index(option) + 1] = "9" * 5000
            self.assert_no_engine(args)

    def test_profile_operation_and_argument_injection_rejected(self):
        for profile, operation in (("unregistered", "preflight"), ("artifact", "result"), ("notion", "shell")):
            with self.assertRaises(p.RunnerError):
                p.receiver_command(IMAGE, profile, operation, 512)
        self.assert_no_engine(self.cli_args() + ["--entrypoint", "/bin/sh"])
        for operation in ("bind", "result", "preflight"):
            self.assert_no_engine(self.cli_args(operation, journal_parent=str(self.jp), anchor_parent=str(self.ap)))

    def test_invalid_final_binding_and_changed_source_reject_before_subprocess(self):
        original = Path(self.options["bindings"]).read_bytes()
        binding = json.loads(original)
        binding["fragments"][-1]["inputs"][0]["input_id"] = "missing"
        Path(self.options["bindings"]).write_bytes(r.encode(binding))
        self.assert_no_engine(self.cli_args("create"))
        Path(self.options["bindings"]).write_bytes(original)
        path = Path(self.options["snapshot"])
        path.write_bytes(b" " + path.read_bytes())
        self.assert_no_engine(self.cli_args("create"))
        self.assertEqual(state_bytes(self.jp, self.ap), {})

    def test_malformed_snapshot_tail_and_full_plan_change_reject(self):
        source = fixture(blocked=True)
        del source["entities"][-1]["revision"]
        Path(self.options["snapshot"]).write_bytes(r.encode(source))
        self.assert_no_engine(self.cli_args("create"))
        Path(self.options["snapshot"]).write_bytes(self.case["source"])
        Path(self.options["plan"]).write_bytes(self.case["plan"] + b" ")
        self.assert_no_engine(self.cli_args("create"))

    def test_oversize_files_reject_without_reading_or_engine(self):
        for name, limit in (("snapshot", 16 << 20), ("manifest", 8 << 20), ("plan", 64 << 20), ("bindings", 4 << 20)):
            with self.subTest(name=name):
                path = self.root / (name + ".oversize")
                with path.open("wb") as stream:
                    stream.truncate(limit + 1)
                with mock.patch.object(r, "capture_file", wraps=r.capture_file) as capture:
                    self.assert_no_engine(self.cli_args("create", **{name: str(path)}))
                    self.assertFalse(any(call.args[0] == path for call in capture.call_args_list))

    def test_symlink_final_and_ancestor_paths_are_rejected(self):
        link = self.root / "linked-manifest"
        link.symlink_to(self.options["manifest"])
        self.assert_no_engine(self.cli_args(manifest=str(link)))
        linked_dir = self.root / "linked-inputs"
        linked_dir.symlink_to(self.source, target_is_directory=True)
        self.assert_no_engine(self.cli_args(manifest=str(linked_dir / "manifest.jsonl")))
        state_link = self.root / "linked-state"
        state_link.symlink_to(self.jp, target_is_directory=True)
        self.assert_no_engine(self.cli_args("create", journal_parent=str(state_link)))

    def test_hardlinked_inputs_are_rejected(self):
        linked = self.root / "hardlinked-manifest"
        os.link(self.options["manifest"], linked)
        self.assert_no_engine(self.cli_args(manifest=str(linked)))

    def test_fifo_directory_unsafe_delimiters_and_traversal_are_rejected(self):
        fifo = self.root / "fifo"
        os.mkfifo(fifo)
        for value in (str(fifo), str(self.source), "bad,path", "bad:path", 'bad"path', "bad\\path", "bad\npath", "bad\x7fpath", str(self.source / ".." / "inputs with spaces" / "manifest.jsonl")):
            with self.subTest(path_kind=value), self.assertRaises(p.RunnerError):
                self.command(manifest=value)

    def test_overlapping_parent_aliases_are_rejected(self):
        self.assert_no_engine(self.cli_args("create", anchor_parent=str(self.jp)))
        self.assert_no_engine(self.cli_args("create", anchor_parent=str(self.jp / ".")))
        nested = self.jp / "nested"
        nested.mkdir(mode=0o700)
        self.assert_no_engine(self.cli_args("create", anchor_parent=str(nested)))

    def test_nested_state_mounts_reject_even_when_ismount_reports_false(self):
        self.completed()
        before = state_bytes(self.jp, self.ap)
        for point in (self.jp / "session", self.jp / "session/journal.jsonl", self.ap / "committed.json"):
            raw = b"50 1 0:1 / " + os.fsencode(point).replace(b" ", b"\\040") + b" rw - tmpfs tmpfs rw\n"
            with mock.patch.object(p, "_mountinfo", return_value=raw), mock.patch.object(p.os.path, "ismount", return_value=False):
                self.assert_no_engine(self.cli_args("inspect"))
        self.assertEqual(state_bytes(self.jp, self.ap), before)

    def test_mount_inventory_bounds_missing_metadata_and_escapes_fail_closed(self):
        root = b"1 1 0:1 / / rw - tmpfs tmpfs rw\n"
        invalid = (b"", root[:-1], b"x" * (p.MOUNTINFO_LIMIT + 1),
                   root * (p.MOUNTINFO_MAX_MOUNTS + 1), b"invalid\n",
                   b"1 1 0:1 / /bad\\999 rw - tmpfs tmpfs rw\n")
        for raw in invalid:
            with mock.patch.object(p, "_mountinfo", return_value=raw):
                self.assert_no_engine(self.cli_args("create"))
        with mock.patch.object(p, "_mountinfo", side_effect=OSError("synthetic mountinfo failure")):
            self.assert_no_engine(self.cli_args("create"))
        self.assertEqual(state_bytes(self.jp, self.ap), {})

    def test_mount_inventory_decodes_spaces_and_does_not_confuse_siblings(self):
        parent = self.root / "parent with spaces"
        encoded = os.fsencode(parent).replace(b" ", b"\\040")
        for point in (encoded, encoded + b"-sibling/child"):
            raw = b"50 1 0:1 / " + point + b" rw shared:7 - tmpfs tmpfs rw\n"
            with mock.patch.object(p, "_mountinfo", return_value=raw):
                p._no_submounts((parent,))
        raw = b"50 1 0:1 / " + encoded + b"/child rw - tmpfs tmpfs rw\n"
        with mock.patch.object(p, "_mountinfo", return_value=raw), self.assertRaises(p.RunnerError):
            p._no_submounts((parent,))

    def test_writable_parent_cannot_expose_inputs_or_source_repository(self):
        self.assert_no_engine(self.cli_args("create", journal_parent=str(self.source)))
        installation = self.root / "installation"
        installation.mkdir(mode=0o700)
        (installation / "elf").mkdir(mode=0o700)
        with mock.patch.object(p, "REPOSITORY_ROOT", installation / "elf"):
            self.assert_no_engine(self.cli_args("create", journal_parent=str(installation)))
            nested = installation / "state"
            nested.mkdir(mode=0o700)
            self.assert_no_engine(self.cli_args("create", journal_parent=str(nested)))

    def test_state_parent_must_be_existing_private_and_caller_owned(self):
        public = self.root / "nonprivate"
        public.mkdir(mode=0o755)
        for path in (public, self.root / "missing"):
            self.assert_no_engine(self.cli_args("create", journal_parent=str(path)))
        with mock.patch.object(p.os, "geteuid", return_value=os.geteuid() + 1):
            self.assert_no_engine(self.cli_args("create"))

    def test_existing_state_is_never_recreated_or_erased(self):
        self.completed()
        before = state_bytes(self.jp, self.ap)
        self.assert_no_engine(self.cli_args("create"))
        self.assertEqual(state_bytes(self.jp, self.ap), before)

    def test_missing_or_uncertain_state_rejects_without_repair(self):
        self.assert_no_engine(self.cli_args("resume"))
        self.completed()
        (self.ap / "committed.json.next").write_bytes(b"uncertain anchor bytes")
        before = state_bytes(self.jp, self.ap)
        self.assert_no_engine(self.cli_args("inspect"))
        self.assertEqual(state_bytes(self.jp, self.ap), before)

    def test_state_symlinks_hardlinks_and_oversize_journal_reject(self):
        self.completed()
        path = self.jp / "session/journal.jsonl"
        original = path.read_bytes()
        link = self.root / "journal-copy"
        os.link(path, link)
        self.assert_no_engine(self.cli_args("inspect"))
        link.unlink()
        with path.open("wb") as stream:
            stream.truncate((96 << 20) + 1)
        self.assert_no_engine(self.cli_args("inspect"))
        path.write_bytes(original)
        path.unlink()
        path.symlink_to(self.options["manifest"])
        self.assert_no_engine(self.cli_args("inspect"))

    def test_empty_nonstate_source_directory_is_not_mounted(self):
        command = self.command("preflight")
        mounts = [command[i + 1] for i, arg in enumerate(command) if arg == "--mount"]
        self.assertTrue(all(f"src={self.source}," not in mount for mount in mounts))
        self.assertEqual(len(mounts), 4)

    def test_exact_notion_reconciliation_preserves_pending_state(self):
        prepared, intent = self.unresolved()
        resolution, evidence = self.root / "resolution.json", self.root / "evidence.bin"
        evidence.write_bytes(b"Explicit operator evidence for the captured synthetic input.")
        result = prepared.expected_result(1)
        resolution.write_bytes(r.encode(replace(result, status="done", code="notion_capture_verified").as_record()))
        options = dict(sequence="1", intent_sha256=intent, resolution=str(resolution), evidence=str(evidence))
        before = state_bytes(self.jp, self.ap)
        self.assert_no_engine(self.cli_args("reconcile", **options))
        self.assertEqual(state_bytes(self.jp, self.ap), before)
        resolution.write_bytes(r.encode(result.as_record()))
        command = self.command("reconcile", **options)
        self.assertIn("/input/resolution.json", command)
        self.assertIn("/input/evidence.bin", command)
        self.assertEqual(sum("ro=false" in arg for arg in command), 2)
        self.assertEqual(state_bytes(self.jp, self.ap), before)

    def test_reconciliation_requires_nonempty_bounded_evidence_and_exact_sequence(self):
        prepared, intent = self.unresolved()
        resolution, evidence = self.root / "resolution.json", self.root / "evidence.bin"
        resolution.write_bytes(r.encode(prepared.expected_result(1).as_record()))
        evidence.write_bytes(b"")
        options = dict(sequence="1", intent_sha256=intent, resolution=str(resolution), evidence=str(evidence))
        self.assert_no_engine(self.cli_args("reconcile", **options))
        evidence.write_bytes(b"reviewed")
        for key, value in (("sequence", "0"), ("sequence", "4"), ("intent_sha256", "invalid")):
            self.assert_no_engine(self.cli_args("reconcile", **dict(options, **{key: value})))

    def test_exit_statuses_are_forwarded_once_and_host_state_is_preserved(self):
        self.unresolved()
        before = state_bytes(self.jp, self.ap)
        for code in (4, 5, 125, 137):
            with self.subTest(code=code), mock.patch.object(p, "rootless_podman", return_value="/verified/podman") as probe:
                with mock.patch.object(p.subprocess, "run", return_value=subprocess.CompletedProcess([], code)) as execute:
                    self.assertEqual(p.main(self.cli_args("resume")), code)
            probe.assert_called_once()
            execute.assert_called_once()
            self.assertFalse(execute.call_args.kwargs["check"])
            self.assertNotIn("shell", execute.call_args.kwargs)
            self.assertEqual(state_bytes(self.jp, self.ap), before)

    def test_engine_failure_preserves_state_and_environment_is_filtered(self):
        self.completed()
        before = state_bytes(self.jp, self.ap)
        with mock.patch.dict(os.environ, {"CONTAINER_HOST": "untrusted", "HTTP_PROXY": "untrusted", "PYTHONPATH": "untrusted"}):
            with mock.patch.object(p, "rootless_podman", return_value="/verified/podman"):
                with mock.patch.object(p.subprocess, "run", side_effect=OSError("synthetic engine failure")) as execute:
                    with redirect_stderr(io.StringIO()):
                        self.assertEqual(p.main(self.cli_args("inspect")), 2)
        self.assertFalse({"CONTAINER_HOST", "HTTP_PROXY", "PYTHONPATH"} & execute.call_args.kwargs["env"].keys())
        self.assertEqual(state_bytes(self.jp, self.ap), before)

    def test_fresh_process_dry_run_admits_without_podman_or_state(self):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/podman.py"),
            *self.cli_args("create"), "--dry-run"], capture_output=True, timeout=20,
            env=dict(os.environ, PATH=""))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        record = json.loads(result.stdout)
        self.assertTrue(record["dry_run"])
        self.assertFalse(record["rootless_checked"])
        self.assertEqual(state_bytes(self.jp, self.ap), {})


@unittest.skipUnless(sys.platform == "linux", "The receiver deployment profile is Linux-local")
class PodmanArtifactAndPackagingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="elf-podman-layout-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def artifact_case(self, *, different=False):
        manifest = b"".join(r.encode({"schema": core.SCHEMA, "module_id": f"ART-{i:02d}",
            "vector_type": "artifact_verification", "status": "CRYSTALLINE",
            "directive": f"AV-{i:02d} for {TARGET}: Verify the explicitly bound artifact bytes."}) for i in (1, 2))
        (self.root / "manifest.jsonl").write_bytes(manifest)
        (self.root / "plan.json").write_bytes(core.plan_bytes(core.load_manifest(manifest)))
        (self.root / "expected.bin").write_bytes(b"fixed expected bytes\n")
        (self.root / "artifact.bin").write_bytes(b"changed actual bytes\n" if different else b"fixed expected bytes\n")
        options = {"manifest": str(self.root / "manifest.jsonl"), "plan": str(self.root / "plan.json"),
            "inputs": ["artifact=" + str(self.root / "artifact.bin"), "expected=" + str(self.root / "expected.bin")]}
        assignments = ["ART-01=expected,artifact", "ART-02=expected,artifact"]
        command = [sys.executable, "-B", str(ROOT / "scripts/elf_receiver.py"), "bind", options["manifest"], options["plan"]]
        for value in options["inputs"]: command += ["--input", value]
        for value in assignments: command += ["--fragment", value]
        result = subprocess.run(command, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        (self.root / "bindings.json").write_bytes(result.stdout)
        return options, assignments

    def test_artifact_bind_and_preflight_accept_native_cli_bindings(self):
        options, assignments = self.artifact_case()
        bind = p.receiver_command(IMAGE, "artifact", "bind", 512, **options, fragments=assignments)
        self.assertEqual(bind.count("--fragment"), 2)
        self.assertEqual(bind.count("--input"), 2)
        result = p.receiver_command(IMAGE, "artifact", "preflight", 512,
            **options, bindings=str(self.root / "bindings.json"))
        self.assertNotIn("--journal", result)
        self.assertEqual(result.count("--mount"), 5)

    def test_artifact_order_duplicate_ids_and_source_aliases_reject(self):
        options, assignments = self.artifact_case()
        for inputs in (list(reversed(options["inputs"])), [options["inputs"][0]] * 2,
                       ["artifact=" + str(self.root / "expected.bin"), options["inputs"][1]]):
            with self.assertRaises((p.RunnerError, core.ELFError)):
                p.receiver_command(IMAGE, "artifact", "bind", 512, **dict(options, inputs=inputs), fragments=assignments)

    def test_artifact_missing_and_reordered_fragment_assignments_reject(self):
        options, assignments = self.artifact_case()
        for fragments in ([], assignments[:1], list(reversed(assignments))):
            with self.assertRaises((p.RunnerError, core.ELFError)):
                p.receiver_command(IMAGE, "artifact", "bind", 512, **options, fragments=fragments)

    def test_artifact_aggregate_capture_budget_is_applied_before_engine(self):
        options, assignments = self.artifact_case()
        limit = replace(r.DEFAULT_LIMITS, max_input_bytes=39)
        with mock.patch.object(r, "DEFAULT_LIMITS", limit):
            with self.assertRaises((p.RunnerError, core.ELFError)):
                p.receiver_command(IMAGE, "artifact", "bind", 512, **options, fragments=assignments)

    def test_artifact_reconciliation_requires_recomputed_byte_verdict(self):
        options, _assignments = self.artifact_case(different=True)
        jp, ap = self.root / "journal-parent", self.root / "anchor-parent"
        jp.mkdir(mode=0o700); ap.mkdir(mode=0o700)
        data = tuple(r.InputBytes(name, Path(path).read_bytes()) for name, path in
                     (value.split("=", 1) for value in options["inputs"]))
        prepared = r.preflight(Path(options["manifest"]).read_bytes(), Path(options["plan"]).read_bytes(),
            (self.root / "bindings.json").read_bytes(), data, p.offline_registry(),
            trusted_implementation_sha256=identity.installed_implementation_identity())
        with j.Journal.create(prepared, jp / "session", ap / "committed.json") as journal:
            with journal._operation():
                journal._commit("intent", {"sequence": 1, "invocation_sha256": prepared.invocations[0].invocation_sha256})
            intent = journal.receipt()["journal_observation"]["pending_intent_sha256"]
        result = prepared.adapters[0].callback(prepared.invocations[0])
        resolution, evidence = self.root / "resolution.json", self.root / "evidence.bin"
        evidence.write_bytes(b"Explicit evidence")
        resolution.write_bytes(r.encode(replace(result, status="done", code="artifact_bytes_equal").as_record()))
        extra = dict(bindings=str(self.root / "bindings.json"), journal_parent=str(jp), anchor_parent=str(ap),
            sequence="1", intent_sha256=intent, resolution=str(resolution), evidence=str(evidence))
        before = state_bytes(jp, ap)
        with self.assertRaises(p.RunnerError):
            p.receiver_command(IMAGE, "artifact", "reconcile", 512, **options, **extra)
        resolution.write_bytes(r.encode(result.as_record()))
        command = p.receiver_command(IMAGE, "artifact", "reconcile", 512, **options, **extra)
        self.assertIn("/input/resolution.json", command)
        self.assertEqual(state_bytes(jp, ap), before)

    def test_build_and_planner_keep_explicit_local_no_fetch_policy(self):
        command = p.build_command(BASE)
        self.assertTrue({"--remote=false", "--default-mounts-file=/dev/null", "--pull=never", "--network=none", "--http-proxy=false"} <= set(command))
        self.assertEqual(command[-1], str(ROOT))
        path = self.root / "manifest.jsonl"; path.write_bytes(b"fixture")
        planned = p.plan_command(IMAGE, str(path))
        self.assertIn("--memory=256m", planned)
        self.assertEqual(planned[-4:], ["-m", "elf_protocol", "plan", "/input/manifest.jsonl"])
        for bad in ("python:latest", "python@sha256:" + "1" * 64, "sha256:abcd"):
            with self.assertRaises(p.RunnerError): p.require_pinned_image(bad, allow_local_id=True)

    def test_rootless_probe_rejects_missing_rootful_remote_and_ambiguous_engines(self):
        with mock.patch.object(p.shutil, "which", return_value=None), mock.patch.object(p.subprocess, "run") as probe:
            with self.assertRaises(p.RunnerError): p.rootless_podman({})
            probe.assert_not_called()
        for host in ({}, {"security": {"rootless": False}, "serviceIsRemote": False},
                     {"security": {"rootless": True}, "serviceIsRemote": True},
                     {"security": {"rootless": 1}, "serviceIsRemote": False}):
            with mock.patch.object(p.shutil, "which", return_value="/fake/podman"), mock.patch.object(p.os, "geteuid", return_value=1000):
                result = subprocess.CompletedProcess([], 0, json.dumps({"host": host}), "")
                with mock.patch.object(p.subprocess, "run", return_value=result):
                    with self.assertRaises(p.RunnerError): p.rootless_podman({})

    def test_rootless_probe_ignores_unrelated_numbers_without_conversion(self):
        token = "1" * 5000
        prefix = '{"host":{"security":{"rootless":true},"serviceIsRemote":false},"unused":'
        original = sys.get_int_max_str_digits()
        try:
            for limit in (640, 4300, 0):
                sys.set_int_max_str_digits(limit)
                for number in (token, "-" + token, "1e" + token, "1.25"):
                    with self.subTest(limit=limit, number_prefix=number[:8]):
                        result = subprocess.CompletedProcess([], 0, prefix + number + "}", "")
                        with mock.patch.object(p.shutil, "which", return_value="/fake/podman"), \
                             mock.patch.object(p.os, "geteuid", return_value=1000), \
                             mock.patch.object(p.subprocess, "run", return_value=result) as probe:
                            self.assertEqual(p.rootless_podman({}), "/fake/podman")
                            probe.assert_called_once()
                            self.assertEqual(probe.call_args.args[0],
                                             ["/fake/podman", "--remote=false", "info", "--format=json"])
        finally:
            sys.set_int_max_str_digits(original)

    def test_rootless_probe_numeric_policy_rejects_invalid_flags_and_json(self):
        def flags(rootless="true", remote="false"):
            return ('{"host":{"security":{"rootless":' + rootless
                    + '},"serviceIsRemote":' + remote + '}}')

        token = "1" * 5000
        cases = [("rootful", flags("false")), ("remote", flags(remote="true")),
                 ("numeric_rootless", flags("1")), ("numeric_remote", flags(remote="0")),
                 ("long_numeric_flag", flags(token)), ("float_flag", flags("1.0")),
                 ("string_flag", flags('"true"')), ("null_flag", flags("null")),
                 ("malformed_tail", flags() + " {}"), ("missing_close", flags()[:-1]),
                 ("nonobject_host", '{"host":[]}')]
        for name, number in (("nan", "NaN"), ("infinity", "Infinity"),
                             ("negative_infinity", "-Infinity"),
                             ("leading_zero", "0" + token)):
            cases.append((name, flags()[:-1] + ',"unused":' + number + '}'))
        original = sys.get_int_max_str_digits()
        try:
            for limit in (640, 4300, 0):
                sys.set_int_max_str_digits(limit)
                for name, raw in cases:
                    with self.subTest(limit=limit, case=name):
                        result = subprocess.CompletedProcess([], 0, raw, "")
                        with mock.patch.object(p.shutil, "which", return_value="/fake/podman"), \
                             mock.patch.object(p.os, "geteuid", return_value=1000), \
                             mock.patch.object(p.subprocess, "run", return_value=result) as probe:
                            with self.assertRaises(p.RunnerError):
                                p.rootless_podman({})
                            probe.assert_called_once()
        finally:
            sys.set_int_max_str_digits(original)

    def test_rootless_probe_numeric_parser_does_not_mask_engine_failures(self):
        for error in (OSError("synthetic probe failure"),
                      subprocess.TimeoutExpired(["synthetic"], 15)):
            with self.subTest(error=type(error).__name__), \
                 mock.patch.object(p.shutil, "which", return_value="/fake/podman"), \
                 mock.patch.object(p.os, "geteuid", return_value=1000), \
                 mock.patch.object(p.subprocess, "run", side_effect=error) as probe:
                with self.assertRaisesRegex(p.RunnerError, "could not inspect local rootless Podman"):
                    p.rootless_podman({})
                probe.assert_called_once()
        result = subprocess.CompletedProcess([], 7, "malformed irrelevant stdout", "probe failed")
        with mock.patch.object(p.shutil, "which", return_value="/fake/podman"), \
             mock.patch.object(p.os, "geteuid", return_value=1000), \
             mock.patch.object(p.subprocess, "run", return_value=result) as probe:
            with self.assertRaisesRegex(p.RunnerError, "Podman info failed"):
                p.rootless_podman({})
            probe.assert_called_once()

    def test_container_recipe_and_context_allow_only_the_required_scripts(self):
        content = (ROOT / "Containerfile").read_text()
        self.assertIn("COPY --chown=65532:65532 scripts/elf_receiver.py scripts/elf_notion_receiver.py /opt/elf/scripts/", content)
        self.assertNotIn("RUN ", content)
        patterns = (ROOT / ".containerignore").read_text().splitlines()
        allowed = {line for line in patterns if line.startswith("!scripts")}
        self.assertEqual(allowed, {"!scripts", "!scripts/elf_receiver.py", "!scripts/elf_notion_receiver.py"})
        self.assertLess(patterns.index("!scripts"), patterns.index("scripts/**"))
        for name in ("!scripts/elf_receiver.py", "!scripts/elf_notion_receiver.py"):
            self.assertLess(patterns.index("scripts/**"), patterns.index(name))

    def test_staged_image_layout_identifies_both_unmodified_receivers(self):
        staged = self.root / "image-layout"
        shutil.copytree(ROOT / "elf_protocol", staged / "elf_protocol", ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"))
        (staged / "scripts").mkdir()
        for name in ("elf_receiver.py", "elf_notion_receiver.py"):
            shutil.copyfile(ROOT / "scripts" / name, staged / "scripts" / name)
        for script, key, expected in (("elf_receiver.py", "receiver_implementation_sha256", identity.installed_implementation_identity()),
                                       ("elf_notion_receiver.py", "adapter_implementation_sha256", nr.installed_implementation_identity())):
            result = subprocess.run([sys.executable, "-B", str(staged / "scripts" / script), "identity"],
                cwd=staged, capture_output=True, timeout=15, env=dict(os.environ, PYTHONPATH=""))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)[key], expected)
        (staged / "scripts/elf_receiver.py").unlink()
        failed = subprocess.run([sys.executable, "-B", str(staged / "scripts/elf_notion_receiver.py"), "identity"],
            cwd=staged, capture_output=True, timeout=15)
        self.assertEqual(failed.returncode, 3)
        self.assertEqual(failed.stdout, b"")


if __name__ == "__main__":
    unittest.main()
