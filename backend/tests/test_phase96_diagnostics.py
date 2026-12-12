import unittest

from app.evaluation.run_phase96_diagnostics import (
    _phase95_fusion,
    _query_metrics,
    _retrieval_metrics,
)


class Phase96DiagnosticsTests(unittest.TestCase):
    def test_phase95_comparator_preserves_the_old_missing_modality_behavior(self):
        fused = _phase95_fusion(
            [
                {"chunk_id": "semantic-only", "similarity": 0.9},
                {"chunk_id": "shared", "similarity": 0.6},
            ],
            [
                {"chunk_id": "keyword-only", "keyword_score": 8.0},
                {"chunk_id": "shared", "keyword_score": 4.0},
            ],
            semantic_weight=0.65,
            keyword_weight=0.35,
            max_cosine_distance=0.85,
        )
        scores = {match["chunk_id"]: match["hybrid_score"] for match in fused}

        self.assertAlmostEqual(scores["shared"], 0.175)
        self.assertAlmostEqual(scores["semantic-only"], 0.65)
        self.assertAlmostEqual(scores["keyword-only"], 0.35)

    def test_retrieval_metrics_use_fixed_k_and_answerable_case_denominators(self):
        cases = [
            {"case_id": "answerable", "relevant_chunk_ids": ["right"]},
            {"case_id": "unanswerable", "relevant_chunk_ids": []},
        ]
        results = {
            "answerable": [
                {"chunk_id": "right"},
                {"chunk_id": "other"},
            ],
            "unanswerable": [{"chunk_id": "other"}],
        }

        metrics = _retrieval_metrics(cases, results)

        self.assertEqual(metrics["answerable_case_count"], 1)
        self.assertEqual(metrics["precision_at_5"], 0.2)
        self.assertEqual(metrics["recall_at_5"], 1.0)
        self.assertEqual(metrics["mrr"], 1.0)
        self.assertEqual(metrics["retrieval_success_rate"], 1.0)
        self.assertEqual(metrics["duplicate_retrieval_rate"], 0.0)

    def test_per_query_metrics_cover_answerable_and_unanswerable_cases(self):
        answerable = _query_metrics(
            {"right", "also-right"},
            ["other", "right", "right", "third", "fourth"],
        )
        unanswerable = _query_metrics(set(), ["irrelevant"])

        self.assertEqual(answerable["precision_at_5"], 0.2)
        self.assertEqual(answerable["recall_at_5"], 0.5)
        self.assertEqual(answerable["mrr"], 0.5)
        self.assertTrue(answerable["retrieval_success"])
        self.assertEqual(answerable["duplicate_retrieval_rate"], 0.2)
        self.assertIsNone(unanswerable["precision_at_5"])
        self.assertIsNone(unanswerable["recall_at_5"])
        self.assertIsNone(unanswerable["mrr"])
        self.assertFalse(unanswerable["retrieval_success"])


if __name__ == "__main__":
    unittest.main()
