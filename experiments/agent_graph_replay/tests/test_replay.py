"""Independent synthetic oracles for retrieval commitments and replay.

These execute Python and SQLite only. They do not execute the Rust crate.
"""
from __future__ import annotations

import copy
from dataclasses import replace
from fractions import Fraction
import hashlib
import itertools
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import replay as r


def ids(record):
    return [hit["id"] for hit in record["result"]["hits"]]


class EncodingTests(unittest.TestCase):
    def test_canonical_bytes_have_exact_profile(self):
        expected = '{"a":[true,null,3],"z":"é"}\n'.encode("utf-8")
        self.assertEqual(r.canonical_bytes({"z": "é", "a": [True, None, 3]}), expected)
        digest = hashlib.sha256(b"ELF-TEST-1\0" + expected).hexdigest()
        self.assertEqual(r.commitment("ELF-TEST-1", {"a": [True, None, 3], "z": "é"}), digest)
        self.assertNotEqual(r.commitment("ELF-TEST-2", {"a": [True, None, 3], "z": "é"}), digest)

    def test_float_and_nonfinite_json_values_rejected(self):
        for value in [1.0, float("nan"), float("inf"), -float("inf")]:
            with self.subTest(value=repr(value)), self.assertRaises(ValueError):
                r.canonical_bytes({"value": value})

    def test_invalid_keys_and_surrogates_rejected(self):
        for value in [{1: "x"}, {"é": "x"}, {"x": "\ud800"}]:
            with self.subTest(value=repr(value)), self.assertRaises((ValueError, UnicodeError)):
                r.canonical_bytes(value)

    def test_unicode_text_is_not_implicitly_normalized(self):
        self.assertNotEqual(r.canonical_bytes({"x": "é"}), r.canonical_bytes({"x": "e\u0301"}))

    def test_vector_bytes_and_signed_zero_have_independent_oracle(self):
        self.assertEqual(r.vector_hex([1.0, 0.02, 0.0, -0.0]),
                         "0000803f0ad7a33c0000000000000080")
        self.assertEqual(r.score_hex(1.0), "3ff0000000000000")
        self.assertEqual(r.score_hex(-0.0), "8000000000000000")
        self.assertNotEqual(r.vector_hex([0.0]), r.vector_hex([-0.0]))
        for value in [float("nan"), float("inf"), 1e100]:
            with self.subTest(value=repr(value)), self.assertRaises(ValueError):
                r.vector_hex([value])

    def test_normalization_and_accumulation_match_ieee_oracle(self):
        # 3/5 and 4/5 are rounded to IEEE binary32, then multiplied in binary64.
        self.assertEqual(r.vector_hex(r.normalize([3.0, 4.0, 0.0, 0.0])),
                         "9a99193fcdcc4c3f0000000000000000")
        a = struct.unpack("<f", bytes.fromhex("9a99193f"))[0]
        b = struct.unpack("<f", bytes.fromhex("cdcc4c3f"))[0]
        oracle = float(Fraction.from_float(a) ** 2 + Fraction.from_float(b) ** 2)
        self.assertEqual(r.dot(r.normalize([3.0, 4.0]), r.normalize([3.0, 4.0])), oracle)
        self.assertGreater(oracle, 1.0)  # This is normalized-f32 dot, not exact cosine.

    def test_invalid_ids_dimensions_and_parameters_rejected(self):
        with self.assertRaises(ValueError):
            r.ReplayIndex([r.Doc("same", "a"), r.Doc("same", "b")])
        with self.assertRaises(ValueError):
            r.Doc("", "a")
        for kwargs in [{"limit": 0}, {"limit": True}, {"offset": -1},
                       {"rrf_k": 0}, {"tie_break": "unknown"}, {"mode": "approx"}]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                r.Policy(**kwargs)
        with self.assertRaises(ValueError):
            r.MockEmbedder(doc_overrides=(("a", (1.0, 0.0)),))
        with self.assertRaises(ValueError):
            r.MockEmbedder(doc_overrides=(("a", (1., 0., 0., 0.)), ("a", (0., 1., 0., 0.))))


