#!/usr/bin/env python3
"""Verify pinned HF archives and replay retrieval locally; never run a model.

NumPy is an optional dependency of this offline adapter, not the ELF core.
Acquire the four pinned files separately, then supply their directory. No
network, credentials, model engine, subprocess, or clock is used here.
"""
from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass
import hashlib
import io
import json
import math
from pathlib import Path
import re
import sys
from typing import Any
import zipfile


PROFILE = "ELF-HF-ARCHIVE-1"
MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 32 * 1024 * 1024
MAX_REPEATS = 10000
MAX_SEEDS = 64
MAX_SEED = 2**63 - 1
DEFAULT_SEEDS = (0, 1, 42, 693, 20261118, 20261209, 11, 97, 65535, 2147483647)
FILENAMES = (
    "embeddings_pass1_v2.npz", "embeddings_pass2_v2.npz",
    "embeddings_perm_v2.npz", "similarity_matrix_v2.npz",
)
VECTOR_KEYS = frozenset({
    "vectors", "chunk_ids", "model_repo", "model_revision", "engine", "batch",
    "speedrunpapi_commit",
})
MATRIX_KEYS = frozenset({"cosine", "dots", "norms2", "chunk_ids"})


@dataclass(frozen=True)
class FilePin:
    name: str
    size: int
    sha256: str


@dataclass(frozen=True)
class ArchiveContract:
    source_repo: str
    revision: str
    shape: tuple[int, int]
    pins: tuple[FilePin, ...]
    vector_sha256: str
    model_repo: str
    model_revision: str
    engine_commit: str
    engine: str
    batch: int
    original_permutation_seed: int
    expected_top1_sizes: tuple[int, ...]


PINNED_CONTRACT = ArchiveContract(
    source_repo="igorholt/deterministic-embedding-retrieval-proof",
    revision="2de315744e118112187bab768a1859b239c49cf8",
    shape=(693, 384),
    pins=(
        FilePin(FILENAMES[0], 551246, "8280f9b186640b14adf8e312500c8237bad2db249be87b04f07b73f327b6470d"),
        FilePin(FILENAMES[1], 551246, "8280f9b186640b14adf8e312500c8237bad2db249be87b04f07b73f327b6470d"),
        FilePin(FILENAMES[2], 557308, "ff6be7270f66ee08111728ae94f402e0e9c2c5b923f13bd62daf2fcbff04e2b9"),
        FilePin(FILENAMES[3], 7707160, "2e80dbcbac58121a6b5a9ddbc729a4523317f306286f22ebd8960deae009a4dc"),
    ),
    vector_sha256="e3e0215c3f192fc8ae54c1fdb7cdb17d39966276cce9b528eef5880bdf0efb13",
    model_repo="sentence-transformers/all-MiniLM-L6-v2",
    model_revision="1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
    engine_commit="8479566cfd3b008f927184d32ac9b6a98deec3a5",
    engine="exact_embed.Exact (NumPy int64)",
    batch=32,
    original_permutation_seed=20261118,
    expected_top1_sizes=(1,) * 693,
)


class ArchiveError(Exception):
    def __init__(self, code: str, message: str, file: str | None = None, *, exit_code: int = 2):
        super().__init__(message)
        self.code, self.file, self.exit_code = code, file, exit_code

    def diagnostic(self) -> dict[str, object]:
        error: dict[str, object] = {"code": self.code, "message": str(self)}
        if self.file is not None:
            error["file"] = self.file
        return {"error": error}


def _require(condition: bool, code: str, message: str, file: str | None = None) -> None:
    if not condition:
        raise ArchiveError(code, message, file)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                       allow_nan=False) + "\n").encode("utf-8")


def _numpy() -> Any:
    try:
        import numpy
    except ImportError as exc:
        raise ArchiveError("dependency_unavailable", "This optional offline adapter requires NumPy.",
                           exit_code=3) from exc
    return numpy


