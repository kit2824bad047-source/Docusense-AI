import unittest

from app.evaluation.run_phase912_grounding_audit import (
    _citation_filter_checks,
    _claim_metrics,
    _judgement_display,
)


class Phase912GroundingAuditTests(unittest.TestCase):
    def test_claim_metrics_separate_context_support_and_citation_coverage(self):
        cases = [{
            "invalid_raw_source_ids": ["S99"],
            "invalid_final_source_ids": [],
            "claim_judgement": {
                "status": "completed",
                "claims": [
                    {
                        "is_factual": True,
                        "citation_ids": ["S1"],
                        "context_support": "supported",
                        "citation_assessments": [{
                            "source_id": "S1",
                            "valid_source_mapping": True,
                            "support": "supported",
                        }],
                    },
                    {
                        "is_factual": True,
                        "citation_ids": ["S2"],
                        "context_support": "partially_supported",
                        "citation_assessments": [{
                            "source_id": "S2",
                            "valid_source_mapping": True,
                            "support": "partially_supported",
                        }],
                    },
                    {
                        "is_factual": True,
                        "citation_ids": [],
                        "context_support": "unsupported",
                        "citation_assessments": [],
                    },
                    {
                        "is_factual": False,
                        "citation_ids": [],
                        "context_support": "unclear",
                        "citation_assessments": [],
                    },
                ],
            },
        }]

        metrics = _claim_metrics(cases)

        self.assertEqual(metrics["total_factual_claims"], 3)
        self.assertEqual(metrics["claims_with_citations"], 2)
        self.assertEqual(metrics["claims_without_citations"], 1)
        self.assertEqual(metrics["supported_claims_by_automated_judge"], 1)
        self.assertEqual(metrics["partially_supported_claims_by_automated_judge"], 1)
        self.assertEqual(metrics["unsupported_claims_by_automated_judge"], 1)
        self.assertEqual(metrics["citation_precision"]["value"], 0.5)
        self.assertEqual(metrics["claim_citation_coverage"]["value"], 2 / 3)
        self.assertEqual(metrics["invalid_source_references_in_raw_model_output"], 1)

    def test_lexical_overlap_does_not_override_unsupported_judgement(self):
        metrics = _claim_metrics([{
            "claim_judgement": {
                "status": "completed",
                "claims": [{
                    "is_factual": True,
                    "citation_ids": ["S1"],
                    "context_support": "unsupported",
                    "lexical_coverage": 1.0,
                    "citation_assessments": [{
                        "source_id": "S1",
                        "valid_source_mapping": True,
                        "support": "unsupported",
                    }],
                }],
            },
        }])

        self.assertEqual(metrics["unsupported_claims_by_automated_judge"], 1)
        self.assertEqual(metrics["citation_precision"]["value"], 0.0)

    def test_invalid_source_edges_are_excluded_from_valid_citation_precision(self):
        metrics = _claim_metrics([{
            "invalid_raw_source_ids": ["S9"],
            "claim_judgement": {
                "status": "completed",
                "claims": [{
                    "is_factual": True,
                    "citation_ids": ["S9"],
                    "context_support": "unclear",
                    "citation_assessments": [{
                        "source_id": "S9",
                        "valid_source_mapping": False,
                        "support": "unsupported",
                    }],
                }],
            },
        }])

        self.assertEqual(metrics["citation_precision"]["valid_cited_claim_source_edges"], 0)
        self.assertIsNone(metrics["citation_precision"]["value"])
        self.assertEqual(metrics["invalid_source_references_in_raw_model_output"], 1)

    def test_existing_citation_filter_behavior_checks_pass(self):
        self.assertTrue(all(_citation_filter_checks().values()))

    def test_judge_errors_are_reported_as_unassessed_not_failed_answers(self):
        self.assertEqual(
            _judgement_display({
                "claim_judgement": {"status": "failed", "error_type": "ServerError"},
            }),
            "unassessed (judge error: ServerError)",
        )
        self.assertEqual(
            _judgement_display({
                "claim_judgement": {"status": "not_run"},
                "provider_error": {"status_code": 502},
            }),
            "not run (generation HTTP 502)",
        )


if __name__ == "__main__":
    unittest.main()
