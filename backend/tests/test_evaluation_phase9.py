import unittest

from app.evaluation.metrics import evaluate_run


class EvaluationPhase9Tests(unittest.TestCase):
    def test_metrics_use_labelled_relevance_and_validate_source_mapping(self):
        dataset = {
            "cases": [
                {
                    "case_id": "answerable",
                    "relevant_chunk_ids": ["gold"],
                    "reference_answer": "Written notice is required.",
                    "unanswerable": False,
                },
                {
                    "case_id": "unanswerable",
                    "relevant_chunk_ids": [],
                    "reference_answer": "",
                    "unanswerable": True,
                },
            ]
        }
        predictions = {
            "cases": [
                {
                    "case_id": "answerable",
                    "retrieved_chunk_ids": ["other", "gold", "gold"],
                    "sources": [{"source_id": "S1", "chunk_id": "gold", "relevant_text": "Written notice is required."}],
                    "answer": "Written notice is required [S1].",
                },
                {
                    "case_id": "unanswerable",
                    "retrieved_chunk_ids": [],
                    "sources": [],
                    "answer": "I couldn't find that information in the uploaded documents.",
                },
            ]
        }

        report = evaluate_run(dataset, predictions, k=2)

        self.assertEqual(report["metrics"]["precision_at_k"]["value"], 0.5)
        self.assertEqual(report["metrics"]["recall_at_k"]["value"], 1.0)
        self.assertEqual(report["metrics"]["mean_reciprocal_rank"]["value"], 0.5)
        self.assertEqual(report["metrics"]["retrieval_success_rate"]["value"], 1.0)
        self.assertEqual(report["metrics"]["duplicate_retrieval_rate"]["value"], 1 / 3)
        self.assertEqual(report["metrics"]["citation_validity"]["value"], 1.0)
        self.assertEqual(report["metrics"]["citation_coverage"]["value"], 1.0)
        self.assertEqual(report["metrics"]["no_context_fallback_accuracy"]["value"], 1.0)
        self.assertIn("lexical proxy", report["methods"]["groundedness"])
        self.assertEqual(report["per_query_metrics"][0]["relevant_retrieved_chunk_ids"], ["gold", "gold"])
        self.assertEqual(report["per_query_metrics"][0]["irrelevant_retrieved_chunk_ids"], ["other"])
        self.assertTrue(report["per_query_metrics"][0]["retrieval_success"])
        self.assertIsNone(report["per_query_metrics"][1]["retrieval_success"])

    def test_missing_predictions_are_reported_instead_of_scoring_partial_data(self):
        with self.assertRaisesRegex(ValueError, "missing cases"):
            evaluate_run(
                {"cases": [{"case_id": "label"}]},
                {"cases": []},
            )

    def test_unanswerable_case_counts_fallback_even_if_retrieval_found_irrelevant_chunks(self):
        report = evaluate_run(
            {"cases": [{
                "case_id": "unanswerable",
                "relevant_chunk_ids": [],
                "reference_answer": "",
                "unanswerable": True,
            }]},
            {"cases": [{
                "case_id": "unanswerable",
                "retrieved_chunk_ids": ["irrelevant"],
                "sources": [{"source_id": "S1", "chunk_id": "irrelevant", "relevant_text": "unrelated"}],
                "answer": "I couldn't find that information in the uploaded documents.",
            }]},
        )

        self.assertEqual(report["metrics"]["no_context_fallback_accuracy"]["value"], 1.0)

    def test_common_explicit_abstention_phrases_count_as_fallback(self):
        report = evaluate_run(
            {"cases": [{
                "case_id": "unanswerable",
                "relevant_chunk_ids": [],
                "reference_answer": "",
                "unanswerable": True,
            }]},
            {"cases": [{
                "case_id": "unanswerable",
                "retrieved_chunk_ids": ["irrelevant"],
                "sources": [{"source_id": "S1", "chunk_id": "irrelevant", "relevant_text": "unrelated"}],
                "answer": "The information was not found in the uploaded documents.",
            }]},
        )

        self.assertEqual(report["metrics"]["no_context_fallback_accuracy"]["value"], 1.0)
        self.assertIsNone(report["metrics"]["groundedness"]["value"])

    def test_citation_validity_uses_model_attempts_even_if_final_answer_falls_back(self):
        report = evaluate_run(
            {"cases": [{
                "case_id": "answerable",
                "relevant_chunk_ids": ["gold"],
                "reference_answer": "A verified fact.",
                "unanswerable": False,
            }]},
            {"cases": [{
                "case_id": "answerable",
                "retrieved_chunk_ids": ["gold"],
                "sources": [{"source_id": "S1", "chunk_id": "gold", "relevant_text": "verified fact"}],
                "answer": "I couldn't find that information in the uploaded documents.",
                "attempted_citations": ["S9"],
            }]},
        )

        self.assertEqual(report["metrics"]["citation_validity"]["value"], 0.0)
        self.assertEqual(report["metrics"]["citation_validity"]["denominator"], 1)


if __name__ == "__main__":
    unittest.main()