def _validate_options(contract: ArchiveContract, repeats: int, seeds: tuple[int, ...]) -> None:
    _require(type(repeats) is int and 1 <= repeats <= MAX_REPEATS,
             "invalid_arguments", f"repeats must be an integer in 1..{MAX_REPEATS}.")
    _require(isinstance(seeds, tuple) and 1 <= len(seeds) <= MAX_SEEDS
             and all(type(s) is int and 0 <= s <= MAX_SEED for s in seeds)
             and len(set(seeds)) == len(seeds), "invalid_arguments",
             f"seeds must be a tuple of 1..{MAX_SEEDS} distinct integers in 0..{MAX_SEED}.")
    _require(isinstance(contract.shape, tuple) and len(contract.shape) == 2
             and all(type(n) is int and n > 0 for n in contract.shape),
             "invalid_contract", "shape must contain two positive integers.")
    n, width = contract.shape
    # Bound allocation and prove every int16 dot and squared norm fits signed
    # int64 and converts to float64 exactly. The product of norms uses float64
    # only in the explicitly tested cosine calculation, never in the exact tie rule.
    _require(n <= 2000 and width <= 4096 and n * n * 8 <= MAX_UNCOMPRESSED_BYTES
             and width * 32768**2 <= min(2**53, 2**63 - 1), "invalid_contract",
             "shape exceeds the allocation or exact accumulation bounds.")
    _require(tuple(pin.name for pin in contract.pins) == FILENAMES,
             "invalid_contract", "All four input pins must be present in fixed order.")
    for pin in contract.pins:
        _require(type(pin.size) is int and 1 <= pin.size <= MAX_FILE_BYTES
                 and re.fullmatch(r"[0-9a-f]{64}", pin.sha256) is not None,
                 "invalid_contract", "Invalid file size or SHA-256 pin.", pin.name)
    _require(re.fullmatch(r"[0-9a-f]{64}", contract.vector_sha256) is not None,
             "invalid_contract", "Invalid vector SHA-256 pin.")
    _require(type(contract.batch) is int and contract.batch > 0
             and type(contract.original_permutation_seed) is int
             and 0 <= contract.original_permutation_seed <= MAX_SEED,
             "invalid_contract", "Invalid pinned batch or permutation seed.")
    _require(len(contract.expected_top1_sizes) == n
             and all(type(x) is int and 1 <= x <= n for x in contract.expected_top1_sizes),
             "invalid_contract", "Expected top-1 set sizes must cover every row.")


def _read_snapshot(directory: Path, pin: FilePin) -> bytes:
    try:
        with (directory / pin.name).open("rb") as handle:
            raw = handle.read(MAX_FILE_BYTES + 1)
    except OSError as exc:
        raise ArchiveError("io_error", "Unable to read the pinned input file.", pin.name,
                           exit_code=3) from exc
    _require(len(raw) <= MAX_FILE_BYTES, "file_too_large", "Input exceeds the file limit.", pin.name)
    _require(len(raw) == pin.size, "size_mismatch", "Input size differs from the pinned artifact.", pin.name)
    _require(_sha(raw) == pin.sha256, "hash_mismatch", "Input SHA-256 differs from the pinned artifact.", pin.name)
    return raw