class ELFTests(unittest.TestCase):
    def setUp(self):
        self.core = r.elf_core()
        self.fragment = {
            "schema": "ESF-2026-GEN-V3", "module_id": "synthetic-test",
            "vector_type": "retrieval_policy", "status": "CRYSTALLINE",
            "directive": "TEST-01 for retrieval: Bind policy digest.",
            "notes": "synthetic only",
        }

    def test_equivalent_serializations_share_canonical_but_not_source_digest(self):
        raw = r.canonical_bytes(self.fragment)
        alternate = (json.dumps(dict(reversed(list(self.fragment.items()))),
                                ensure_ascii=False, separators=(", ", ": ")) + "\r\n").encode()
        a, b = self.core.load_manifest(raw), self.core.load_manifest(alternate)
        self.assertEqual(a.canonical_bytes, b.canonical_bytes)
        self.assertEqual(a.canonical_sha256, b.canonical_sha256)
        self.assertNotEqual(a.source_sha256, b.source_sha256)
        # Plans intentionally bind source bytes, so source reserialization changes plans.
        self.assertNotEqual(self.core.plan_bytes(a), self.core.plan_bytes(b))
        self.assertTrue(self.core.verify_plan(a, self.core.plan_bytes(a)))

    def test_plan_verification_rejects_byte_changes(self):
        manifest = self.core.load_manifest(r.canonical_bytes(self.fragment))
        plan = self.core.plan_bytes(manifest)
        for modified in [plan + b" ", plan[:-1], plan.replace(b"plan_only", b"execute")]:
            with self.subTest(modified=modified[-16:]), self.assertRaises(self.core.ELFError) as cm:
                self.core.verify_plan(manifest, modified)
            self.assertEqual(cm.exception.code, "plan_mismatch")

    def test_bad_manifest_bytes_rejected(self):
        raw = r.canonical_bytes(self.fragment)
        invalid = [
            (b"\xef\xbb\xbf" + raw, "utf8_bom"),
            (raw + b"\xff", "invalid_utf8"),
            (raw + b"\n", "blank_record"),
            (raw.replace(b'{"directive":', b'{"schema":"ESF-2026-GEN-V3","directive":'),
             "duplicate_key"),
            (raw + raw, "duplicate_module_id"),
        ]
        for payload, code in invalid:
            with self.subTest(code=code), self.assertRaises(self.core.ELFError) as cm:
                self.core.load_manifest(payload)
            self.assertEqual(cm.exception.code, code)

    def test_envelope_binds_every_material_commitment(self):
        with r.ReplayIndex(r.main_corpus(), r.MockEmbedder()) as index:
            record = index.search("WAL snapshot", r.Policy(), r.MockEmbedder())
        self.assertTrue(r.verify(record))
        fragments = [json.loads(line) for line in record["elf"]["canonical_jsonl"].splitlines()]
        self.assertEqual([x["vector_type"] for x in fragments],
                         ["retrieval_policy", "retrieval_inputs", "retrieval_execution", "retrieval_result"])
        for kind, fragment in zip(["policy", "inputs", "execution", "result"], fragments):
            self.assertIn(record["commitments"][kind], fragment["directive"])
        manifest = self.core.load_manifest(record["elf"]["canonical_jsonl"].encode())
        self.assertEqual(manifest.canonical_sha256, record["elf"]["canonical_sha256"])


