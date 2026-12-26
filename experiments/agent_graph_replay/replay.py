"""Synthetic, offline retrieval replay with the pinned ELF canonicalizer.

This is a source-derived SQLite/Python experiment, not the agent-graph Rust crate.
All network access and real model inference are outside this module.

Adapted scoring, mock-vector and fallback mechanics from agent-graph, Copyright
2026 Mohammed Manzoorul Islam d/b/a The 40 Thieves (Apache-2.0). Changes include
an isolated Python implementation, total ordering, explicit policy profiles and
canonical ELF-bound execution evidence. See LICENSE.agent-graph and NOTICE.agent-graph.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from functools import cmp_to_key, lru_cache
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import platform
import re
import sqlite3
import struct
import sys
from typing import Any, Iterable, Mapping, Sequence

AGENT_GRAPH_COMMIT = "de935fffd426578fd29700938721c747427bbe84"
PROOF_COMMIT = "8ed0a29408f66c6f3c33a5d3c8df5fc31be33d2d"
ELF_CORE_SHA256 = "48401bfdc08026cc9b9eb3bd79db7907c95a42b92ea3e4466d0c4941dd963b17"
SCHEMA = "ELF-AGENT-GRAPH-REPLAY-1"
MODEL_ID = "mock-embeddinggemma-4d"
KINDS = {
    "policy": "ELF-RETRIEVAL-POLICY-1",
    "inputs": "ELF-RETRIEVAL-INPUTS-1",
    "execution": "ELF-RETRIEVAL-EXECUTION-1",
    "provenance": "ELF-RETRIEVAL-PROVENANCE-1",
    "result": "ELF-RETRIEVAL-RESULT-1",
}


def _validate_canonical(value: Any) -> None:
    if value is None or type(value) in (str, bool, int):
        if type(value) is str:
            value.encode("utf-8", errors="strict")
        return
    if type(value) is list:
        for item in value:
            _validate_canonical(item)
        return
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str or not key.isascii():
                raise ValueError("canonical object keys must be ASCII strings")
            _validate_canonical(item)
        return
    raise ValueError("canonical values cannot contain floats or custom objects")


def canonical_bytes(value: Any) -> bytes:
    """Local profile: exact strings, sorted ASCII keys, UTF-8, one LF; no floats."""
    _validate_canonical(value)
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def commitment(domain: str, value: Any) -> str:
    if not re.fullmatch(r"[A-Z][A-Z0-9-]*", domain):
        raise ValueError("invalid commitment domain")
    return hashlib.sha256(domain.encode("ascii") + b"\0" + canonical_bytes(value)).hexdigest()


def f32(value: float) -> float:
    if not math.isfinite(value):
        raise ValueError("nonfinite vector component")
    try:
        result = struct.unpack("<f", struct.pack("<f", value))[0]
    except OverflowError as exc:
        raise ValueError("vector component overflows f32") from exc
    if not math.isfinite(result):
        raise ValueError("vector component overflows f32")
    return result


def vector_hex(values: Sequence[float]) -> str:
    return b"".join(struct.pack("<f", f32(value)) for value in values).hex()


def score_hex(value: float | None) -> str | None:
    if value is None:
        return None
    if not math.isfinite(value):
        raise ValueError("nonfinite score")
    return struct.pack(">d", value).hex()


def score_value(encoded: str) -> float:
    if len(encoded) != 16:
        raise ValueError("score must encode one binary64")
    return struct.unpack(">d", bytes.fromhex(encoded))[0]


def normalize(values: Sequence[float]) -> tuple[float, ...]:
    values = tuple(f32(x) for x in values)
    total = 0.0
    for value in values:
        total += float(value) * float(value)
    if total <= sys.float_info.epsilon or not math.isfinite(total):
        return values
    norm = math.sqrt(total)
    return tuple(f32(value / norm) for value in values)


def dot(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right) or not left:
        return 0.0
    result = 0.0
    for a, b in zip(left, right):
        result += float(a) * float(b)
    if not math.isfinite(result):
        raise ValueError("nonfinite dot product")
    return result


def mock_vector(text: str) -> tuple[float, ...]:
    lower = text.lower()
    groups = (
        ("auth", "jwt", "credential", "oauth"),
        ("duckdb", "sqlite", "wal"),
        ("rsync", "tailscale"),
        ("tailwind", "css"),
    )
    return tuple(f32(1.0 if any(term in lower for term in group) else 0.02)
                 for group in groups)


@dataclass(frozen=True)
class Doc:
    stable_id: str
    text: str
    session_id: str = "synthetic"
    seq: int = 0
    ts: str = "2026-12-08T10:00:00"
    tool_names: str = ""
    skill_names: str = ""
    arg_previews: str = ""

    def __post_init__(self) -> None:
        for name in ("stable_id", "text", "session_id", "ts", "tool_names",
                     "skill_names", "arg_previews"):
            value = getattr(self, name)
            if type(value) is not str:
                raise ValueError(f"{name} must be text")
            value.encode("utf-8", errors="strict")
        if not re.fullmatch(r"[A-Za-z0-9_.:-]+", self.stable_id):
            raise ValueError("stable_id must be nonempty ASCII")
        if type(self.seq) is not int:
            raise ValueError("seq must be an integer")


@dataclass(frozen=True)
class Policy:
    mode: str = "hybrid"
    rank_by: str = "relevance"
    tie_break: str = "stable_id"
    limit: int = 6
    offset: int = 0
    lexical_cap: int = 500
    semantic_cap: int = 500
    rrf_k: int = 60
    coverage: str = "any"
    restoration: str = "model_label"
    query_admission: str = "strict"

    def __post_init__(self) -> None:
        choices = {
            "mode": ("bm25", "semantic", "hybrid"),
            "rank_by": ("relevance", "recency"),
            "tie_break": ("stable_id", "upstream_metadata"),
            "coverage": ("any", "complete"),
            "restoration": ("model_label", "complete_snapshot"),
            "query_admission": ("strict", "upstream_zero_score"),
        }
        for name, values in choices.items():
            if getattr(self, name) not in values:
                raise ValueError(f"unsupported {name}")
        for name in ("limit", "lexical_cap", "semantic_cap", "rrf_k"):
            if type(getattr(self, name)) is not int or getattr(self, name) < 1:
                raise ValueError(f"{name} must be a positive integer")
        if self.limit > 50000:
            raise ValueError("limit exceeds supported range")
        if type(self.offset) is not int or self.offset < 0:
            raise ValueError("offset must be a nonnegative integer")

    def record(self) -> dict[str, Any]:
        return {
            "schema": "ELF-RETRIEVAL-POLICY-1",
            **asdict(self),
            "query_grammar": "ASCII-word-conjunction-v1",
            "fuzzy_rewrites": "disabled",
            "fts_tokenizer": "unicode61",
            "bm25_weights_f64be": [score_hex(x) for x in (1.0, 2.0, 2.0, 0.8)],
            "embedding": "mock-synonym-4d-or-explicit-fixture-v1",
            "embedding_input": "first-2000-codepoints-of-tools-space-skills-space-text",
            "normalization": "f32-input-f64-left-fold-l2-f32-output-v1",
            "similarity": "f64-left-fold-dot-of-f32-v1",
            "fusion": "binary64-RRF-1-based-missing-channel-zero-v1",
            "candidate_ties": "score-desc-ts-desc-session-asc-seq-desc",
            "final_ties": "rank-by-then-ts-desc-session-asc-seq-desc",
            "stable_id_key": "ASCII-ascending-appended-at-every-sort"
                if self.tie_break == "stable_id" else "absent-residual-enumeration-order",
            "top1_set": "diagnostic-exact-max-score-IDs-in-admitted-candidates-before-pagination",
            "coverage_definition": "vectors-for-active-model/all-logical-documents",
            "fallback": "fail-open-to-BM25-with-reason",
            "candidate_cap_rule": "explicit-local-cap",
            "physical_order_invariant": self.tie_break == "stable_id",
            "score_encoding": "IEEE-754-binary64-big-endian-hex",
            "vector_encoding": "IEEE-754-binary32-little-endian-hex",
            "canonicalization": "ELF-RETRIEVAL-C14N-1",
            "upstream_reference_commit": AGENT_GRAPH_COMMIT,
        }


@dataclass(frozen=True)
class MockEmbedder:
    state: str = "available"
    model_id: str = MODEL_ID
    dimension: int = 4
    query_override: tuple[float, ...] | None = None
    doc_overrides: tuple[tuple[str, tuple[float, ...]], ...] = ()

    def __post_init__(self) -> None:
        if self.state not in ("available", "unavailable", "query_error",
                              "empty_batch", "empty_vector", "wrong_dimension"):
            raise ValueError("unsupported mock state")
        if type(self.model_id) is not str or not self.model_id:
            raise ValueError("model_id must be nonempty")
        if type(self.dimension) is not int or self.dimension != 4:
            raise ValueError("this mock profile has dimension 4")
        ids = [item[0] for item in self.doc_overrides]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate document override")
        for _, vector in self.doc_overrides:
            if len(vector) != self.dimension:
                raise ValueError("document override dimension mismatch")
            vector_hex(vector)
        if self.query_override is not None:
            vector_hex(self.query_override)

    @property
    def available(self) -> bool:
        return self.state != "unavailable"

    def document(self, doc: Doc) -> tuple[float, ...]:
        overrides = dict(self.doc_overrides)
        embed_input = f"{doc.tool_names} {doc.skill_names} {doc.text}"[:2000]
        return tuple(f32(x) for x in overrides.get(doc.stable_id, mock_vector(embed_input)))

    def query_batch(self, query: str) -> list[tuple[float, ...]]:
        if self.state in ("unavailable", "query_error"):
            raise RuntimeError("synthetic provider failure")
        if self.state == "empty_batch":
            return []
        if self.state == "empty_vector":
            return [()]
        if self.state == "wrong_dimension":
            return [(1.0, 0.0)]
        return [self.query_override if self.query_override is not None else mock_vector(query)]

    def recipe(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "dimension": self.dimension,
            "implementation": "substring-synonyms-f32-v1",
            "query_override_f32le": None if self.query_override is None
                else vector_hex(self.query_override),
            "doc_overrides": [
                {"id": key, "f32le": vector_hex(vector)}
                for key, vector in sorted(self.doc_overrides)
            ],
        }


@lru_cache(maxsize=1)
def elf_core() -> Any:
    path = Path(__file__).resolve().parents[2] / "elf" / "elf_protocol" / "core.py"
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != ELF_CORE_SHA256:
        raise RuntimeError("ELF core does not match pinned source")
    spec = importlib.util.spec_from_file_location("_elf_replay_pinned_core", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load ELF core")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@lru_cache(maxsize=1)
def runtime_record() -> dict[str, Any]:
    with sqlite3.connect(":memory:") as con:
        source_id = con.execute("SELECT sqlite_source_id()").fetchone()[0]
        options = sorted(row[0] for row in con.execute("PRAGMA compile_options"))
    return {
        "implementation": "source-derived-Python-SQLite-FTS5",
        "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "elf_core_sha256": ELF_CORE_SHA256,
        "proof_commit": PROOF_COMMIT,
        "python": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "machine": platform.machine(),
        "system": platform.system(),
        "byteorder": sys.byteorder,
        "sqlite": sqlite3.sqlite_version,
        "sqlite_source_id": source_id,
        "sqlite_compile_options_sha256": commitment("ELF-SQLITE-OPTIONS-1", options),
    }


def compile_query(query: str) -> str:
    if type(query) is not str:
        raise ValueError("query must be text")
    stripped = query.strip()
    if not re.fullmatch(r"[A-Za-z0-9_]+(?:\s+[A-Za-z0-9_]+)*", stripped):
        raise ValueError("only nonempty ASCII word conjunctions are in scope")
    words = stripped.split()
    if any(word in ("AND", "OR", "NOT") for word in words):
        raise ValueError("explicit Boolean syntax is outside this profile")
    return " AND ".join('"' + word + '"' for word in words)


def _compare_rows(a: tuple[Doc, float], b: tuple[Doc, float],
                  policy: Policy, final: bool = False) -> int:
    da, sa = a
    db, sb = b
    fields = [(sa, sb, True), (da.ts, db.ts, True)]
    if final and policy.rank_by == "recency":
        fields.reverse()
    fields += [(da.session_id, db.session_id, False), (da.seq, db.seq, True)]
    if policy.tie_break == "stable_id":
        fields.append((da.stable_id, db.stable_id, False))
    for x, y, descending in fields:
        if x != y:
            cmp = -1 if x < y else 1
            return -cmp if descending else cmp
    return 0


def _sorted_rows(rows: Iterable[tuple[Doc, float]], policy: Policy,
                 final: bool = False) -> list[tuple[Doc, float]]:
    return sorted(rows, key=cmp_to_key(lambda a, b: _compare_rows(a, b, policy, final)))


class ReplayIndex:
    """Isolated in-memory FTS5 plus a logical mock-vector snapshot."""

    def __init__(self, docs: Sequence[Doc], embedder: MockEmbedder | None = None):
        self.docs = tuple(docs)
        if not self.docs:
            raise ValueError("corpus must not be empty")
        if any(not isinstance(doc, Doc) for doc in self.docs):
            raise ValueError("corpus requires Doc objects")
        ids = [doc.stable_id for doc in self.docs]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate stable document ID")
        self.by_id = {doc.stable_id: doc for doc in self.docs}
        self.con = sqlite3.connect(":memory:")
        self.con.executescript("""
            CREATE TABLE docs(
                doc_id INTEGER PRIMARY KEY,
                stable_id TEXT NOT NULL UNIQUE,
                session_id TEXT NOT NULL,
                seq INTEGER NOT NULL,
                ts TEXT NOT NULL,
                text TEXT NOT NULL,
                tool_names TEXT NOT NULL,
                skill_names TEXT NOT NULL,
                arg_previews TEXT NOT NULL
            );
            CREATE VIRTUAL TABLE docs_fts USING fts5(
                text, tool_names, skill_names, arg_previews,
                content='docs', content_rowid='doc_id', tokenize='unicode61'
            );
        """)
        for doc in self.docs:
            self.con.execute(
                "INSERT INTO docs(stable_id,session_id,seq,ts,text,tool_names,"
                "skill_names,arg_previews) VALUES(?,?,?,?,?,?,?,?)",
                (doc.stable_id, doc.session_id, doc.seq, doc.ts, doc.text,
                 doc.tool_names, doc.skill_names, doc.arg_previews),
            )
        self.con.execute("INSERT INTO docs_fts(docs_fts) VALUES('rebuild')")
        self.con.commit()
        self.model_id = "none"
        self.dimension = 0
        self.vectors: dict[str, tuple[float, ...]] = {}
        if embedder is not None and embedder.available:
            self.rebuild(embedder)

    def __enter__(self) -> "ReplayIndex":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def close(self) -> None:
        self.con.close()

    def rebuild(self, embedder: MockEmbedder,
                include_ids: Iterable[str] | None = None) -> None:
        if not embedder.available:
            raise ValueError("cannot rebuild with unavailable provider")
        included = set(self.by_id) if include_ids is None else set(include_ids)
        if not included.issubset(self.by_id):
            raise ValueError("unknown ID in population request")
        self.model_id = embedder.model_id
        self.dimension = embedder.dimension
        self.vectors = {
            doc.stable_id: normalize(embedder.document(doc))
            for doc in self.docs if doc.stable_id in included
        }

    def snapshot(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "dimension": self.dimension,
            "total_docs": len(self.docs),
            "embedded_docs": len(self.vectors),
            "missing_ids": sorted(set(self.by_id) - self.vectors.keys()),
            "rows": [
                {"id": key, "normalized_f32le": vector_hex(self.vectors[key])}
                for key in sorted(self.vectors)
            ],
        }

    def lexical(self, query: str, policy: Policy) -> list[tuple[Doc, float]]:
        # Stable identity resolves boundary ties in SQL BEFORE candidate LIMIT.
        extra = ", d.stable_id COLLATE BINARY ASC" if policy.tie_break == "stable_id" else ""
        sql = (
            "SELECT d.stable_id, -bm25(docs_fts,1.0,2.0,2.0,0.8) AS score "
            "FROM docs_fts JOIN docs d ON docs_fts.rowid=d.doc_id "
            "WHERE docs_fts MATCH ? "
            "ORDER BY score DESC,d.ts DESC,d.session_id ASC,d.seq DESC"
            + extra + " LIMIT ?"
        )
        rows = self.con.execute(sql, (compile_query(query), policy.lexical_cap)).fetchall()
        return [(self.by_id[key], score) for key, score in rows]

    def search(self, query: str, policy: Policy = Policy(),
               embedder: MockEmbedder | None = None) -> dict[str, Any]:
        expression = compile_query(query)
        refresh = "none"
        if embedder is not None and embedder.available:
            if self.model_id != embedder.model_id:
                self.rebuild(embedder)
                refresh = "model_label_changed"
            elif policy.restoration == "complete_snapshot" and (
                len(self.vectors) != len(self.docs) or self.dimension != embedder.dimension
            ):
                self.rebuild(embedder)
                refresh = "coverage_or_dimension_changed"
        lexical = self.lexical(query, policy)
        semantic: list[tuple[Doc, float]] = []
        reason: str | None = None
        qvec: tuple[float, ...] | None = None
        qnorm: tuple[float, ...] | None = None
        query_outcome = "not_requested"
        wants_semantic = policy.mode in ("semantic", "hybrid")
        if wants_semantic:
            if embedder is None or not embedder.available:
                reason = "embedder_unavailable"
                query_outcome = "not_attempted"
            elif not self.vectors or self.model_id != embedder.model_id:
                reason = "no_vectors_for_model"
                query_outcome = "not_attempted"
            elif policy.coverage == "complete" and len(self.vectors) != len(self.docs):
                reason = "incomplete_vector_coverage"
                query_outcome = "not_attempted"
            else:
                try:
                    batch = embedder.query_batch(query.strip())
                    if not batch:
                        reason = "empty_vector_batch"
                        query_outcome = "empty_batch"
                    else:
                        qvec = tuple(f32(x) for x in batch[0])
                        if policy.query_admission == "strict" and (
                            len(qvec) != self.dimension or not any(qvec)
                        ):
                            reason = "invalid_query_vector"
                            query_outcome = "rejected"
                        else:
                            qnorm = normalize(qvec)
                            query_outcome = "success"
                            rows = [
                                (doc, dot(qnorm, self.vectors[doc.stable_id]))
                                for doc in self.docs if doc.stable_id in self.vectors
                            ]
                            semantic = _sorted_rows(rows, policy)[:policy.semantic_cap]
                except RuntimeError:
                    reason = "query_embedding_error"
                    query_outcome = "error"
        applied = "bm25_fallback" if wants_semantic and reason else policy.mode
        lex = {doc.stable_id: score for doc, score in lexical}
        sem = {doc.stable_id: score for doc, score in semantic}
        if applied == "hybrid":
            lex_ranks = {doc.stable_id: rank for rank, (doc, _) in enumerate(lexical, 1)}
            sem_ranks = {doc.stable_id: rank for rank, (doc, _) in enumerate(semantic, 1)}
            # Explicit unordered union exercises hash-seed variability; a total sort repairs it.
            union = set(lex_ranks) | set(sem_ranks)
            rows = []
            for key in union:
                lscore = 1.0 / (policy.rrf_k + lex_ranks[key]) if key in lex_ranks else 0.0
                sscore = 1.0 / (policy.rrf_k + sem_ranks[key]) if key in sem_ranks else 0.0
                rows.append((self.by_id[key], lscore + sscore))
            used = ["bm25", "semantic"]
        elif applied == "semantic":
            rows = list(semantic)
            used = ["semantic"]
        else:
            rows = list(lexical)
            used = ["bm25"]
        ranked = _sorted_rows(rows, policy, final=True)
        max_score = max((score for _, score in ranked), default=None)
        top1 = sorted(doc.stable_id for doc, score in ranked if score == max_score)
        hits = []
        for doc, score in ranked[policy.offset:policy.offset + policy.limit]:
            hits.append({
                "id": doc.stable_id,
                "score_f64be": score_hex(score),
                "bm25_f64be": score_hex(lex.get(doc.stable_id)) if "bm25" in used else None,
                "semantic_f64be": score_hex(sem.get(doc.stable_id))
                    if "semantic" in used else None,
            })
        candidate = lambda rows: [
            {"id": doc.stable_id, "score_f64be": score_hex(score)} for doc, score in rows
        ]
        result = {
            "hits": hits,
            "top1_set": top1,
            "total_matches": len(ranked),
            "has_more": policy.offset + len(hits) < len(ranked),
            "lexical_candidates": candidate(lexical),
            "semantic_candidates": candidate(semantic),
        }
        corpus = [asdict(doc) for doc in sorted(self.docs, key=lambda d: d.stable_id)]
        inputs = {
            "corpus_sha256": commitment("ELF-RETRIEVAL-CORPUS-1", corpus),
            "query": {"raw": query, "semantic_trimmed": query.strip(), "fts_match": expression},
            "corpus_size": len(corpus),
        }
        execution = {
            "runtime": runtime_record(),
            "mode_requested": policy.mode,
            "mode_applied": applied,
            "semantic_fallback": bool(reason),
            "fallback_reason": reason,
            "channels_used": used,
            "channels_evaluated": ["bm25"] + (["semantic"] if qnorm is not None else []),
            "fuzzy_fallback": False,
            "provider": {
                "available": embedder.available if embedder else False,
                "configured_state": embedder.state if embedder else "none",
                "recipe": embedder.recipe() if embedder else None,
                "query_outcome": query_outcome,
            },
            "index": self.snapshot(),
            "query_vector_f32le": vector_hex(qvec) if qvec is not None else None,
            "normalized_query_f32le": vector_hex(qnorm) if qnorm is not None else None,
        }
        provenance = {
            "ingestion_order": [doc.stable_id for doc in self.docs],
            "ingestion_order_sha256": commitment(
                "ELF-RETRIEVAL-PHYSICAL-ORDER-1", [doc.stable_id for doc in self.docs]),
            "refresh_action": refresh,
            "network_calls": 0,
            "model_inference_calls": 0,
        }
        return seal({
            "schema": SCHEMA, "policy": policy.record(), "inputs": inputs,
            "execution": execution, "provenance": provenance, "result": result,
        })


def _elf_envelope(record: Mapping[str, Any]) -> dict[str, str]:
    """Use existing ELF strings; commitment semantics are a named local profile."""
    commitments = record["commitments"]
    fragments = []
    for sequence, kind in enumerate(("policy", "inputs", "execution", "result"), 1):
        fragments.append({
            "schema": "ESF-2026-GEN-V3",
            "module_id": f"synthetic-retrieval-{kind}",
            "vector_type": f"retrieval_{kind}",
            "status": "CRYSTALLINE",
            "directive": f"REPLAY-{sequence:02d} for synthetic_retrieval: "
                         f"Bind {kind} commitment {commitments[kind]}.",
            "notes": "Local retrieval replay evidence profile; data only; no execution authority.",
        })
    raw = b"".join(canonical_bytes(fragment) for fragment in fragments)
    core = elf_core()
    manifest = core.load_manifest(raw)
    plan = core.plan_bytes(manifest)
    if not core.verify_plan(manifest, plan):
        raise RuntimeError("ELF plan did not verify")
    return {
        "canonical_jsonl": manifest.canonical_bytes.decode("utf-8"),
        "canonical_sha256": manifest.canonical_sha256,
        "source_sha256": manifest.source_sha256,
        "plan_sha256": hashlib.sha256(plan).hexdigest(),
    }


def seal(record: dict[str, Any]) -> dict[str, Any]:
    value = {key: record[key] for key in ("schema", *KINDS)}
    value["commitments"] = {key: commitment(domain, value[key]) for key, domain in KINDS.items()}
    condition_parts = {key: value["commitments"][key]
                       for key in ("policy", "inputs", "execution")}
    if not value["policy"]["physical_order_invariant"]:
        condition_parts["physical_order"] = value["provenance"]["ingestion_order_sha256"]
    value["commitments"]["conditions"] = commitment(
        "ELF-RETRIEVAL-CONDITIONS-1", condition_parts)
    e = value["execution"]
    invocation = {
        "policy": value["commitments"]["policy"],
        "inputs": value["commitments"]["inputs"],
        "runtime": e["runtime"],
        "index": e["index"],
        "provider": {key: e["provider"][key]
                     for key in ("available", "configured_state", "recipe")},
    }
    if not value["policy"]["physical_order_invariant"]:
        invocation["physical_order"] = value["provenance"]["ingestion_order_sha256"]
    value["commitments"]["invocation"] = commitment("ELF-RETRIEVAL-INVOCATION-1", invocation)
    value["elf"] = _elf_envelope(value)
    return value


def verify(record: Mapping[str, Any]) -> bool:
    """Verify consistency, not authenticity. An attacker can rehash forged evidence."""
    try:
        if set(record) != {"schema", *KINDS, "commitments", "elf"} or record["schema"] != SCHEMA:
            return False
        rebuilt = seal(dict(record))
        if canonical_bytes(rebuilt) != canonical_bytes(dict(record)):
            return False
        p, e = record["policy"], record["execution"]
        if e["mode_requested"] != p["mode"]:
            return False
        expected = "bm25_fallback" if e["fallback_reason"] is not None else p["mode"]
        if e["mode_applied"] != expected or e["semantic_fallback"] != (expected == "bm25_fallback"):
            return False
        if expected == "bm25_fallback" and p["mode"] == "bm25":
            return False
        channels = ["bm25", "semantic"] if expected == "hybrid" else (
            ["semantic"] if expected == "semantic" else ["bm25"])
        if e["channels_used"] != channels:
            return False
        for hit in record["result"]["hits"]:
            if not math.isfinite(score_value(hit["score_f64be"])):
                return False
        return True
    except (KeyError, TypeError, ValueError, OverflowError, struct.error):
        return False


def compare(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    if not verify(before) or not verify(after):
        return {"classification": "invalid_evidence", "output_equal": False}
    a, b = before["commitments"], after["commitments"]
    equal = a["result"] == b["result"]
    if a["policy"] != b["policy"]:
        classification = "policy_change"
    elif a["inputs"] != b["inputs"]:
        classification = "logical_input_change"
    elif a["execution"] != b["execution"]:
        classification = ("execution_drift" if a["invocation"] == b["invocation"]
                          else "execution_condition_change")
    elif before["provenance"]["ingestion_order"] != after["provenance"]["ingestion_order"]:
        if before["policy"]["physical_order_invariant"]:
            classification = "permutation_invariant" if equal else "order_invariance_violation"
        else:
            classification = "order_condition_change"
    else:
        classification = "identical_replay" if equal else "replay_divergence"
    return {
        "classification": classification,
        "output_equal": equal,
        "ordered_ids_equal": [x["id"] for x in before["result"]["hits"]]
            == [x["id"] for x in after["result"]["hits"]],
        "top1_set_equal": before["result"]["top1_set"] == after["result"]["top1_set"],
        "conditions_equal": a["conditions"] == b["conditions"],
        "invocation_equal": a["invocation"] == b["invocation"],
    }


def main_corpus() -> tuple[Doc, ...]:
    return (
        Doc("wal-old", "WAL checkpoint recovery deprecated workaround only",
            "s-wal-old", 1, "2026-12-03T10:08:00"),
        Doc("wal-new", "WAL checkpoint snapshot via VACUUM INTO succeeds cleanly",
            "s-wal-new", 0, "2026-12-08T10:12:00"),
        Doc("oauth", "Rotated OAuth JWKS bearer signing keys cleanly",
            "s-oauth", 0, "2026-12-08T10:32:00"),
        Doc("ui", "Centered Tailwind navbar layout",
            "s-ui", 0, "2026-12-08T10:01:00"),
        Doc("net", "Rsync snapshot over Tailscale",
            "s-net", 0, "2026-12-08T09:00:00"),
        Doc("misc", "A synthetic note about compiling source files",
            "s-misc", 0, "2026-12-08T08:00:00"),
    )


def tie_corpus() -> tuple[Doc, ...]:
    return (
        Doc("tie-a", "credential jwt rotation", "same", 0),
        Doc("tie-b", "credential jwt rotation", "same", 0),
        Doc("tie-c", "credential jwt rotation", "same", 0),
    )


def cross_rank_fixture() -> tuple[tuple[Doc, ...], MockEmbedder]:
    docs = (
        Doc("cross-a", "credential credential credential", "same", 0),
        Doc("cross-b", "credential harmless filler words padding", "same", 0),
    )
    provider = MockEmbedder(
        query_override=(1.0, 0.0, 0.0, 0.0),
        doc_overrides=(("cross-a", (0.8, 0.6, 0.0, 0.0)),
                       ("cross-b", (1.0, 0.0, 0.0, 0.0))),
    )
    return docs, provider