def _check_npz(raw: bytes, name: str, keys: frozenset[str]) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zipped:
            entries = zipped.infolist()
            names = [entry.filename for entry in entries]
            _require(len(names) == len(set(names)) and set(names) == {k + ".npy" for k in keys},
                     "archive_members", "Unexpected or duplicate NPZ members.", name)
            _require(sum(entry.file_size for entry in entries) <= MAX_UNCOMPRESSED_BYTES,
                     "archive_too_large", "Uncompressed archive exceeds the limit.", name)
            for entry in entries:
                with zipped.open(entry) as member:
                    magic = member.read(8)
                    _require(magic[:6] == b"\x93NUMPY" and magic[6:] in (b"\x01\x00", b"\x02\x00", b"\x03\x00"),
                             "invalid_archive", "Invalid NPY magic or version.", name)
                    length_bytes = 2 if magic[6] == 1 else 4
                    encoded_length = member.read(length_bytes)
                    _require(len(encoded_length) == length_bytes, "invalid_archive", "Truncated NPY header length.", name)
                    header_length = int.from_bytes(encoded_length, "little")
                    _require(0 < header_length <= 10000, "invalid_archive", "NPY header exceeds the limit.", name)
                    header_bytes = member.read(header_length)
                    _require(len(header_bytes) == header_length, "invalid_archive", "Truncated NPY header.", name)
                    header = ast.literal_eval(header_bytes.decode("utf-8" if magic[6] == 3 else "latin1"))
                    _require(isinstance(header, dict) and set(header) == {"descr", "fortran_order", "shape"}
                             and header["fortran_order"] is False, "invalid_archive", "Invalid NPY header contract.", name)
                    shape, dtype = header["shape"], header["descr"]
                    _require(isinstance(shape, tuple) and len(shape) <= 2
                             and all(type(d) is int and d >= 0 for d in shape)
                             and isinstance(dtype, str), "invalid_archive", "Invalid NPY shape or dtype.", name)
                    unicode_type = re.fullmatch(r"<U([1-9][0-9]{0,3})", dtype)
                    item_size = {"<i2": 2, "<i8": 8, "<f8": 8}.get(dtype)
                    if unicode_type:
                        item_size = int(unicode_type.group(1)) * 4
                    _require(item_size is not None, "archive_dtype", "Unsupported NPY dtype; object arrays are forbidden.", name)
                    data_size = math.prod(shape) * item_size
                    _require(data_size <= MAX_UNCOMPRESSED_BYTES
                             and 8 + length_bytes + header_length + data_size == entry.file_size,
                             "invalid_archive", "NPY declared shape does not match its bounded payload.", name)
    except ArchiveError:
        raise
    except (OSError, ValueError, EOFError, KeyError, SyntaxError, RecursionError,
            zipfile.BadZipFile, RuntimeError) as exc:
        raise ArchiveError("invalid_archive", "Unable to validate the bounded NPZ structure.", name) from exc


def _load_npz(raw: bytes, name: str, keys: frozenset[str], np: Any) -> dict[str, Any]:
    try:
        with np.load(io.BytesIO(raw), allow_pickle=False, max_header_size=10000) as source:
            return {key: source[key] for key in sorted(keys)}
    except ArchiveError:
        raise
    except (OSError, ValueError, EOFError, KeyError, zipfile.BadZipFile, RuntimeError) as exc:
        raise ArchiveError("invalid_archive", "Unable to decode the NPZ without pickle.", name) from exc


def _ids(data: dict[str, Any], n: int, name: str) -> list[str]:
    values = data["chunk_ids"]
    _require(values.shape == (n,) and values.dtype.kind == "U", "chunk_ids",
             "chunk_ids must be a Unicode vector with one ID per row.", name)
    ids = values.tolist()
    _require(all(isinstance(value, str) and bool(value) for value in ids)
             and len(set(ids)) == n, "chunk_ids", "Chunk IDs must be nonempty and unique.", name)
    try:
        for value in ids:
            value.encode("utf-8", errors="strict")
    except UnicodeError as exc:
        raise ArchiveError("chunk_ids", "Chunk IDs must contain Unicode scalar values.", name) from exc
    return ids


def _validate_vectors(data: dict[str, Any], contract: ArchiveContract, name: str, np: Any) -> list[str]:
    vectors = data["vectors"]
    _require(vectors.shape == contract.shape and vectors.dtype.str == "<i2",
             "vector_format", "Vectors must match the pinned shape and little-endian int16 dtype.", name)
    ids = _ids(data, contract.shape[0], name)
    expected = {"model_repo": contract.model_repo, "model_revision": contract.model_revision,
                "engine": contract.engine, "speedrunpapi_commit": contract.engine_commit}
    for key, value in expected.items():
        a = data[key]
        _require(a.shape == () and a.dtype.kind == "U" and a.item() == value,
                 "metadata_mismatch", f"Pinned {key} metadata differs.", name)
    batch = data["batch"]
    _require(batch.shape == () and batch.dtype.str == "<i8" and int(batch) == contract.batch,
             "metadata_mismatch", "Pinned batch metadata differs.", name)
    wide = vectors.astype(np.int64)
    norms = (wide * wide).sum(axis=1)
    _require(bool(np.all(norms > 0)), "zero_vector", "Cosine is undefined for a zero vector.", name)
    return ids


def _array_sha(array: Any, dtype: str, np: Any) -> str:
    return _sha(np.ascontiguousarray(array, dtype=dtype).tobytes())


