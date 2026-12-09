#!/usr/bin/env python3
"""Replay one pinned public corpus through the pinned integer embedding engine.

NumPy is an optional dependency. Stage the exact engine, model, corpus and NPZ
files separately. This runner downloads nothing and never consumes Notion prose.
Run each comparison in a fresh process with explicit batch, order and selection.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import stat
import sys
import tempfile
import time
import types
import unicodedata
from typing import Any, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import verify_hf_archive as archive


PROFILE = "ELF-FRESH-EMBEDDING-REPLAY-1"
ENGINE_REPOSITORY = "igor-holt/speedrunpapi"
ENGINE_COMMIT = "8479566cfd3b008f927184d32ac9b6a98deec3a5"
ENGINE_SUBDIRECTORY = "proofs/exact-embeddings"
MAX_PINNED_FILE_BYTES = 96 * 1024 * 1024
MAX_BATCH = 32
PROBE_INDICES = (0, 99, 199, 299, 399, 499, 599, 692)
ENGINE_PINS = (
    archive.FilePin("exact_embed.py", 22775, "e3e7c1e29512d99a55254d994250463c55135b47f91413e1f789dfeed9346d08"),
    archive.FilePin("pins.json", 892, "118920e45f2bc848dc8cc489ef29a98070b7787ee3b714afbc7d271bf7d8392d"),
    archive.FilePin("tables/exp.txt", 25733, "ff0cd05a41e8be53cef25a50a7ee17ed512ec68ec3c43a65a7aea45e27e3d10c"),
    archive.FilePin("tables/gelu.txt", 21921, "896d56e01ca498795d6e3becb8539c78697fe3d2d4c44f3915a921110bc21679"),
)
MODEL_PINS = (
    archive.FilePin("config.json", 612, "953f9c0d463486b10a6871cc2fd59f223b2c70184f49815e7efbcab5d8908b41"),
    archive.FilePin("vocab.txt", 231508, "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3"),
    archive.FilePin("model.safetensors", 90868376, "53aa51172d142c89d9012cce15ae4d6cc0ca6895895114379cacb4fab128d9db"),
)
CORPUS_PIN = archive.FilePin(
    "chunk_table_v2.json", 420248,
    "20ec20153578f3bbdda44e5a7d1f307151fed5581a286f5a33088f214967bfd6",
)
ARCHIVE_PIN = archive.PINNED_CONTRACT.pins[0]


def _require(condition: bool, code: str, message: str, file: str | None = None) -> None:
    if not condition:
        raise archive.ArchiveError(code, message, file)


def _options(batch: int, order: str, selection: str) -> tuple[int, ...]:
    _require(type(batch) is int and 1 <= batch <= MAX_BATCH, "invalid_arguments",
             f"batch must be an integer in 1..{MAX_BATCH}.")
    _require(order in ("forward", "reverse"), "invalid_arguments",
             "order must be forward or reverse.")
    _require(selection in ("full", "probe"), "invalid_arguments",
             "selection must be full or probe.")
    _require(sys.flags.optimize == 0, "optimized_runtime",
             "The pinned engine requires its arithmetic assertions; omit -O and PYTHONOPTIMIZE.")
    return tuple(range(archive.PINNED_CONTRACT.shape[0])) if selection == "full" else PROBE_INDICES


def _read_pinned(path: Path, pin: archive.FilePin) -> bytes:
    """Read one bounded immutable byte snapshot before trusting or executing it."""
    _require(type(pin.size) is int and 0 < pin.size <= MAX_PINNED_FILE_BYTES,
             "invalid_contract", "Pinned file size is outside the local profile.", pin.name)
    try:
        # O_NONBLOCK prevents opening a named pipe from waiting for a writer.
        # O_NOFOLLOW protects the final component where the platform provides it.
        if path.is_symlink():
            raise archive.ArchiveError("input_type", "Pinned inputs must be regular files, not symlinks.", pin.name)
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
                             | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
        with os.fdopen(descriptor, "rb") as handle:
            info = os.fstat(handle.fileno())
            _require(stat.S_ISREG(info.st_mode), "input_type",
                     "Pinned inputs must be regular files.", pin.name)
            _require(info.st_size == pin.size, "size_mismatch",
                     "Input size differs from the pinned artifact.", pin.name)
            raw = handle.read(pin.size + 1)
    except archive.ArchiveError:
        raise
    except OSError as exc:
        raise archive.ArchiveError("io_error", "Unable to read the pinned input.", pin.name,
                                   exit_code=3) from exc
    _require(len(raw) == pin.size, "size_mismatch", "Input size changed during capture.", pin.name)
    _require(hashlib.sha256(raw).hexdigest() == pin.sha256, "hash_mismatch",
             "Input SHA-256 differs from the pinned artifact.", pin.name)
    return raw


def _pin_records(pins: Sequence[archive.FilePin]) -> list[dict[str, object]]:
    return [{"path": p.name, "bytes": p.size, "sha256": p.sha256} for p in pins]


def _restore(vectors: Any, permutation: tuple[int, ...], width: int, np: Any) -> Any:
    n = len(permutation)
    _require(all(type(i) is int for i in permutation)
             and sorted(permutation) == list(range(n)), "permutation_format",
             "Execution order must contain every selected row exactly once.")
    _require(isinstance(vectors, np.ndarray) and vectors.shape == (n, width)
             and vectors.dtype == np.dtype(np.int16), "vector_format",
             "Fresh output must contain exactly one native int16 vector per selected row.")
    return np.ascontiguousarray(vectors[np.argsort(permutation)], dtype="<i2")


def _compare(actual: Any, expected: Any, ids: list[str], np: Any) -> dict[str, object]:
    _require(actual.shape == expected.shape and actual.dtype == expected.dtype
             and actual.shape[0] == len(ids), "vector_format",
             "Fresh and archived vector layouts must match before comparison.")
    matches = np.all(actual == expected, axis=1)
    return {
        "result": "PASS" if bool(matches.all()) else "DIFFERENT",
        "tested_rows": len(ids), "matching_rows": int(matches.sum()),
        "mismatch_ids": [cid for cid, ok in zip(ids, matches) if not bool(ok)],
        "dtype": "<i2", "width": actual.shape[1],
        "vector_sha256": archive._array_sha(actual, "<i2", np),
        "archive_slice_sha256": archive._array_sha(expected, "<i2", np),
        "complete_vector_bytes_equal": actual.tobytes() == expected.tobytes(),
    }


def _execute(engine_bytes: dict[str, bytes], model_bytes: dict[str, bytes],
             texts: list[str], permutation: tuple[int, ...], batch: int, np: Any
             ) -> tuple[Any, dict[str, object], dict[str, object]]:
    """Execute only hash-pinned code against private copies of verified inputs.

    The pinned source imports standard library modules and NumPy, reads pins.json,
    and defines functions. It has no import-time network or model invocation.
    Its sole download function is replaced before any tokenizer or model call.
    This is an audited local-only adapter, not an OS network sandbox.
    """
    with tempfile.TemporaryDirectory(prefix="elf-fresh-") as folder:
        root = Path(folder)
        for group, entries in (("engine", engine_bytes), ("model", model_bytes)):
            for name, raw in entries.items():
                path = root / group / name
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as handle:
                    handle.write(raw)
                path.chmod(0o400)
        module = types.ModuleType("_elf_pinned_exact_embed")
        module.__file__ = str(root / "engine/exact_embed.py")
        exec(compile(engine_bytes["exact_embed.py"], module.__file__, "exec"), module.__dict__)
        module.CACHE = str(root)
        allowed = {str(root / "model" / p.name): p for p in MODEL_PINS}
        resolved: list[str] = []

        def local_only(_url: str, path: str, digest: str) -> str:
            pin = allowed.get(path)
            _require(pin is not None and pin.sha256 == digest, "offline_input",
                     "The engine requested an input outside the pinned local model.")
            _read_pinned(Path(path), pin)
            resolved.append(pin.name)
            return path

        module.fetch = local_only
        load_started = time.perf_counter()
        tokenizer = module.tokenizer()
        model = module.Exact(module.load_params())
        load_seconds = time.perf_counter() - load_started
        tokens = [tokenizer.encode(text) for text in texts]
        token_hash = hashlib.sha256(archive._canonical(tokens)).hexdigest()
        inference_started = time.perf_counter()
        emitted = module.embed(model, tokenizer, [texts[i] for i in permutation], batch)
        inference_seconds = time.perf_counter() - inference_started
        restored = _restore(emitted, permutation, archive.PINNED_CONTRACT.shape[1], np)
        stable = {"token_ids_in_source_order_sha256": token_hash,
                  "local_model_files_used": sorted(set(resolved)), "max_tokens": 256}
        observations = {"model_load_seconds": load_seconds, "inference_seconds": inference_seconds,
                        "clamped_value_counts": dict(model.clamped),
                        "peak_integer_magnitudes": dict(model.peak)}
        return restored, stable, observations


def replay(engine_directory: Path, model_directory: Path, corpus_file: Path,
           archive_file: Path, *, batch: int, order: str, selection: str) -> dict[str, object]:
    """Return a complete fresh-inference receipt; reject before execution on bad input.

    This profile cannot re-pin arbitrary code, model weights, or private corpora.
    All caller inputs are captured into immutable bytes before the pinned source
    is compiled. Files changed after capture cannot change the selected inputs.
    """
    indices = _options(batch, order, selection)
    engine_bytes = {p.name: _read_pinned(engine_directory / p.name, p) for p in ENGINE_PINS}
    model_bytes = {p.name: _read_pinned(model_directory / p.name, p) for p in MODEL_PINS}
    corpus_raw = _read_pinned(corpus_file, CORPUS_PIN)
    archive_raw = _read_pinned(archive_file, ARCHIVE_PIN)
    archive._check_npz(archive_raw, ARCHIVE_PIN.name, archive.VECTOR_KEYS)
    np = archive._numpy()
    data = archive._load_npz(archive_raw, ARCHIVE_PIN.name, archive.VECTOR_KEYS, np)
    ids = archive._validate_vectors(data, archive.PINNED_CONTRACT, ARCHIVE_PIN.name, np)
    _require(archive._array_sha(data["vectors"], "<i2", np) == archive.PINNED_CONTRACT.vector_sha256,
             "vector_hash_mismatch", "Archived vector identity differs from the fixed contract.")
    table = json.loads(corpus_raw)["chunks"]
    _require(isinstance(table, list) and len(table) == len(ids)
             and all(isinstance(row, dict) and isinstance(row.get("text"), str) for row in table)
             and [row.get("chunk_id") for row in table] == ids, "corpus_alignment",
             "The pinned text rows must match all archived IDs in order.")
    texts = [table[i]["text"] for i in indices]
    selected_ids = [ids[i] for i in indices]
    expected = np.ascontiguousarray(data["vectors"][list(indices)], dtype="<i2")
    permutation = tuple(range(len(indices)))
    if order == "reverse":
        permutation = permutation[::-1]
    runner_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    archive_adapter_hash = hashlib.sha256(Path(archive.__file__).read_bytes()).hexdigest()
    try:
        actual, token_evidence, observations = _execute(
            engine_bytes, model_bytes, texts, permutation, batch, np)
    except archive.ArchiveError:
        raise
    except AssertionError as exc:
        raise archive.ArchiveError("engine_invariant", "A pinned arithmetic invariant failed.") from exc
    except (OSError, ValueError, KeyError, TypeError, MemoryError, OverflowError) as exc:
        raise archive.ArchiveError("engine_execution", "The pinned offline engine could not complete.",
                                   exit_code=3) from exc
    evidence = {
        "profile": PROFILE,
        "scope": "fresh pinned integer-engine inference on selected rows of one public frozen corpus",
        "runner_sha256": runner_hash,
        "archive_adapter_sha256": archive_adapter_hash,
        "engine": {"repository": ENGINE_REPOSITORY, "commit": ENGINE_COMMIT,
                   "subdirectory": ENGINE_SUBDIRECTORY, "files": _pin_records(ENGINE_PINS)},
        "model": {"repository": archive.PINNED_CONTRACT.model_repo,
                  "revision": archive.PINNED_CONTRACT.model_revision,
                  "files": _pin_records(MODEL_PINS)},
        "corpus": {"repository": archive.PINNED_CONTRACT.source_repo,
                   "revision": archive.PINNED_CONTRACT.revision,
                   "files": _pin_records((CORPUS_PIN, ARCHIVE_PIN)),
                   "total_rows": len(ids), "selected_indices": list(indices)},
        "tokenization": token_evidence,
        "comparison": _compare(actual, expected, selected_ids, np),
        "model_inference_rerun": True, "network_used_during_inference": False,
    }
    observations.update({
        "python": platform.python_version(), "platform": platform.platform(),
        "machine": platform.machine(), "numpy": np.__version__,
        "unicode_database": unicodedata.unidata_version, "byteorder": sys.byteorder,
        "batch": batch, "order": order, "selection": selection,
        "optimized_runtime": sys.flags.optimize,
        "requested_thread_environment": {name: os.environ.get(name) for name in (
            "OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS",
            "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS")},
        "network_boundary": "pinned engine uses a hash-checked local-only file resolver; no OS sandbox claim",
    })
    return {"deterministic_evidence": evidence,
            "evidence_sha256": hashlib.sha256(archive._canonical(evidence)).hexdigest(),
            "observations": observations}


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise archive.ArchiveError("invalid_arguments", message)


def main(argv: Sequence[str] | None = None) -> int:
    parser = _Parser(description=__doc__)
    parser.add_argument("engine_directory", type=Path)
    parser.add_argument("model_directory", type=Path)
    parser.add_argument("corpus_file", type=Path)
    parser.add_argument("archive_file", type=Path)
    parser.add_argument("--batch", type=int, required=True)
    parser.add_argument("--order", choices=("forward", "reverse"), required=True)
    parser.add_argument("--selection", choices=("full", "probe"), required=True)
    try:
        args = parser.parse_args(argv)
        result = replay(args.engine_directory, args.model_directory, args.corpus_file,
                        args.archive_file, batch=args.batch, order=args.order, selection=args.selection)
        sys.stdout.buffer.write(archive._canonical(result))
        return 0 if result["deterministic_evidence"]["comparison"]["result"] == "PASS" else 2
    except archive.ArchiveError as exc:
        sys.stderr.buffer.write(archive._canonical(exc.diagnostic()))
        return exc.exit_code
    except BrokenPipeError:
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
