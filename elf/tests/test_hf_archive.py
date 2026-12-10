"""Offline HF adapter invariants; arithmetic fixtures are explicitly synthetic.

The structural tests use only the standard library. Numeric tests skip with an
explicit reason when the adapter's optional NumPy dependency is unavailable.
"""
from __future__ import annotations

from contextlib import redirect_stdout
from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import warnings
import zipfile

from scripts import verify_hf_archive as audit

try:
    import numpy as np
except ImportError:
    np = None


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/verify_hf_archive.py"


def cli(*args: str, without_site: bool = False) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, *(('-S',) if without_site else ()), "-B", str(SCRIPT), *args],
        capture_output=True, check=False, timeout=15,
    )


class StructuralTests(unittest.TestCase):
    def test_help_does_not_require_numpy(self) -> None:
        result = cli("--help", without_site=True)
        self.assertEqual(result.returncode, 0)
        self.assertIn(b"NumPy is an optional dependency", result.stdout)
        self.assertEqual(result.stderr, b"")

    def test_missing_dependency_has_explicit_diagnostic(self) -> None:
        with mock.patch.dict(sys.modules, {"numpy": None}):
            with self.assertRaises(audit.ArchiveError) as caught:
                audit._numpy()
        self.assertEqual(caught.exception.code, "dependency_unavailable")
        self.assertEqual(caught.exception.exit_code, 3)

    def test_bad_repeats_and_seeds_fail_without_numpy_or_output(self) -> None:
        cases = [("--repeats", "0"), ("--repeats", "10001"), ("--repeats", "nan"),
                 ("--seeds", ""), ("--seeds", "0,0"), ("--seeds", "-1"),
                 ("--seeds", "1,2,"), ("--seeds", "1, 2"), ("--seeds", "1.0"),
                 ("--seeds", "9223372036854775808")]
        for args in cases:
            with self.subTest(args=args):
                result = cli("/missing-hf-archive", *args, without_site=True)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertEqual(json.loads(result.stderr)["error"]["code"], "invalid_arguments")

    def test_missing_input_reports_first_file_without_numpy(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            result = cli(folder, without_site=True)
        self.assertEqual(result.returncode, 3)
        self.assertEqual(result.stdout, b"")
        error = json.loads(result.stderr)["error"]
        self.assertEqual(error["code"], "io_error")
        self.assertEqual(error["file"], audit.FILENAMES[0])

    def test_hash_mismatch_does_not_require_numpy(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            pin = audit.PINNED_CONTRACT.pins[0]
            (Path(folder) / pin.name).write_bytes(b"x" * pin.size)
            result = cli(folder, without_site=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")
        error = json.loads(result.stderr)["error"]
        self.assertEqual(error["code"], "hash_mismatch")
        self.assertEqual(error["file"], pin.name)

    def test_file_bound_enforced_before_hash(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            pin = audit.PINNED_CONTRACT.pins[0]
            with (Path(folder) / pin.name).open("wb") as handle:
                handle.truncate(audit.MAX_FILE_BYTES + 1)
            with self.assertRaises(audit.ArchiveError) as caught:
                audit._read_snapshot(Path(folder), pin)
        self.assertEqual(caught.exception.code, "file_too_large")

    def test_structure_rejects_duplicate_members_without_numpy(self) -> None:
        content = io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(content, "w") as z:
                z.writestr("vectors.npy", b"x")
                z.writestr("vectors.npy", b"x")
        with self.assertRaises(audit.ArchiveError) as caught:
            audit._check_npz(content.getvalue(), "synthetic.npz", frozenset({"vectors"}))
        self.assertEqual(caught.exception.code, "archive_members")

    def test_shape_allocation_and_accumulation_contract_is_bounded(self) -> None:
        for shape in ((1, 2**24), (2001, 384), (693, 0), (True, 384)):
            with self.subTest(shape=shape), self.assertRaises(audit.ArchiveError) as caught:
                audit._validate_options(replace(audit.PINNED_CONTRACT, shape=shape), 1, (0,))
            self.assertEqual(caught.exception.code, "invalid_contract")


@unittest.skipIf(np is None, "optional NumPy unavailable; HF numeric archive checks were not executed")
class NumericArchiveTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.addCleanup(self.temporary.cleanup)

    def fixture(self, vectors: object = None) -> audit.ArchiveContract:
        v = np.array([[2, 1], [0, 2], [-2, 1]] if vectors is None else vectors, dtype="<i2")
        n, width = v.shape
        ids = np.array([f"SYN-{i:02d}" for i in range(n)])
        permutation = np.random.default_rng(42).permutation(n).astype("<i8")
        meta = {"model_repo": np.array("synthetic/model"), "model_revision": np.array("a" * 40),
                "engine": np.array("synthetic integer fixture; no model executed"),
                "speedrunpapi_commit": np.array("b" * 40), "batch": np.array(2, dtype="<i8")}
        for filename in audit.FILENAMES[:2]:
            np.savez(self.root / filename, vectors=v, chunk_ids=ids, **meta)
        np.savez(self.root / audit.FILENAMES[2], vectors=v[permutation], chunk_ids=ids[permutation],
                 permutation=permutation, permute_seed=np.array(42, dtype="<i8"), **meta)
        wide = v.astype(np.int64)
        dots = wide @ wide.T
        norms = np.diag(dots).astype("<f8")
        with np.errstate(divide="ignore", invalid="ignore"):
            cos = dots.astype("<f8") / np.sqrt(np.outer(norms, norms))
        np.savez(self.root / audit.FILENAMES[3], cosine=cos, dots=dots.astype("<i8"),
                 norms2=norms, chunk_ids=ids)
        sizes = tuple(int((cos[i] == cos[i].max()).sum()) for i in range(n))
        return self.repin(audit.ArchiveContract(
            source_repo="synthetic/fixture", revision="synthetic-test-only", shape=(n, width), pins=(),
            vector_sha256=hashlib.sha256(v.tobytes()).hexdigest(), model_repo="synthetic/model",
            model_revision="a" * 40, engine_commit="b" * 40,
            engine="synthetic integer fixture; no model executed", batch=2,
            original_permutation_seed=42, expected_top1_sizes=tuple(max(1, s) for s in sizes),
        ))

    def repin(self, contract: audit.ArchiveContract) -> audit.ArchiveContract:
        pins = []
        for filename in audit.FILENAMES:
            raw = (self.root / filename).read_bytes()
            pins.append(audit.FilePin(filename, len(raw), hashlib.sha256(raw).hexdigest()))
        return replace(contract, pins=tuple(pins))

    def rewrite(self, index: int, **changes: object) -> None:
        target = self.root / audit.FILENAMES[index]
        with np.load(target, allow_pickle=False) as z:
            values = {k: z[k] for k in z.files}
        values.update(changes)
        np.savez(target, **values)

    def run_fixture(self, contract: audit.ArchiveContract, **options: object) -> dict[str, object]:
        return audit.verify_archive(self.root, contract=contract, repeats=2, seeds=(0, 1, 42), **options)

    def assert_error(self, contract: audit.ArchiveContract, code: str, file: str | None = None) -> None:
        captured = io.StringIO()
        with redirect_stdout(captured), self.assertRaises(audit.ArchiveError) as caught:
            self.run_fixture(contract)
        self.assertEqual(captured.getvalue(), "")
        self.assertEqual(caught.exception.code, code)
        if file is not None:
            self.assertEqual(caught.exception.file, file)

    def test_synthetic_exact_replay_and_permutation_produce_stable_receipt(self) -> None:
        contract = self.fixture()
        one, two = self.run_fixture(contract), self.run_fixture(contract)
        self.assertEqual(audit._canonical(one), audit._canonical(two))
        self.assertEqual(one["retrieval"]["mismatches"], 0)
        self.assertEqual(one["retrieval"]["top1_singleton_count"], 3)
        self.assertFalse(one["model_inference_rerun"])
        self.assertFalse(one["network_used"])

    def test_exact_ties_are_sets_bound_to_ids_under_permutation(self) -> None:
        contract = self.fixture([[2, 0], [2, 0], [0, 2], [-2, 0]])
        result = self.run_fixture(contract)
        self.assertEqual(contract.expected_top1_sizes, (2, 2, 1, 1))
        self.assertEqual(result["retrieval"]["top1_self_count"], 4)
        self.assertEqual(result["retrieval"]["top1_singleton_count"], 2)
        self.assertTrue(result["retrieval"]["exact_integer_ties_match"])

    def test_negative_int16_limit_is_accumulated_without_overflow(self) -> None:
        contract = self.fixture([[-32768, 0], [0, -32768], [32767, 1]])
        self.assertEqual(self.run_fixture(contract)["retrieval"]["mismatches"], 0)

    def test_mutation_in_late_file_rejects_whole_receipt(self) -> None:
        contract = self.fixture()
        path = self.root / audit.FILENAMES[3]
        data = bytearray(path.read_bytes())
        data[100] ^= 1
        path.write_bytes(data)
        self.assert_error(contract, "hash_mismatch", audit.FILENAMES[3])

    def test_repinned_wrong_dtype_still_rejected(self) -> None:
        contract = self.fixture()
        self.rewrite(0, vectors=np.ones(contract.shape, dtype="<f8"))
        self.assert_error(self.repin(contract), "vector_format", audit.FILENAMES[0])

    def test_repinned_wrong_shape_still_rejected(self) -> None:
        contract = self.fixture()
        self.rewrite(0, vectors=np.ones((3, 3), dtype="<i2"))
        self.assert_error(self.repin(contract), "vector_format", audit.FILENAMES[0])

    def test_zero_vectors_rejected(self) -> None:
        contract = self.fixture([[0, 0], [0, 2], [-2, 1]])
        self.assert_error(contract, "zero_vector", audit.FILENAMES[0])

    def test_duplicate_ids_rejected(self) -> None:
        contract = self.fixture()
        self.rewrite(0, chunk_ids=np.array(["duplicate", "duplicate", "third"]))
        self.assert_error(self.repin(contract), "chunk_ids", audit.FILENAMES[0])

    def test_object_arrays_rejected_before_pickle_loading(self) -> None:
        contract = self.fixture()
        self.rewrite(0, chunk_ids=np.array([{}, {}, {}], dtype=object))
        self.assert_error(self.repin(contract), "archive_dtype", audit.FILENAMES[0])

    def test_metadata_binding_mismatch_rejected(self) -> None:
        contract = self.fixture()
        self.rewrite(1, model_revision=np.array("different"))
        self.assert_error(self.repin(contract), "metadata_mismatch", audit.FILENAMES[1])

    def test_matrix_values_and_nonfinite_values_rejected(self) -> None:
        for value, expected in ((0.5, "matrix_mismatch"), (float("nan"), "matrix_format")):
            with self.subTest(value=value):
                contract = self.fixture()
                with np.load(self.root / audit.FILENAMES[3], allow_pickle=False) as z:
                    changed = z["cosine"].copy()
                changed[0, 0] = value
                self.rewrite(3, cosine=changed)
                self.assert_error(self.repin(contract), expected, audit.FILENAMES[3])

    def test_permutation_metadata_must_cover_every_row(self) -> None:
        contract = self.fixture()
        self.rewrite(2, permutation=np.array([0, 0, 2], dtype="<i8"))
        self.assert_error(self.repin(contract), "permutation_format", audit.FILENAMES[2])

    def test_vectors_cannot_be_repinned_without_array_binding(self) -> None:
        contract = self.fixture()
        for index in (0, 1):
            with np.load(self.root / audit.FILENAMES[index], allow_pickle=False) as z:
                changed = z["vectors"].copy()
            changed[0, 0] ^= np.int16(1)
            self.rewrite(index, vectors=changed)
        self.assert_error(self.repin(contract), "vector_hash_mismatch", audit.FILENAMES[0])


if __name__ == "__main__":
    unittest.main()