def _cosine(vectors: Any, np: Any) -> tuple[Any, Any, Any]:
    wide = vectors.astype(np.int64)
    dots = wide @ wide.T
    norms = np.diag(dots)
    floats = norms.astype(np.float64)
    cosine = dots.astype(np.float64) / np.sqrt(np.outer(floats, floats))
    return dots, norms, cosine


def _top1_ids(matrix: Any, ids: list[str], np: Any) -> dict[str, list[str]]:
    maxima = matrix.max(axis=1)
    return {ids[i]: sorted(ids[int(j)] for j in np.flatnonzero(matrix[i] == maxima[i]))
            for i in range(len(ids))}


def verify_archive(directory: Path, *, contract: ArchiveContract = PINNED_CONTRACT,
                   repeats: int = 25, seeds: tuple[int, ...] = DEFAULT_SEEDS) -> dict[str, object]:
    """Return one success receipt after every check, or raise without partial output.

    Custom contracts exist for synthetic conformance tests. The CLI always uses
    the explicit public source contract above; it cannot re-pin changed inputs.
    """
    _validate_options(contract, repeats, seeds)
    # Fixed-order identity and structural preflight uses only the standard
    # library. Every decoder consumes the exact immutable bytes just hashed.
    byte_snapshots: list[tuple[bytes, str, frozenset[str]]] = []
    for i, pin in enumerate(contract.pins):
        raw = _read_snapshot(directory, pin)
        keys = MATRIX_KEYS if i == 3 else VECTOR_KEYS
        if i == 2:
            keys = keys | {"permutation", "permute_seed"}
        _check_npz(raw, pin.name, keys)
        byte_snapshots.append((raw, pin.name, keys))
    np = _numpy()
    snapshots: list[dict[str, Any]] = []
    id_sets: list[list[str]] = []
    for i, (raw, name, keys) in enumerate(byte_snapshots):
        data = _load_npz(raw, name, keys, np)
        id_sets.append(_ids(data, contract.shape[0], name) if i == 3
                       else _validate_vectors(data, contract, name, np))
        snapshots.append(data)
    first, second, permuted, matrix = snapshots
    ids = id_sets[0]
    n, width = contract.shape
    _require(id_sets[1] == ids, "id_order_mismatch", "Second pass IDs differ from the first pass.", FILENAMES[1])
    _require(id_sets[3] == ids, "id_order_mismatch", "Matrix IDs differ from the first pass.", FILENAMES[3])
    _require(np.array_equal(first["vectors"], second["vectors"]), "vector_mismatch",
             "The two archived passes differ.", FILENAMES[1])
    vector_hash = _array_sha(first["vectors"], "<i2", np)
    _require(vector_hash == contract.vector_sha256, "vector_hash_mismatch",
             "Vector bytes differ from the pinned array hash.", FILENAMES[0])
    permutation, seed = permuted["permutation"], permuted["permute_seed"]
    _require(permutation.shape == (n,) and permutation.dtype.str == "<i8"
             and sorted(permutation.tolist()) == list(range(n)), "permutation_format",
             "Archive permutation must contain each row index exactly once.", FILENAMES[2])
    _require(seed.shape == () and seed.dtype.str == "<i8"
             and int(seed) == contract.original_permutation_seed, "permutation_seed",
             "Archive seed differs from the pinned seed.", FILENAMES[2])
    _require(np.array_equal(permutation, np.random.default_rng(int(seed)).permutation(n)),
             "permutation_mismatch", "Archive permutation differs from its declared seed.", FILENAMES[2])
    _require(id_sets[2] == [ids[int(i)] for i in permutation], "id_order_mismatch",
             "Permuted IDs disagree with the archived permutation.", FILENAMES[2])
    restored = permuted["vectors"][np.argsort(permutation)]
    _require(np.array_equal(restored, first["vectors"]), "vector_mismatch",
             "Permuted vectors do not restore to the original array.", FILENAMES[2])

    for key, shape, dtype in (("dots", (n, n), "<i8"), ("cosine", (n, n), "<f8"),
                              ("norms2", (n,), "<f8")):
        value = matrix[key]
        _require(value.shape == shape and value.dtype.str == dtype and bool(np.isfinite(value).all()),
                 "matrix_format", f"Invalid archived {key} shape, dtype, or finite values.", FILENAMES[3])
    dots, norms, baseline = _cosine(first["vectors"], np)
    _require(np.array_equal(dots, matrix["dots"]) and np.array_equal(norms, matrix["norms2"])
             and np.array_equal(baseline, matrix["cosine"]), "matrix_mismatch",
             "Fresh retrieval differs from the archived matrix.", FILENAMES[3])
    top1 = _top1_ids(baseline, ids, np)
    exact = {
        ids[i]: sorted(ids[j] for j, d in enumerate(row)
                       if int(d) >= 0 and int(d)**2 == int(norms[i]) * int(norms[j]))
        for i, row in enumerate(dots)
    }
    _require(top1 == exact, "tie_rule_mismatch", "Float top-1 sets differ from exact integer sets.")
    sizes = tuple(len(top1[cid]) for cid in ids)
    _require(sizes == contract.expected_top1_sizes, "top1_mismatch",
             "Top-1 set sizes differ from the pinned expectation.")
    for _ in range(repeats):
        replay_dots, replay_norms, replay_cosine = _cosine(first["vectors"], np)
        _require(np.array_equal(replay_dots, dots) and np.array_equal(replay_norms, norms)
                 and np.array_equal(replay_cosine, baseline), "replay_mismatch",
                 "Repeated retrieval produced different matrix values.")
    for value in seeds:
        p = np.random.default_rng(value).permutation(n)
        _, _, perm_cosine = _cosine(first["vectors"][p], np)
        inverse = np.argsort(p)
        _require(np.array_equal(perm_cosine[np.ix_(inverse, inverse)], baseline),
                 "replay_mismatch", "Permuted retrieval did not restore exactly.")
        _require(_top1_ids(perm_cosine, [ids[int(j)] for j in p], np) == top1,
                 "tie_rule_mismatch", "Permuted top-1 sets changed document identity.")
    return {
        "profile": PROFILE, "result": "PASS",
        "scope": "archived vector identity and fresh local retrieval over archived vectors",
        "model_inference_rerun": False, "network_used": False,
        "source": {"repo": contract.source_repo, "revision": contract.revision,
                   "files": [{"name": p.name, "bytes": p.size, "sha256": p.sha256} for p in contract.pins]},
        "model_binding_from_archive": {"repo": contract.model_repo, "revision": contract.model_revision,
                                       "engine_commit": contract.engine_commit, "batch": contract.batch},
        "vectors": {"shape": [n, width], "dtype": "<i2", "sha256": vector_hash,
                    "two_passes_equal": True, "permuted_archive_restores": True},
        "retrieval": {"integer_dots_sha256": _array_sha(dots, "<i8", np),
                      "float64_cosine_sha256": _array_sha(baseline, "<f8", np),
                      "top1_sets_sha256": _sha(_canonical(top1)),
                      "top1_self_count": sum(cid in top1[cid] for cid in ids),
                      "top1_singleton_count": sizes.count(1),
                      "exact_integer_ties_match": True, "repeat_runs": repeats,
                      "permutation_seeds": list(seeds), "mismatches": 0},
    }


def _parse_seeds(value: str) -> tuple[int, ...]:
    pieces = value.split(",")
    if any(re.fullmatch(r"[0-9]{1,19}", p) is None for p in pieces):
        raise ArchiveError("invalid_arguments", "seeds must be comma-separated decimal integers.")
    return tuple(int(p) for p in pieces)


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise ArchiveError("invalid_arguments", message)


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(description=__doc__)
    parser.add_argument("directory", type=Path, help="directory containing all four pinned NPZ files")
    parser.add_argument("--repeats", type=int, default=25)
    parser.add_argument("--seeds", type=_parse_seeds, default=DEFAULT_SEEDS,
                        help="1..64 distinct nonnegative decimal seeds, comma-separated")
    try:
        args = parser.parse_args(argv)
        result = verify_archive(args.directory, repeats=args.repeats, seeds=args.seeds)
        sys.stdout.buffer.write(_canonical(result))
        return 0
    except ArchiveError as exc:
        sys.stderr.buffer.write(_canonical(exc.diagnostic()))
        return exc.exit_code
    except BrokenPipeError:
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