class RetrievalOracleTests(unittest.TestCase):
    def test_mock_synonym_matches_expected_oauth_without_lexical_hit(self):
        with r.ReplayIndex(r.main_corpus(), r.MockEmbedder()) as index:
            record = index.search("credential jwt", r.Policy(), r.MockEmbedder())
        self.assertEqual(ids(record)[0], "oauth")
        self.assertEqual(record["result"]["lexical_candidates"], [])
        self.assertEqual(record["execution"]["mode_applied"], "hybrid")
        self.assertEqual(record["result"]["top1_set"], ["oauth"])

    def test_fallback_returns_exact_expected_lexical_document(self):
        with r.ReplayIndex(r.main_corpus()) as index:
            record = index.search("WAL snapshot", r.Policy(), r.MockEmbedder(state="unavailable"))
        self.assertEqual(ids(record), ["wal-new"])
        self.assertEqual(record["execution"]["mode_requested"], "hybrid")
        self.assertEqual(record["execution"]["mode_applied"], "bm25_fallback")
        self.assertEqual(record["execution"]["fallback_reason"], "embedder_unavailable")
        self.assertEqual(record["execution"]["channels_used"], ["bm25"])

    def test_bm25_ties_match_closed_form_score(self):
        # All three docs have length 3 and each term occurs once in every doc.
        # FTS5 clamps each term's nonpositive IDF to 1e-6; length ratio is one.
        # Each term contributes 1e-6 * (1 * 2.2) / (1 + 1.2) = 1e-6.
        with r.ReplayIndex(tuple(reversed(r.tie_corpus()))) as index:
            record = index.search("credential jwt", r.Policy(mode="bm25"))
        self.assertEqual(ids(record), ["tie-a", "tie-b", "tie-c"])
        self.assertEqual([r.score_value(hit["score_f64be"]) for hit in record["result"]["hits"]],
                         [2e-6, 2e-6, 2e-6])
        self.assertEqual(record["result"]["top1_set"], ["tie-a", "tie-b", "tie-c"])

    def test_rrf_cross_rank_tie_matches_independent_fraction(self):
        docs, provider = r.cross_rank_fixture()
        with r.ReplayIndex(docs, provider) as index:
            record = index.search("credential", r.Policy(), provider)
        result = record["result"]
        self.assertEqual([x["id"] for x in result["lexical_candidates"]], ["cross-a", "cross-b"])
        self.assertEqual([x["id"] for x in result["semantic_candidates"]], ["cross-b", "cross-a"])
        self.assertEqual(ids(record), ["cross-a", "cross-b"])
        exact = Fraction(1, 61) + Fraction(1, 62)
        for hit in result["hits"]:
            self.assertEqual(hit["score_f64be"], "3fa0a6c92bff7560")
            measured = r.score_value(hit["score_f64be"])
            self.assertLessEqual(abs(Fraction.from_float(measured) - exact),
                                 Fraction.from_float(math.ulp(measured)))
        self.assertEqual(result["top1_set"], ["cross-a", "cross-b"])

    def test_stable_ties_resolved_before_lexical_and_semantic_cap(self):
        for mode in ["bm25", "semantic", "hybrid"]:
            for docs in itertools.permutations(r.tie_corpus()):
                with self.subTest(mode=mode, order=[x.stable_id for x in docs]):
                    with r.ReplayIndex(docs, r.MockEmbedder()) as index:
                        record = index.search("credential jwt", r.Policy(
                            mode=mode, limit=1, lexical_cap=1, semantic_cap=1), r.MockEmbedder())
                    self.assertEqual(ids(record), ["tie-a"])
                    self.assertEqual(record["result"]["lexical_candidates"][0]["id"], "tie-a")
                    if mode != "bm25":
                        self.assertEqual(record["result"]["semantic_candidates"][0]["id"], "tie-a")

    def test_top1_tie_set_precedes_pagination(self):
        with r.ReplayIndex(r.tie_corpus()) as index:
            record = index.search("credential jwt", r.Policy(mode="bm25", limit=1, offset=1))
        self.assertEqual(ids(record), ["tie-b"])
        self.assertEqual(record["result"]["top1_set"], ["tie-a", "tie-b", "tie-c"])
        self.assertTrue(record["result"]["has_more"])
        self.assertEqual(record["result"]["total_matches"], 3)

    def test_empty_lexical_result_is_valid_and_does_not_invent_hits(self):
        with r.ReplayIndex(r.main_corpus()) as index:
            record = index.search("nonexistent", r.Policy(mode="bm25"))
        self.assertEqual(ids(record), [])
        self.assertEqual(record["result"]["top1_set"], [])
        self.assertEqual(record["result"]["total_matches"], 0)
        self.assertTrue(r.verify(record))

    def test_unsupported_query_grammar_is_rejected(self):
        for query in ["", "a OR b", "a*", "a -b", '"a b"', "café", "a; DROP TABLE docs"]:
            with self.subTest(query=query), self.assertRaises(ValueError):
                r.compile_query(query)


