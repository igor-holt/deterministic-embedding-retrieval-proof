"""Source-derived regression oracles; these do not execute the upstream Rust crate."""
from dataclasses import replace
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from replay import (
    Doc, MockEmbedder, Policy, ReplayIndex, cross_rank_fixture,
    main_corpus, score_value, verify,
)


def ids(record):
    return [hit["id"] for hit in record["result"]["hits"]]


class SourceSemanticsTests(unittest.TestCase):
    def test_noop_fallback_regression_analogue(self):
        # Upstream tests/search.rs:459-477, unchanged query and observed mode.
        with ReplayIndex(main_corpus()) as index:
            result = index.search("WAL snapshot", Policy(),
                                  MockEmbedder(state="unavailable"))
        self.assertEqual(result["execution"]["mode_requested"], "hybrid")
        self.assertEqual(result["execution"]["mode_applied"], "bm25_fallback")
        self.assertTrue(result["execution"]["semantic_fallback"])
        self.assertEqual(result["execution"]["fallback_reason"], "embedder_unavailable")
        self.assertEqual(ids(result), ["wal-new"])
        self.assertIsNone(result["result"]["hits"][0]["semantic_f64be"])
        self.assertTrue(verify(result))

    def test_synonym_mock_regression_analogue(self):
        # Upstream tests/search.rs:479-498; no lexical credential/jwt matches.
        provider = MockEmbedder()
        with ReplayIndex(main_corpus(), provider) as index:
            result = index.search("credential jwt", Policy(), provider)
        self.assertEqual(result["execution"]["mode_applied"], "hybrid")
        self.assertFalse(result["execution"]["semantic_fallback"])
        self.assertEqual(result["result"]["lexical_candidates"], [])
        self.assertEqual(ids(result)[0], "oauth")
        self.assertIsNotNone(result["result"]["hits"][0]["semantic_f64be"])
        self.assertEqual(result["execution"]["index"]["embedded_docs"], 6)
        self.assertTrue(verify(result))

    def test_query_empty_batch_is_not_empty_vector_in_source_profile(self):
        # Upstream 2445-2459 accepts a nonempty batch containing an empty vector.
        source_policy = Policy(mode="semantic", query_admission="upstream_zero_score")
        with ReplayIndex(main_corpus(), MockEmbedder()) as index:
            empty_batch = index.search("credential jwt", source_policy,
                                       MockEmbedder(state="empty_batch"))
            empty_vector = index.search("credential jwt", source_policy,
                                        MockEmbedder(state="empty_vector"))
        self.assertEqual(empty_batch["execution"]["mode_applied"], "bm25_fallback")
        self.assertEqual(empty_batch["execution"]["fallback_reason"], "empty_vector_batch")
        self.assertEqual(empty_vector["execution"]["mode_applied"], "semantic")
        self.assertFalse(empty_vector["execution"]["semantic_fallback"])
        self.assertEqual(empty_vector["execution"]["query_vector_f32le"], "")
        self.assertEqual(len(ids(empty_vector)), 6)
        self.assertTrue(all(score_value(hit["score_f64be"]) == 0.0
                            for hit in empty_vector["result"]["hits"]))
        self.assertEqual(empty_vector["result"]["top1_set"],
                         sorted(doc.stable_id for doc in main_corpus()))

    def test_source_dimension_mismatch_scores_zero_while_strict_rejects(self):
        # Upstream dot_similarity 347-350 returns zero for mismatched dimensions.
        provider = MockEmbedder(state="wrong_dimension")
        with ReplayIndex(main_corpus(), MockEmbedder()) as index:
            source = index.search("WAL snapshot",
                                  Policy(mode="semantic", query_admission="upstream_zero_score"),
                                  provider)
            strict = index.search("WAL snapshot", Policy(mode="semantic"), provider)
        self.assertEqual(source["execution"]["mode_applied"], "semantic")
        self.assertTrue(all(score_value(hit["score_f64be"]) == 0.0
                            for hit in source["result"]["hits"]))
        self.assertEqual(strict["execution"]["mode_applied"], "bm25_fallback")
        self.assertEqual(strict["execution"]["fallback_reason"], "invalid_query_vector")
        self.assertEqual(ids(strict), ["wal-new"])
        self.assertNotEqual(source["commitments"]["policy"], strict["commitments"]["policy"])

    def test_partial_coverage_has_explicit_policy(self):
        # Upstream has_vectors_for_model is existential (2139-2149).
        provider = MockEmbedder()
        with ReplayIndex(main_corpus(), provider) as index:
            index.rebuild(provider, include_ids=["oauth"])
            source = index.search("credential jwt", Policy(coverage="any"), provider)
            strict = index.search("credential jwt", Policy(coverage="complete"), provider)
        self.assertEqual(source["execution"]["mode_applied"], "hybrid")
        self.assertEqual(ids(source), ["oauth"])
        self.assertEqual(source["execution"]["index"]["embedded_docs"], 1)
        self.assertEqual(len(source["execution"]["index"]["missing_ids"]), 5)
        self.assertEqual(strict["execution"]["mode_applied"], "bm25_fallback")
        self.assertEqual(strict["execution"]["fallback_reason"], "incomplete_vector_coverage")
        self.assertNotEqual(source["commitments"]["policy"], strict["commitments"]["policy"])

    def test_same_model_empty_index_does_not_heal_from_availability_alone(self):
        # Source-derived freshness gap: same model label, zero stored vectors.
        provider = MockEmbedder()
        with ReplayIndex(main_corpus(), provider) as index:
            initial = index.search("credential jwt", Policy(), provider)
            index.rebuild(provider, include_ids=[])
            unavailable = index.search("credential jwt", Policy(),
                                       MockEmbedder(state="unavailable"))
            restored_without_refresh = index.search("credential jwt", Policy(), provider)
            index.rebuild(provider)
            restored_with_refresh = index.search("credential jwt", Policy(), provider)
        self.assertEqual(unavailable["execution"]["fallback_reason"], "embedder_unavailable")
        self.assertEqual(restored_without_refresh["execution"]["fallback_reason"],
                         "no_vectors_for_model")
        self.assertEqual(restored_without_refresh["execution"]["mode_applied"], "bm25_fallback")
        self.assertEqual(restored_without_refresh["provenance"]["refresh_action"], "none")
        self.assertEqual(restored_with_refresh["execution"]["mode_applied"], "hybrid")
        self.assertEqual(initial["commitments"]["conditions"],
                         restored_with_refresh["commitments"]["conditions"])
        self.assertEqual(initial["commitments"]["result"],
                         restored_with_refresh["commitments"]["result"])

    def test_complete_snapshot_restoration_is_declared_policy_change(self):
        provider = MockEmbedder()
        with ReplayIndex(main_corpus(), provider) as index:
            index.rebuild(provider, include_ids=[])
            before = index.search("credential jwt", Policy(), provider)
            after = index.search("credential jwt",
                                 Policy(restoration="complete_snapshot"), provider)
        self.assertEqual(before["execution"]["mode_applied"], "bm25_fallback")
        self.assertEqual(after["execution"]["mode_applied"], "hybrid")
        self.assertEqual(after["provenance"]["refresh_action"], "coverage_or_dimension_changed")
        self.assertEqual(after["execution"]["index"]["embedded_docs"], 6)
        self.assertNotEqual(before["commitments"]["policy"], after["commitments"]["policy"])

    def test_cross_rank_rrf_tie_has_hand_computed_equal_score(self):
        # Rank pair (1,2) vs (2,1) yields exact equal binary64 two-term sums.
        docs, provider = cross_rank_fixture()
        with ReplayIndex(docs, provider) as index:
            result = index.search("credential", Policy(), provider)
        expected = struct.pack(">d", 1.0 / 61.0 + 1.0 / 62.0).hex()
        self.assertEqual([row["id"] for row in result["result"]["lexical_candidates"]],
                         ["cross-a", "cross-b"])
        self.assertEqual([row["id"] for row in result["result"]["semantic_candidates"]],
                         ["cross-b", "cross-a"])
        self.assertEqual(ids(result), ["cross-a", "cross-b"])
        self.assertEqual(result["result"]["top1_set"], ["cross-a", "cross-b"])
        self.assertEqual([row["score_f64be"] for row in result["result"]["hits"]],
                         [expected, expected])

    def test_embedding_input_includes_tools_skills_and_truncates_before_encoding(self):
        provider = MockEmbedder()
        with_metadata = Doc("metadata", "Tailwind", tool_names="credential",
                            skill_names="", arg_previews="WAL")
        result = provider.document(with_metadata)
        low = struct.unpack("<f", struct.pack("<f", 0.02))[0]
        self.assertEqual(result, (1.0, low, low, 1.0))
        # Two prefix spaces plus 1,998 characters consume the entire 2,000 limit.
        long_doc = Doc("truncated", "x" * 1998 + "credential")
        self.assertEqual(provider.document(long_doc), (low, low, low, low))


if __name__ == "__main__":
    unittest.main()
