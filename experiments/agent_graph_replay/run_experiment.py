"""Execute the offline synthetic retrieval replay matrix and retain every record.

The native agent-graph Rust tests are not executed by this runner. The harness is
a source-derived Python/SQLite implementation. All corpus and vector data are
synthetic and defined in replay.py.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
from itertools import permutations
import json
import os
from pathlib import Path
import platform
import socket
import subprocess
import sys
import tempfile
from time import perf_counter
from typing import Any, TextIO

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from replay import (  # noqa: E402
    MockEmbedder, Policy, ReplayIndex, canonical_bytes, compare, cross_rank_fixture,
    main_corpus, runtime_record, tie_corpus, verify,
)


class NetworkGuard:
    """Deny every Python socket audit event; count probes separately from work."""

    def __init__(self) -> None:
        self.phase = "self_test"
        self.events: Counter[str] = Counter()
        self.self_test_attempted = 0
        self.self_test_denied = 0
        self.experiment_attempted = 0
        self.experiment_denied = 0
        sys.addaudithook(self._audit)

    def _audit(self, event: str, _args: tuple[Any, ...]) -> None:
        if event.startswith("socket."):
            self.events[event] += 1
            if self.phase == "self_test":
                self.self_test_attempted += 1
                self.self_test_denied += 1
            else:
                self.experiment_attempted += 1
                self.experiment_denied += 1
            raise PermissionError("offline replay experiment denies socket operations")

    def self_test(self) -> None:
        try:
            socket.socket()
        except PermissionError:
            pass
        else:
            raise AssertionError("network guard failed to deny socket creation")
        if (self.self_test_attempted, self.self_test_denied) != (1, 1):
            raise AssertionError("network guard self-test counters differ")
        self.phase = "experiment"

    def record(self) -> dict[str, Any]:
        return {
            "mechanism": "CPython audit hook denying all socket.* events",
            "self_test_attempted": self.self_test_attempted,
            "self_test_denied": self.self_test_denied,
            "experiment_attempted": self.experiment_attempted,
            "experiment_denied": self.experiment_denied,
            "events": dict(sorted(self.events.items())),
            "scope": "Python socket operations; not an OS network namespace",
        }

    def enforce(self) -> None:
        if self.experiment_attempted or self.experiment_denied:
            raise AssertionError("unexpected network attempt during experiment")


def ids(record: dict[str, Any]) -> list[str]:
    return [hit["id"] for hit in record["result"]["hits"]]


def require(value: bool, message: str) -> None:
    if not value:
        raise AssertionError(message)


def json_text(value: Any, *, pretty: bool = False) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      indent=2 if pretty else None,
                      separators=None if pretty else (",", ":"),
                      allow_nan=False) + "\n"


class Evidence:
    def __init__(self, stream: TextIO) -> None:
        self.stream = stream
        self.total_records = 0
        self.groups: Counter[str] = Counter()
        self.samples: dict[str, dict[str, Any]] = {}
        self.stream_hash = hashlib.sha256()

    def add(self, group: str, case: str, record: dict[str, Any],
            observation: int | str, *, sample: str | None = None) -> None:
        require(verify(record), f"invalid evidence for {group}/{case}/{observation}")
        row = {"group": group, "case": case, "observation": observation,
               "record": record}
        text = json_text(row)
        self.stream.write(text)
        self.stream_hash.update(text.encode("utf-8"))
        self.total_records += 1
        self.groups[group] += 1
        if sample is not None:
            self.samples[sample] = record


def main_cases() -> list[dict[str, Any]]:
    # Fixed left-fold binary64 sums distinguish UI from the other orthogonal
    # categories by one ULP; exact-score equality must not erase that difference.
    semantic_ids = ["oauth", "misc", "ui", "wal-new", "net", "wal-old"]
    return [
        {"name": "bm25_wal", "query": "WAL snapshot", "policy": Policy(mode="bm25"),
         "provider": MockEmbedder(), "expected_mode": "bm25",
         "expected_ids": ["wal-new"]},
        {"name": "hybrid_credentials", "query": "credential jwt", "policy": Policy(),
         "provider": MockEmbedder(), "expected_mode": "hybrid",
         "expected_ids": semantic_ids},
        {"name": "semantic_credentials", "query": "credential jwt",
         "policy": Policy(mode="semantic"), "provider": MockEmbedder(),
         "expected_mode": "semantic", "expected_ids": semantic_ids},
        {"name": "hybrid_unavailable_wal", "query": "WAL snapshot", "policy": Policy(),
         "provider": MockEmbedder(state="unavailable"),
         "expected_mode": "bm25_fallback", "expected_ids": ["wal-new"]},
    ]


def validate_case(case: dict[str, Any], record: dict[str, Any]) -> None:
    require(ids(record) == case["expected_ids"],
            f"{case['name']}: actual ranking {ids(record)!r} differs from expected")
    require(record["execution"]["mode_applied"] == case["expected_mode"],
            f"{case['name']}: execution mode differs")


def repetition_matrix(evidence: Evidence, repetitions: int) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for case in main_cases():
        baseline: dict[str, Any] | None = None
        distinct = set()
        with ReplayIndex(main_corpus(), case["provider"]) as index:
            for iteration in range(repetitions):
                record = index.search(case["query"], case["policy"], case["provider"])
                validate_case(case, record)
                if baseline is None:
                    baseline = record
                else:
                    require(canonical_bytes(record) == canonical_bytes(baseline),
                            f"same-condition byte mismatch: {case['name']}")
                    require(compare(baseline, record)["classification"] == "identical_replay",
                            "same-condition comparison misclassified")
                distinct.add(record["commitments"]["result"])
                evidence.add("repetitions", case["name"], record, iteration,
                             sample=f"baseline/{case['name']}" if iteration == 0 else None)
        assert baseline is not None
        output[case["name"]] = {
            "observations": repetitions, "comparisons_to_first": repetitions - 1,
            "byte_identical_records": repetitions, "distinct_result_commitments": len(distinct),
            "expected_ids": case["expected_ids"], "observed_ids": ids(baseline),
            "mode_applied": baseline["execution"]["mode_applied"],
            "commitments": baseline["commitments"],
        }
    return {"cases": output, "observations": repetitions * len(output),
            "same_condition_mismatches": 0}


def permutation_matrix(evidence: Evidence) -> dict[str, Any]:
    output: dict[str, Any] = {}
    all_orders = tuple(permutations(main_corpus()))
    require(len(all_orders) == 720, "six-document permutation count")
    for case in main_cases():
        baseline: dict[str, Any] | None = None
        results, conditions, provenance = set(), set(), set()
        classifications: Counter[str] = Counter()
        for ordinal, docs in enumerate(all_orders):
            with ReplayIndex(docs, case["provider"]) as index:
                record = index.search(case["query"], case["policy"], case["provider"])
            validate_case(case, record)
            if baseline is None:
                baseline = record
            comparison = compare(baseline, record)
            classifications[comparison["classification"]] += 1
            require(comparison["output_equal"] and comparison["conditions_equal"],
                    f"permutation failed: {case['name']}, {ordinal}")
            results.add(record["commitments"]["result"])
            conditions.add(record["commitments"]["conditions"])
            provenance.add(record["commitments"]["provenance"])
            evidence.add("permutations", case["name"], record, ordinal)
        require(len(results) == len(conditions) == 1 and len(provenance) == 720,
                "logical invariants or physical provenance count failed")
        output[case["name"]] = {
            "permutations": len(all_orders), "distinct_result_commitments": len(results),
            "distinct_condition_commitments": len(conditions),
            "distinct_provenance_commitments": len(provenance),
            "classifications": dict(sorted(classifications.items())),
            "expected_ids": case["expected_ids"],
        }
    return {"cases": output, "observations": 720 * len(output),
            "order_invariance_violations": 0}


def tie_matrix(evidence: Evidence) -> dict[str, Any]:
    output: dict[str, Any] = {}
    provider = MockEmbedder()
    all_orders = tuple(permutations(tie_corpus()))
    for mode in ("bm25", "semantic", "hybrid"):
        for cap in (1, 2, 500):
            name = f"{mode}_cap_{cap}"
            policy = Policy(mode=mode, lexical_cap=cap, semantic_cap=cap)
            expected = ["tie-a", "tie-b", "tie-c"][:min(cap, 3)]
            expected_set = ["tie-a"] if mode == "hybrid" else expected
            hashes, sets = set(), set()
            baseline = None
            for ordinal, docs in enumerate(all_orders):
                with ReplayIndex(docs, provider) as index:
                    record = index.search("credential jwt", policy, provider)
                require(ids(record) == expected, f"tie/cutoff ranking failed: {name}")
                require(record["result"]["top1_set"] == expected_set,
                        f"top1 set failed: {name}")
                if baseline is None:
                    baseline = record
                comparison = compare(baseline, record)
                require(comparison["output_equal"] and comparison["conditions_equal"],
                        f"tie/cutoff permutation mismatch: {name}")
                hashes.add(record["commitments"]["result"])
                sets.add(tuple(record["result"]["top1_set"]))
                evidence.add("ties", name, record, ordinal,
                             sample=f"ties/{name}" if ordinal == 0 else None)
            output[name] = {
                "permutations": 6, "candidate_cap": cap, "expected_ids": expected,
                "expected_top1_set": expected_set,
                "distinct_result_commitments": len(hashes), "distinct_top1_sets": len(sets),
            }
    # A score-only argmax and upstream-like residual order are deliberate negative controls.
    policy = Policy(mode="bm25", tie_break="upstream_metadata", lexical_cap=1)
    winners, physical = set(), []
    for ordinal, docs in enumerate(all_orders):
        with ReplayIndex(docs, provider) as index:
            record = index.search("credential jwt", policy, provider)
        winners.add(ids(record)[0])
        physical.append({"ingestion": [doc.stable_id for doc in docs], "winner": ids(record)[0]})
        evidence.add("negative_cutoff", "missing_final_key_cap_1", record, ordinal,
                     sample="negative_cutoff/first" if ordinal == 0 else None)
    require(winners == {"tie-a", "tie-b", "tie-c"}, "cutoff counterexample failed to trigger")
    return {
        "cases": output, "positive_observations": 54, "order_invariance_violations": 0,
        "negative_control": {"observations": 6, "distinct_winners": sorted(winners),
                             "details": physical,
                             "interpretation": "source-derived missing-final-key policy; not a Rust execution"},
        "top1_scope": "exact maximum among admitted candidates, before pagination",
        "hybrid_tie_note": "RRF rank positions distinguish identical channel scores; its top1 set is singleton",
    }


def transition_matrix(evidence: Evidence) -> dict[str, Any]:
    available = MockEmbedder()
    unavailable = MockEmbedder(state="unavailable")
    policy = Policy()
    output: dict[str, Any] = {}

    def retain(name: str, record: dict[str, Any]) -> dict[str, Any]:
        evidence.add("transitions", name, record, 0, sample=f"transitions/{name}")
        return record

    def mode(record: dict[str, Any], expected: str, reason: str | None = None) -> None:
        require(record["execution"]["mode_applied"] == expected, "transition mode differs")
        require(record["execution"]["fallback_reason"] == reason, "transition reason differs")

    with ReplayIndex(main_corpus(), available) as index:
        healthy = retain("healthy", index.search("credential jwt", policy, available))
        lost = retain("availability_lost", index.search("credential jwt", policy, unavailable))
        restored = retain("availability_restored", index.search("credential jwt", policy, available))
    mode(healthy, "hybrid")
    mode(lost, "bm25_fallback", "embedder_unavailable")
    mode(restored, "hybrid")
    require(ids(lost) == [], "credential lexical fallback should have zero hits")
    require(canonical_bytes(healthy) == canonical_bytes(restored), "warm restoration differs")
    output["warm_available_unavailable_available"] = {
        "modes": [x["execution"]["mode_applied"] for x in (healthy, lost, restored)],
        "rankings": [ids(x) for x in (healthy, lost, restored)],
        "loss": compare(healthy, lost), "restored": compare(healthy, restored),
        "restored_record_byte_identical": True,
    }

    with ReplayIndex(main_corpus()) as index:
        cold = retain("cold_unavailable", index.search("credential jwt", policy, unavailable))
        cold_restored = retain("cold_restored", index.search("credential jwt", policy, available))
    mode(cold, "bm25_fallback", "embedder_unavailable")
    mode(cold_restored, "hybrid")
    require(cold_restored["provenance"]["refresh_action"] == "model_label_changed", "cold refresh missing")
    require(compare(healthy, cold_restored)["output_equal"], "cold recovery result differs")
    output["cold_start_recovery"] = {
        "before_after": compare(cold, cold_restored),
        "healthy_comparison": compare(healthy, cold_restored),
        "refresh_action": cold_restored["provenance"]["refresh_action"],
    }

    with ReplayIndex(main_corpus(), available) as index:
        index.rebuild(available, include_ids=())
        stale = retain("same_model_zero_coverage", index.search("credential jwt", policy, available))
        stale_again = retain("same_model_zero_coverage_repeated", index.search("credential jwt", policy, available))
        index.rebuild(available)
        rebuilt = retain("same_model_explicit_rebuild", index.search("credential jwt", policy, available))
    mode(stale, "bm25_fallback", "no_vectors_for_model")
    mode(rebuilt, "hybrid")
    require(canonical_bytes(stale) == canonical_bytes(stale_again), "stale fallback is not repeatable")
    require(compare(healthy, rebuilt)["output_equal"], "explicit rebuild differs")
    output["same_model_stale_zero_coverage"] = {
        "without_rebuild": compare(stale, stale_again),
        "explicit_rebuild": compare(stale, rebuilt),
        "restored_vs_healthy": compare(healthy, rebuilt),
        "without_rebuild_mode": stale["execution"]["mode_applied"],
        "without_rebuild_reason": stale["execution"]["fallback_reason"],
    }

    repair_policy = replace(policy, restoration="complete_snapshot")
    with ReplayIndex(main_corpus(), available) as index:
        index.rebuild(available, include_ids=())
        repaired = retain("complete_snapshot_repair", index.search("credential jwt", repair_policy, available))
    mode(repaired, "hybrid")
    require(repaired["provenance"]["refresh_action"] == "coverage_or_dimension_changed", "repair missing")
    output["complete_snapshot_repair_policy"] = {
        "comparison_to_stale_default_policy": compare(stale, repaired),
        "refresh_action": repaired["provenance"]["refresh_action"],
        "embedded_docs": repaired["execution"]["index"]["embedded_docs"],
    }

    with ReplayIndex(main_corpus(), available) as index:
        index.rebuild(available, include_ids=("oauth",))
        partial = retain("partial_coverage_any", index.search("credential jwt", policy, available))
        complete_policy = replace(policy, coverage="complete")
        complete = retain("partial_coverage_complete", index.search("credential jwt", complete_policy, available))
    mode(partial, "hybrid")
    mode(complete, "bm25_fallback", "incomplete_vector_coverage")
    require(ids(partial) == ["oauth"] and ids(complete) == [], "partial-coverage ranking differs")
    output["partial_vector_coverage"] = {
        "embedded_docs": 1, "total_docs": 6,
        "any_policy_ids": ids(partial), "complete_policy_ids": ids(complete),
        "policy_comparison": compare(partial, complete),
        "full_vs_partial_execution": compare(healthy, partial),
    }

    with ReplayIndex(main_corpus(), available) as index:
        relevance = retain("semantic_relevance", index.search("WAL snapshot", Policy(mode="semantic"), available))
        recency = retain("semantic_recency", index.search("WAL snapshot", Policy(mode="semantic", rank_by="recency"), available))
    require(ids(relevance) != ids(recency), "ranking policy control did not alter ranking")
    require(compare(relevance, recency)["classification"] == "policy_change", "policy change misclassified")
    output["legitimate_ranking_policy_change"] = {
        "relevance_ids": ids(relevance), "recency_ids": ids(recency),
        "comparison": compare(relevance, recency),
    }

    errors: dict[str, Any] = {}
    for state, reason in (("query_error", "query_embedding_error"),
                          ("empty_batch", "empty_vector_batch"),
                          ("empty_vector", "invalid_query_vector"),
                          ("wrong_dimension", "invalid_query_vector")):
        provider = MockEmbedder(state=state)
        with ReplayIndex(main_corpus(), available) as index:
            record = retain(f"provider_{state}", index.search("WAL snapshot", policy, provider))
        mode(record, "bm25_fallback", reason)
        require(ids(record) == ["wal-new"], "provider failure lost lexical fallback")
        errors[state] = {"mode": record["execution"]["mode_applied"], "reason": reason,
                         "ids": ids(record), "query_outcome": record["execution"]["provider"]["query_outcome"]}
    output["strict_query_admission_failures"] = errors
    return output


def child_case(case: str, guard: NetworkGuard) -> dict[str, Any]:
    docs, provider = cross_rank_fixture()
    tie_break = "stable_id" if case == "stable" else "upstream_metadata"
    with ReplayIndex(docs, provider) as index:
        record = index.search("credential", Policy(tie_break=tie_break), provider)
    require(verify(record), "child produced invalid record")
    require(record["result"]["top1_set"] == ["cross-a", "cross-b"], "cross-rank exact tie missing")
    if case == "stable":
        require(ids(record) == ["cross-a", "cross-b"], "stable cross-rank ordering differs")
    guard.enforce()
    return {"case": case, "hash_seed": os.environ.get("PYTHONHASHSEED"),
            "record": record, "network": guard.record()}


def subprocess_matrix(evidence: Evidence, seeds: list[int]) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for case in ("stable", "upstream_metadata"):
        observations, sequences, hashes, conditions = [], set(), set(), set()
        first = None
        classifications: Counter[str] = Counter()
        for seed in seeds:
            with tempfile.TemporaryDirectory(prefix="elf-replay-child-") as isolated:
                env = {
                    "PATH": os.defpath, "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
                    "PYTHONHASHSEED": str(seed), "PYTHONNOUSERSITE": "1",
                    "PYTHONDONTWRITEBYTECODE": "1", "HOME": isolated, "TMPDIR": isolated,
                    "CUDA_VISIBLE_DEVICES": "-1", "JAX_PLATFORMS": "cpu",
                    "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
                }
                command = [sys.executable, "-s", str(Path(__file__).resolve()), "--child", case]
                completed = subprocess.run(command, cwd=isolated, env=env, text=True,
                                           capture_output=True, check=False, timeout=60)
            require(completed.returncode == 0,
                    f"child failed ({case}, seed={seed}): {completed.stderr[-3000:]}")
            row = json.loads(completed.stdout)
            record = row["record"]
            require(row["hash_seed"] == str(seed), "hash-seed env was ignored")
            require(row["network"]["experiment_attempted"] == 0, "child attempted network")
            if first is None:
                first = record
            comparison = compare(first, record)
            classifications[comparison["classification"]] += 1
            sequences.add(tuple(ids(record)))
            hashes.add(record["commitments"]["result"])
            conditions.add(record["commitments"]["conditions"])
            observations.append({"seed": seed, "ids": ids(record),
                                 "result_commitment": record["commitments"]["result"],
                                 "classification_vs_first": comparison["classification"],
                                 "network": row["network"]})
            evidence.add("subprocess", case, record, seed,
                         sample=f"subprocess/{case}/seed_{seed}")
        require(len(conditions) == 1, "hash-seeded subprocess conditions differ")
        if case == "stable":
            require(len(sequences) == len(hashes) == 1, "stable policy changed across hash seeds")
        else:
            require(len(sequences) > 1 and len(hashes) > 1,
                    "negative control did not expose residual hash-order dependence")
        output[case] = {"processes": len(seeds), "distinct_orderings": [list(x) for x in sorted(sequences)],
                        "distinct_result_commitments": len(hashes),
                        "distinct_condition_commitments": len(conditions),
                        "classifications": dict(sorted(classifications.items())),
                        "observations": observations}
    return {
        "cases": output, "processes": len(seeds) * 2,
        "seeds": seeds,
        "isolation": "fresh interpreter, empty temporary HOME/TMPDIR, environment allowlist, -s, no user site",
        "hashseed_note": "Children do not use -I because isolated mode ignores PYTHONHASHSEED. Parent supports -I.",
        "negative_control_scope": "Python set union models unordered rank-fusion candidates; no claim that Rust was run",
    }


def run(output_dir: Path, repetitions: int, seeds: list[int], guard: NetworkGuard) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat()
    start_clock = perf_counter()
    records_path = output_dir / "replay_records.jsonl"
    with records_path.open("w", encoding="utf-8", newline="\n") as stream:
        evidence = Evidence(stream)
        repeats = repetition_matrix(evidence, repetitions)
        corpus_orders = permutation_matrix(evidence)
        ties = tie_matrix(evidence)
        transitions = transition_matrix(evidence)
        children = subprocess_matrix(evidence, seeds)
    guard.enforce()
    (output_dir / "sample_records.json").write_text(json_text(evidence.samples, pretty=True), encoding="utf-8")
    child_network = [observation["network"]
                     for case in children["cases"].values()
                     for observation in case["observations"]]
    results = {
        "schema": "ELF-AGENT-GRAPH-EXPERIMENT-RESULTS-1", "status": "PASS",
        "scope": "synthetic source-derived CPU SQLite/Python retrieval plus pinned ELF core",
        "native_agent_graph_rust_tests_executed": False,
        "metadata": {"started_utc": started, "duration_seconds": round(perf_counter() - start_clock, 6),
                     "runtime": runtime_record(), "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                     "parent_isolated_mode": bool(sys.flags.isolated), "platform": platform.platform()},
        "repetitions": repeats, "permutations": corpus_orders, "ties": ties,
        "transitions": transitions, "subprocesses": children,
        "network": {
            "parent": guard.record(),
            "child_self_test_attempted": sum(x["self_test_attempted"] for x in child_network),
            "child_self_test_denied": sum(x["self_test_denied"] for x in child_network),
            "child_experiment_attempted": sum(x["experiment_attempted"] for x in child_network),
            "child_experiment_denied": sum(x["experiment_denied"] for x in child_network),
        },
        "paid_inference_calls": 0, "real_model_inference_calls": 0,
        "corpus_source": "six literal synthetic documents, three synthetic identical-score documents, two crossed-rank documents",
        "evidence": {"records_file": records_path.name, "record_count": evidence.total_records,
                     "records_by_group": dict(sorted(evidence.groups.items())),
                     "records_sha256": evidence.stream_hash.hexdigest(),
                     "records_bytes": records_path.stat().st_size,
                     "samples_file": "sample_records.json", "sample_count": len(evidence.samples)},
        "limitations": [
            "No original Rust binary or Rust integration test was built or executed.",
            "Python SQLite version is committed; numerical parity with upstream bundled SQLite is unverified.",
            "Only synthetic mock embeddings and the stated simple query grammar are in scope.",
            "Finite local repetitions and permutations do not prove universal determinism or semantic retrieval quality.",
            "Audit hooks block this program's Python socket APIs; they are not an OS network namespace or hostile-code sandbox.",
            "Hash consistency and ELF canonicalization are not signatures or proof of honest execution.",
            "Exact top1 sets range over admitted candidates; truncated candidates can omit additional equal-score items.",
        ],
    }
    (output_dir / "results.json").write_text(json_text(results, pretty=True), encoding="utf-8")
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE / "evidence")
    parser.add_argument("--repetitions", type=int, default=100)
    parser.add_argument("--seeds", default=",".join(map(str, range(16))))
    parser.add_argument("--child", choices=("stable", "upstream_metadata"))
    args = parser.parse_args()
    if args.repetitions < 2:
        parser.error("--repetitions must be >= 2")
    try:
        seeds = [int(value) for value in args.seeds.split(",")]
        if len(seeds) < 2 or len(set(seeds)) != len(seeds) or any(x < 0 or x > 4294967295 for x in seeds):
            raise ValueError
    except ValueError:
        parser.error("--seeds must contain distinct comma-separated integers in [0, 4294967295]")
    guard = NetworkGuard()
    guard.self_test()
    if args.child:
        print(json_text(child_case(args.child, guard)), end="")
        return 0
    result = run(args.output.resolve(), args.repetitions, seeds, guard)
    print(json_text({"status": result["status"], "output": str(args.output.resolve()),
                     "evidence": result["evidence"], "network": result["network"],
                     "duration_seconds": result["metadata"]["duration_seconds"]}, pretty=True), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