class AvailabilityTests(unittest.TestCase):
    def test_available_outage_restored_recovers_exact_baseline(self):
        provider = r.MockEmbedder()
        with r.ReplayIndex(r.main_corpus(), provider) as index:
            before = index.search("WAL snapshot", r.Policy(), provider)
            outage = index.search("WAL snapshot", r.Policy(), replace(provider, state="unavailable"))
            restored = index.search("WAL snapshot", r.Policy(), provider)
        self.assertEqual(ids(before)[0], "wal-new")
        self.assertEqual(ids(outage), ["wal-new"])
        self.assertEqual(r.compare(before, outage)["classification"], "execution_condition_change")
        self.assertEqual(r.compare(before, restored)["classification"], "identical_replay")
        self.assertEqual(before["commitments"]["conditions"], restored["commitments"]["conditions"])
        self.assertEqual(before["commitments"]["result"], restored["commitments"]["result"])
        self.assertEqual(before["commitments"]["policy"], outage["commitments"]["policy"])

    def test_query_failure_states_have_distinct_committed_reasons(self):
        expected = {"query_error": "query_embedding_error", "empty_batch": "empty_vector_batch",
                    "empty_vector": "invalid_query_vector", "wrong_dimension": "invalid_query_vector"}
        records = []
        with r.ReplayIndex(r.main_corpus(), r.MockEmbedder()) as index:
            for state, reason in expected.items():
                with self.subTest(state=state):
                    record = index.search("WAL snapshot", r.Policy(), r.MockEmbedder(state=state))
                    records.append(record)
                    self.assertEqual(ids(record), ["wal-new"])
                    self.assertEqual(record["execution"]["fallback_reason"], reason)
                    self.assertEqual(record["execution"]["mode_applied"], "bm25_fallback")
                    self.assertTrue(r.verify(record))
        self.assertEqual(len({x["commitments"]["execution"] for x in records}), 4)

    def test_zero_vector_strict_rejects_legacy_labels_success(self):
        provider = r.MockEmbedder(query_override=(0.0, 0.0, 0.0, 0.0))
        with r.ReplayIndex(r.main_corpus(), provider) as index:
            strict = index.search("WAL snapshot", r.Policy(mode="semantic"), provider)
            legacy = index.search("WAL snapshot", r.Policy(mode="semantic", query_admission="upstream_zero_score"), provider)
        self.assertEqual(strict["execution"]["mode_applied"], "bm25_fallback")
        self.assertEqual(legacy["execution"]["mode_applied"], "semantic")
        self.assertEqual({x["score_f64be"] for x in legacy["result"]["hits"]}, {"0000000000000000"})
        self.assertEqual(r.compare(strict, legacy)["classification"], "policy_change")

    def test_partial_coverage_any_versus_complete_policy(self):
        provider = r.MockEmbedder()
        with r.ReplayIndex(r.main_corpus(), provider) as index:
            index.rebuild(provider, include_ids=["oauth"])
            partial = index.search("WAL snapshot", r.Policy(coverage="any"), provider)
            strict = index.search("WAL snapshot", r.Policy(coverage="complete"), provider)
        self.assertEqual(partial["execution"]["mode_applied"], "hybrid")
        self.assertEqual(partial["execution"]["index"]["embedded_docs"], 1)
        self.assertEqual(strict["execution"]["fallback_reason"], "incomplete_vector_coverage")
        self.assertEqual(ids(strict), ["wal-new"])
        self.assertEqual(r.compare(partial, strict)["classification"], "policy_change")

    def test_same_label_empty_vectors_stays_degraded_without_snapshot_restore(self):
        provider = r.MockEmbedder()
        with r.ReplayIndex(r.main_corpus(), provider) as index:
            index.rebuild(provider, include_ids=[])
            degraded = index.search("WAL snapshot", r.Policy(), provider)
        self.assertEqual(degraded["execution"]["fallback_reason"], "no_vectors_for_model")
        self.assertEqual(degraded["provenance"]["refresh_action"], "none")

    def test_complete_snapshot_restoration_recovers_missing_vectors(self):
        provider = r.MockEmbedder()
        policy = r.Policy(coverage="complete", restoration="complete_snapshot")
        with r.ReplayIndex(r.main_corpus(), provider) as index:
            baseline = index.search("credential jwt", policy, provider)
            index.rebuild(provider, include_ids=[])
            restored = index.search("credential jwt", policy, provider)
        self.assertEqual(restored["provenance"]["refresh_action"], "coverage_or_dimension_changed")
        self.assertEqual(restored["execution"]["index"]["embedded_docs"], 6)
        self.assertEqual(ids(restored)[0], "oauth")
        self.assertEqual(baseline["commitments"]["execution"], restored["commitments"]["execution"])
        self.assertEqual(r.compare(baseline, restored)["classification"], "identical_replay")

    def test_model_label_change_rebuilds_and_changes_execution(self):
        provider = r.MockEmbedder()
        with r.ReplayIndex(r.main_corpus(), provider) as index:
            before = index.search("credential jwt", r.Policy(), provider)
            after = index.search("credential jwt", r.Policy(), replace(provider, model_id="mock-revision-2"))
        self.assertEqual(after["provenance"]["refresh_action"], "model_label_changed")
        self.assertEqual(ids(before), ids(after))
        self.assertEqual(r.compare(before, after)["classification"], "execution_condition_change")

    def test_mutated_vector_under_same_model_name_changes_execution_manifest(self):
        provider = r.MockEmbedder()
        with r.ReplayIndex(r.main_corpus(), provider) as index:
            before = index.search("credential jwt", r.Policy(), provider)
            index.vectors["oauth"] = (0.0, 0.0, 0.0, 1.0)
            after = index.search("credential jwt", r.Policy(), provider)
        self.assertEqual(before["execution"]["index"]["model_id"], after["execution"]["index"]["model_id"])
        self.assertNotEqual(before["execution"]["index"]["rows"], after["execution"]["index"]["rows"])
        self.assertNotEqual(ids(before)[0], ids(after)[0])
        self.assertEqual(r.compare(before, after)["classification"], "execution_condition_change")


