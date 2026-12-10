from dataclasses import FrozenInstanceError, replace
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from elf_protocol import ELFError, core
from elf_protocol import receiver as r
from elf_protocol.receiver_adapters import TARGET, offline_registry
from elf_protocol.receiver_identity import installed_implementation_identity
from elf_protocol.receiver_journal import Journal
from receiver_support import altered, case, prepare

ROOT = Path(__file__).resolve().parents[1]


class ReceiverTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.value = case(callback=lambda call: self.calls.append(call) or
                          r.AdapterResult("done", "verified"))

    def reject(self, value, *, raw=None, **kwargs):
        with self.assertRaises(ELFError):
            prepare(value, binding_bytes=raw, **kwargs)
        self.assertEqual(self.calls, [])

    def test_malformed_final_binding_has_zero_callbacks_and_no_context(self):
        for key, bad in (("target", "Claude Opus"), ("sequence", 1),
                         ("module_id", "FIX-01"), ("implementation_sha256", "f" * 64)):
            value = altered(self.value)
            value["binding"]["fragments"][-1][key] = bad
            with self.subTest(key=key):
                self.reject(value)

    def test_malformed_manifest_tail_and_full_plan_mutations(self):
        value = altered(self.value)
        value["manifest"] += b"{"
        self.reject(value)
        for plan in (self.value["plan"][:-1], self.value["plan"] + b" ",
                     self.value["plan"].replace(b"opaque", b"changed", 1)):
            value = altered(self.value)
            value["plan"] = plan
            value["binding"]["plan_sha256"] = r.sha256(plan)
            self.reject(value)

    def test_duplicate_missing_extra_and_reordered_fragment_bindings(self):
        for mode in ("duplicate", "missing", "extra", "reverse", "unknown_field"):
            value = altered(self.value)
            items = value["binding"]["fragments"]
            if mode == "duplicate": items[1] = items[0]
            elif mode == "missing": items.pop()
            elif mode == "extra": items.append(items[-1])
            elif mode == "reverse": items.reverse()
            else: items[-1]["guess"] = "unsupported"
            with self.subTest(mode=mode): self.reject(value)

    def test_duplicate_json_keys_and_deep_or_huge_numbers_reject(self):
        raw = r.encode(self.value["binding"])
        self.reject(self.value, raw=raw.replace(b'{"', b'{"schema":"duplicate","', 1))
        self.reject(self.value, raw=b'{' + b'"x":[' * 9 + b'0' + b']}' * 9)
        self.reject(self.value, raw=raw.replace(b'"sequence":1', b'"sequence":' + b'9' * 5000, 1))

    def test_sorted_unique_complete_captured_input_inventory(self):
        for mode in ("reverse_declaration", "duplicate_declaration", "reverse_bytes", "duplicate_bytes", "missing_bytes", "changed_bytes"):
            value = altered(self.value)
            if mode == "reverse_declaration": value["binding"]["inputs"].reverse()
            elif mode == "duplicate_declaration": value["binding"]["inputs"][1] = value["binding"]["inputs"][0]
            elif mode == "reverse_bytes": value["inputs"] = tuple(reversed(value["inputs"]))
            elif mode == "duplicate_bytes": value["inputs"] = (value["inputs"][0],) * 2
            elif mode == "missing_bytes": value["inputs"] = value["inputs"][:1]
            else: value["inputs"] = (r.InputBytes("artifact", b"different"), value["inputs"][1])
            with self.subTest(mode=mode): self.reject(value)

    def test_role_reorder_duplicate_role_same_id_and_unknown_input_reject(self):
        for mode in ("reverse", "duplicate_role", "same_id", "unknown_input"):
            value = altered(self.value)
            roles = value["binding"]["fragments"][-1]["inputs"]
            if mode == "reverse": roles.reverse()
            elif mode == "duplicate_role": roles[1]["role"] = roles[0]["role"]
            elif mode == "same_id": roles[1]["input_id"] = roles[0]["input_id"]
            else: roles[1]["input_id"] = "undeclared"
            with self.subTest(mode=mode): self.reject(value)

    def test_unused_input_and_unknown_root_field_reject(self):
        value = altered(self.value)
        value["binding"]["inputs"].append({"input_id": "unused", "bytes": 0, "sha256": r.sha256(b"")})
        value["inputs"] += (r.InputBytes("unused", b""),)
        self.reject(value)
        value = altered(self.value)
        value["binding"]["fallback"] = "artifact_bytes_v1"
        self.reject(value)

    def test_trusted_implementation_is_separate_from_expected_binding(self):
        value = altered(self.value)
        value["trusted"] = "c" * 64
        self.reject(value)
        value["binding"]["receiver_implementation_sha256"] = value["trusted"]
        changed = prepare(value)
        self.assertNotEqual(changed.context_sha256, prepare(self.value).context_sha256)

    def test_wrong_registry_implementation_and_duplicate_registry_reject(self):
        value = altered(self.value)
        value["registry"] = (replace(value["registry"][0], implementation_sha256="c" * 64),)
        self.reject(value)
        value["registry"] = self.value["registry"] * 2
        self.reject(value)

    def test_bytearray_is_rejected_and_context_is_immutable(self):
        value = altered(self.value)
        value["inputs"] = (r.InputBytes("artifact", bytearray(b"fixed artifact\n")), value["inputs"][1])
        self.reject(value)
        prepared = prepare(self.value)
        with self.assertRaises(FrozenInstanceError): prepared.plan = b"replacement"
        with self.assertRaises(TypeError): r.PreparedReceiver()

    @unittest.skipUnless(sys.platform == "linux", "Local journal profile requires Linux")
    def test_file_mutation_after_capture_cannot_change_callback_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "artifact.bin"
            path.write_bytes(b"fixed artifact\n")
            value = altered(self.value)
            value["inputs"] = (r.InputBytes("artifact", r.capture_file(path, 100)), value["inputs"][1])
            prepared = prepare(value)
            path.write_bytes(b"replacement bytes")
            with Journal.create(prepared, Path(tmp) / "journal", Path(tmp) / "anchor") as journal:
                journal.run()
            self.assertEqual([call.inputs[1].data for call in self.calls], [b"fixed artifact\n"] * 2)

    def test_zero_byte_and_inclusive_input_limits(self):
        empty = case(expected=b"", actual=b"")
        self.assertEqual(prepare(empty, limits=r.ReceiverLimits(max_input_bytes=1, max_input_file_bytes=1)).invocations[0].inputs[0].data, b"")
        exact = case(expected=b"x", actual=b"x")
        prepare(exact, limits=r.ReceiverLimits(max_input_bytes=2, max_input_file_bytes=1))
        with self.assertRaises(ELFError):
            prepare(exact, limits=r.ReceiverLimits(max_input_bytes=1, max_input_file_bytes=1))
    @unittest.skipUnless(os.name == "posix", "Regular-file capture requires POSIX flags")
    def test_zero_byte_file_capture_at_zero_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty"
            path.write_bytes(b"")
            self.assertEqual(r.capture_file(path, 0), b"")
            path.write_bytes(b"x")
            with self.assertRaises(ELFError): r.capture_file(path, 0)

    def test_exact_manifest_plan_and_binding_byte_budgets(self):
        raw = r.encode(self.value["binding"])
        limits = r.ReceiverLimits(max_manifest_bytes=len(self.value["manifest"]),
                                 max_plan_bytes=len(self.value["plan"]), max_binding_bytes=len(raw))
        prepare(self.value, limits=limits)
        for field in ("max_manifest_bytes", "max_plan_bytes", "max_binding_bytes"):
            with self.subTest(field=field):
                self.reject(self.value, limits=replace(limits, **{field: getattr(limits, field) - 1}))

    @unittest.skipUnless(os.name == "posix", "Regular-file capture requires POSIX flags")
    def test_final_symlink_fifo_and_oversized_file_do_not_supply_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "file"
            path.write_bytes(b"xx")
            link = Path(tmp) / "link"
            link.symlink_to(path)
            with self.assertRaises(OSError): r.capture_file(link, 2)
            with self.assertRaises(ELFError): r.capture_file(path, 1)
            fifo = Path(tmp) / "fifo"
            os.mkfifo(fifo)
            with self.assertRaises(ELFError): r.capture_file(fifo, 2)

    def test_raw_binding_formatting_intentionally_changes_context(self):
        canonical = prepare(self.value)
        pretty = prepare(self.value, binding_bytes=json.dumps(self.value["binding"], indent=2).encode())
        self.assertEqual(canonical.bindings_canonical, pretty.bindings_canonical)
        self.assertNotEqual(canonical.context_sha256, pretty.context_sha256)
        self.assertNotEqual(canonical.invocations[0].invocation_sha256, pretty.invocations[0].invocation_sha256)

    @unittest.skipUnless(os.name == "posix", "Installed-source capture requires POSIX flags")
    def test_builtin_target_has_only_the_explicit_verification_contract(self):
        registry = offline_registry()
        value = altered(self.value)
        value["registry"] = registry
        self.reject(value)
        self.assertEqual(registry[0].target, TARGET)
        for expected, actual, status in ((b"", b"", "done"), (b"x", b"y", "blocked")):
            inputs = (r.BoundInput("expected", "expected", expected, r.sha256(expected)),
                      r.BoundInput("artifact", "artifact", actual, r.sha256(actual)))
            call = r.Invocation(1, "VERIFY-01", TARGET, registry[0].adapter_id,
                                registry[0].implementation_sha256, inputs, "b" * 64, "c" * 64)
            self.assertEqual(registry[0].callback(call).status, status)

    @unittest.skipUnless(os.name == "posix", "Installed-source capture requires POSIX flags")
    def test_installed_identity_is_stable_and_contains_the_execution_sources(self):
        identity = installed_implementation_identity()
        self.assertEqual(identity, installed_implementation_identity())
        self.assertEqual(len(identity), 64)

    def test_hash_seed_context_and_integer_digit_limit_rejection_are_stable(self):
        program = "from receiver_support import case,prepare; print(prepare(case()).context_sha256)"
        outputs = []
        for seed in ("0", "1"):
            env = dict(os.environ, PYTHONHASHSEED=seed, PYTHONPATH=str(ROOT / "tests") + os.pathsep + str(ROOT))
            result = subprocess.run([sys.executable, "-B", "-c", program], cwd=ROOT, env=env,
                                    capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            outputs.append(result.stdout)
        self.assertEqual(outputs[0], outputs[1])
        code = "import sys; from elf_protocol.receiver import decode; from elf_protocol import ELFError\ntry: decode(sys.stdin.buffer.read(),10000)\nexcept ELFError as e: print(e.code)"
        errors = []
        for limit in (640, 4300, 0):
            result = subprocess.run([sys.executable, "-X", f"int_max_str_digits={limit}", "-B", "-c", code],
                                    input=b'{"n":' + b"9" * 5000 + b"}", cwd=ROOT,
                                    capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            errors.append(result.stdout)
        self.assertEqual(set(errors), {b"receiver_integer_range\n"})
