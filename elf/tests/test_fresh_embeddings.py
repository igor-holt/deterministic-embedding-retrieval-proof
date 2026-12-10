"""Fresh inference boundary tests; numeric fixtures do not run a model."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import verify_fresh_embeddings as fresh
from scripts.verify_hf_archive import ArchiveError, FilePin

try:
    import numpy as np
except ImportError:
    np = None

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/verify_fresh_embeddings.py"


def run_cli(*args: str, optimized: bool = False) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-S", "-B", *(["-O"] if optimized else []),
                           str(SCRIPT), *args], capture_output=True, check=False, timeout=15)


class StructuralTests(unittest.TestCase):
    def test_help_without_numpy(self) -> None:
        result = run_cli("--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn(b"NumPy is an optional dependency", result.stdout)
        self.assertEqual(result.stderr, b"")

    def test_options_reject_before_any_input_or_dependency(self) -> None:
        for args in (("--batch", "0"), ("--batch", "33"), ("--batch", "nan"),
                     ("--order", "shuffled"), ("--selection", "all-private-pages")):
            with self.subTest(args=args):
                result = run_cli("/missing-engine", "/missing-model", "/missing-corpus",
                                 "/missing-archive", "--batch", "32", "--order", "forward",
                                 "--selection", "full", *args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertEqual(json.loads(result.stderr)["error"]["code"], "invalid_arguments")

    def test_boolean_batch_is_not_an_integer_option(self) -> None:
        with self.assertRaises(ArchiveError) as caught:
            fresh._options(True, "forward", "full")
        self.assertEqual(caught.exception.code, "invalid_arguments")

    def test_optimized_python_is_rejected_before_input(self) -> None:
        result = run_cli("/missing-engine", "/missing-model", "/missing-corpus", "/missing-archive",
                         "--batch", "32", "--order", "forward", "--selection", "full", optimized=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(json.loads(result.stderr)["error"]["code"], "optimized_runtime")

    def test_missing_input_has_bounded_diagnostic_without_numpy(self) -> None:
        result = run_cli("/missing-engine", "/missing-model", "/missing-corpus", "/missing-archive",
                         "--batch", "32", "--order", "forward", "--selection", "full")
        self.assertEqual(result.returncode, 3)
        self.assertEqual(result.stdout, b"")
        error = json.loads(result.stderr)["error"]
        self.assertEqual(error["code"], "io_error")
        self.assertEqual(error["file"], "exact_embed.py")
        self.assertNotIn("/missing-engine", result.stderr.decode())

    def test_identity_checks_precede_import_and_inference(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first = fresh.ENGINE_PINS[0]
            (root / first.name).write_bytes(b"x" * first.size)
            with patch.object(fresh, "_execute") as execute, patch.object(fresh.archive, "_numpy") as numpy:
                with self.assertRaises(ArchiveError) as caught:
                    fresh.replay(root, root, root / "corpus", root / "archive",
                                 batch=1, order="forward", selection="probe")
                execute.assert_not_called()
                numpy.assert_not_called()
        self.assertEqual(caught.exception.code, "hash_mismatch")

    def test_last_input_failure_prevents_prefix_execution(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def fixture(name: str, raw: bytes) -> FilePin:
                (root / name).write_bytes(raw)
                return FilePin(name, len(raw), hashlib.sha256(raw).hexdigest())
            engine = fixture("exact_embed.py", b"raise RuntimeError('must not execute')\n")
            model = fixture("model", b"model-fixture")
            corpus = fixture("corpus", b'{"chunks":[]}')
            bad = fixture("archive", b"archive-fixture")
            (root / "archive").write_bytes(b"X" + b"archive-fixture"[1:])
            with patch.object(fresh, "ENGINE_PINS", (engine,)), patch.object(fresh, "MODEL_PINS", (model,)), \
                 patch.object(fresh, "CORPUS_PIN", corpus), patch.object(fresh, "ARCHIVE_PIN", bad), \
                 patch.object(fresh, "_execute") as execute, patch.object(fresh.archive, "_numpy") as numpy:
                with self.assertRaises(ArchiveError) as caught:
                    fresh.replay(root, root, root / "corpus", root / "archive",
                                 batch=1, order="forward", selection="probe")
                execute.assert_not_called()
                numpy.assert_not_called()
        self.assertEqual(caught.exception.code, "hash_mismatch")
        self.assertEqual(caught.exception.file, "archive")

    def test_immutable_byte_snapshot_survives_source_change(self) -> None:
        raw = b"verified"
        pin = FilePin("input", len(raw), hashlib.sha256(raw).hexdigest())
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / pin.name
            path.write_bytes(raw)
            snapshot = fresh._read_pinned(path, pin)
            path.write_bytes(b"modified")
            self.assertEqual(snapshot, raw)
            with self.assertRaises(ArchiveError) as caught:
                fresh._read_pinned(path, pin)
        self.assertEqual(caught.exception.code, "hash_mismatch")

    def test_size_and_pin_bounds_precede_hash(self) -> None:
        pin = FilePin("input", 8, "0" * 64)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / pin.name
            path.write_bytes(b"x" * 9)
            with self.assertRaises(ArchiveError) as caught:
                fresh._read_pinned(path, pin)
            self.assertEqual(caught.exception.code, "size_mismatch")
            with self.assertRaises(ArchiveError) as caught:
                fresh._read_pinned(path, replace(pin, size=fresh.MAX_PINNED_FILE_BYTES + 1))
            self.assertEqual(caught.exception.code, "invalid_contract")

    @unittest.skipUnless(hasattr(os, "symlink"), "platform has no symlink API")
    def test_final_input_symlink_rejected(self) -> None:
        raw = b"data"
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "actual").write_bytes(raw)
            (root / "link").symlink_to(root / "actual")
            with self.assertRaises(ArchiveError) as caught:
                fresh._read_pinned(root / "link", FilePin("input", len(raw), hashlib.sha256(raw).hexdigest()))
        self.assertEqual(caught.exception.code, "input_type")

    @unittest.skipUnless(hasattr(os, "mkfifo"), "platform has no named pipe API")
    def test_named_pipe_rejected_without_waiting_for_writer(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "pipe"
            os.mkfifo(path)
            with self.assertRaises(ArchiveError) as caught:
                fresh._read_pinned(path, FilePin("input", 1, "0" * 64))
        self.assertEqual(caught.exception.code, "input_type")

    def test_local_resolver_never_falls_back_to_network(self) -> None:
        fixture = b"def tokenizer():\n    return fetch('https://invalid.example', '/outside', '0' * 64)\n"
        with patch("urllib.request.urlopen") as network:
            with self.assertRaises(ArchiveError) as caught:
                fresh._execute({"exact_embed.py": fixture}, {}, ["synthetic"], (0,), 1, None)
            network.assert_not_called()
        self.assertEqual(caught.exception.code, "offline_input")


@unittest.skipIf(np is None, "optional NumPy unavailable; fresh-replay numeric fixtures were not executed")
class NumericTests(unittest.TestCase):
    def test_full_byte_order_restoration(self) -> None:
        expected = np.array([[1, -2], [32767, -32768], [3, 4]], dtype=np.int16)
        for permutation in ((0, 1, 2), (2, 1, 0), (1, 2, 0)):
            with self.subTest(permutation=permutation):
                actual = fresh._restore(expected[list(permutation)], permutation, 2, np)
                self.assertEqual(actual.tobytes(), expected.astype("<i2").tobytes())
                self.assertEqual(actual.dtype.str, "<i2")

    def test_partial_duplicate_and_boolean_permutations_fail(self) -> None:
        vectors = np.zeros((3, 2), dtype=np.int16)
        for permutation in ((0, 0, 2), (0, 1, 3), (False, 1, 2)):
            with self.subTest(permutation=permutation), self.assertRaises(ArchiveError) as caught:
                fresh._restore(vectors, permutation, 2, np)
            self.assertEqual(caught.exception.code, "permutation_format")

    def test_output_shape_and_dtype_are_not_coerced(self) -> None:
        for vectors in (np.zeros((3, 2), dtype=np.float32), np.zeros((2, 2), dtype=np.int16),
                        np.zeros((3, 3), dtype=np.int16), [[0, 0]] * 3):
            with self.subTest(kind=type(vectors)), self.assertRaises(ArchiveError) as caught:
                fresh._restore(vectors, (0, 1, 2), 2, np)
            self.assertEqual(caught.exception.code, "vector_format")

    def test_one_changed_component_reports_actual_mismatch(self) -> None:
        expected = np.array([[1, 2], [3, 4]], dtype="<i2")
        actual = expected.copy()
        actual[1, 0] += 1
        result = fresh._compare(actual, expected, ["SYN-01", "SYN-02"], np)
        self.assertEqual(result["result"], "DIFFERENT")
        self.assertEqual(result["matching_rows"], 1)
        self.assertEqual(result["mismatch_ids"], ["SYN-02"])
        self.assertFalse(result["complete_vector_bytes_equal"])
        self.assertNotEqual(result["vector_sha256"], result["archive_slice_sha256"])


if __name__ == "__main__":
    unittest.main()