class ReplayClassificationTests(unittest.TestCase):
    def test_repeated_execution_preserves_exact_record(self):
        provider = r.MockEmbedder()
        with r.ReplayIndex(r.main_corpus(), provider) as index:
            baseline = index.search("WAL snapshot", r.Policy(), provider)
            for _ in range(20):
                actual = index.search("WAL snapshot", r.Policy(), provider)
                self.assertEqual(r.canonical_bytes(actual), r.canonical_bytes(baseline))
                self.assertEqual(r.compare(baseline, actual)["classification"], "identical_replay")

    def test_permutations_share_logical_identity_and_exact_outputs(self):
        docs, provider = r.cross_rank_fixture()
        with r.ReplayIndex(docs, provider) as index:
            before = index.search("credential", r.Policy(), provider)
        with r.ReplayIndex(tuple(reversed(docs)), provider) as index:
            after = index.search("credential", r.Policy(), provider)
        self.assertEqual(r.compare(before, after)["classification"], "permutation_invariant")
        self.assertEqual(before["commitments"]["conditions"], after["commitments"]["conditions"])
        self.assertNotEqual(before["commitments"]["provenance"], after["commitments"]["provenance"])
        self.assertEqual(ids(before), ["cross-a", "cross-b"])

    def test_legacy_tie_control_is_order_dependence_not_identical_replay_failure(self):
        policy = r.Policy(mode="bm25", tie_break="upstream_metadata", limit=1, lexical_cap=1)
        with r.ReplayIndex(r.tie_corpus()) as index:
            a = index.search("credential jwt", policy)
        with r.ReplayIndex(tuple(reversed(r.tie_corpus()))) as index:
            b = index.search("credential jwt", policy)
        self.assertEqual(ids(a), ["tie-a"])
        self.assertEqual(ids(b), ["tie-c"])
        self.assertEqual(r.compare(a, b)["classification"], "order_condition_change")
        self.assertFalse(r.compare(a, b)["output_equal"])
        self.assertFalse(r.compare(a, b)["conditions_equal"])
        self.assertFalse(r.compare(a, b)["invocation_equal"])

    def test_hidden_query_vector_drift_under_same_invocation_is_not_benign(self):
        calls = [0]

        class DeliberatelyDriftingProvider(r.MockEmbedder):
            def query_batch(self, query):
                calls[0] += 1
                if calls[0] == 1:
                    return super().query_batch(query)
                return [(0.0, 0.0, 0.0, 1.0)]

        provider = DeliberatelyDriftingProvider()
        with r.ReplayIndex(r.main_corpus(), provider) as index:
            a = index.search("credential jwt", r.Policy(), provider)
            b = index.search("credential jwt", r.Policy(), provider)
        self.assertEqual(ids(a)[0], "oauth")
        self.assertEqual(ids(b)[0], "ui")
        comparison = r.compare(a, b)
        self.assertEqual(comparison["classification"], "execution_drift")
        self.assertTrue(comparison["invocation_equal"])
        self.assertFalse(comparison["conditions_equal"])
        self.assertFalse(comparison["output_equal"])

    def test_policy_change_is_detected_even_when_result_is_unchanged(self):
        with r.ReplayIndex(r.main_corpus()) as index:
            a = index.search("WAL snapshot", r.Policy(mode="bm25", limit=6))
            b = index.search("WAL snapshot", r.Policy(mode="bm25", limit=5))
        comparison = r.compare(a, b)
        self.assertEqual(comparison["classification"], "policy_change")
        self.assertTrue(comparison["output_equal"])

    def test_recency_policy_can_legitimately_change_order(self):
        with r.ReplayIndex(r.main_corpus()) as index:
            relevance = index.search("WAL", r.Policy(mode="bm25"))
            recency = index.search("WAL", r.Policy(mode="bm25", rank_by="recency"))
        self.assertEqual(ids(relevance), ["wal-old", "wal-new"])
        self.assertEqual(ids(recency), ["wal-new", "wal-old"])
        self.assertEqual(r.compare(relevance, recency)["classification"], "policy_change")

    def test_forged_result_with_same_conditions_detects_replay_divergence(self):
        with r.ReplayIndex(r.tie_corpus()) as index:
            baseline = index.search("credential jwt", r.Policy(mode="bm25"))
        altered = copy.deepcopy(baseline)
        altered["result"]["hits"].reverse()
        altered = r.seal(altered)
        comparison = r.compare(baseline, altered)
        self.assertEqual(comparison["classification"], "replay_divergence")
        self.assertTrue(comparison["conditions_equal"])
        self.assertTrue(comparison["top1_set_equal"])
        self.assertFalse(comparison["ordered_ids_equal"])

    def test_uncommitted_tampering_is_invalid_evidence(self):
        with r.ReplayIndex(r.main_corpus()) as index:
            baseline = index.search("WAL snapshot", r.Policy())
        for key in ["result", "execution", "policy"]:
            with self.subTest(component=key):
                altered = copy.deepcopy(baseline)
                if key == "result":
                    altered[key]["hits"][0]["id"] = "invented"
                elif key == "execution":
                    altered[key]["mode_applied"] = "hybrid"
                else:
                    altered[key]["rrf_k"] = 100
                self.assertFalse(r.verify(altered))
                self.assertEqual(r.compare(baseline, altered)["classification"], "invalid_evidence")

    def test_resealed_inconsistent_mode_is_still_rejected(self):
        with r.ReplayIndex(r.main_corpus()) as index:
            baseline = index.search("WAL snapshot", r.Policy())
        altered = copy.deepcopy(baseline)
        altered["execution"]["mode_applied"] = "hybrid"
        self.assertFalse(r.verify(r.seal(altered)))
        altered = copy.deepcopy(baseline)
        altered["execution"]["channels_used"] = ["bm25", "semantic"]
        self.assertFalse(r.verify(r.seal(altered)))

    def test_query_or_corpus_changes_are_logical_input_changes(self):
        with r.ReplayIndex(r.main_corpus()) as index:
            a = index.search("WAL snapshot", r.Policy(mode="bm25"))
            b = index.search("WAL", r.Policy(mode="bm25"))
        changed = list(r.main_corpus())
        changed[-1] = replace(changed[-1], text="modified synthetic note")
        with r.ReplayIndex(changed) as index:
            c = index.search("WAL snapshot", r.Policy(mode="bm25"))
        self.assertEqual(r.compare(a, b)["classification"], "logical_input_change")
        self.assertEqual(r.compare(a, c)["classification"], "logical_input_change")

    def test_fresh_process_hash_seeds_do_not_change_stable_profile(self):
        script = (
            "import sys\n"
            "def offline(event, args):\n"
            "    if event.startswith('socket.'):\n"
            "        raise RuntimeError('network disabled in synthetic test')\n"
            "sys.addaudithook(offline)\n"
            "import json, replay as r; d,e=r.cross_rank_fixture(); "
            "i=r.ReplayIndex(d,e); z=i.search('credential',r.Policy(),e); "
            "print(json.dumps({'ids':[x['id'] for x in z['result']['hits']],"
            "'conditions':z['commitments']['conditions'],'result':z['commitments']['result']}))"
        )
        outputs = []
        with tempfile.TemporaryDirectory(prefix="elf-replay-test-") as temporary_home:
            for seed in ["0", "1", "7", "42"]:
                env = {"PYTHONHASHSEED": seed, "PYTHONPATH": str(HERE),
                       "PYTHONNOUSERSITE": "1", "HOME": temporary_home,
                       "TMPDIR": temporary_home, "LC_ALL": "C", "LANG": "C",
                       "CUDA_VISIBLE_DEVICES": "", "OMP_NUM_THREADS": "1"}
                completed = subprocess.run([sys.executable, "-c", script], env=env,
                                           capture_output=True, text=True, check=True, timeout=30,
                                           cwd=temporary_home)
                outputs.append(json.loads(completed.stdout))
        self.assertEqual(outputs[0]["ids"], ["cross-a", "cross-b"])
        self.assertTrue(all(value == outputs[0] for value in outputs))


if __name__ == "__main__":
    unittest.main(verbosity=2)
