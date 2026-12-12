# Phase 9.13 - Grounding Validation Recovery and Human Review

**Final status: PARTIAL**

## Live and automated evidence
- Live Gemini rerun performed: yes
- Answer classifications: {"Evaluation error": 0, "Partially supported": 0, "Supported": 7, "Unassessed": 3, "Unsupported": 0}
- Automated claim metrics: {"citation_coverage": 0.9772727272727273, "citation_support_rate": 1.0, "claims_assessed": 44, "claims_with_citations": 43, "invalid_citations": 0, "partially_supported_claims": 0, "supported_claims": 44, "total_factual_claims": 44, "unassessed_claims": 0, "unsupported_claims": 0}

## Human review
- Human review status: PENDING
- Worksheet: `C:\Users\LENOVO\Documents\DocuSense AI\backend\app\evaluation\reports\phase9_13_human_review_template.csv`
- No human reviewer results were fabricated.

## Multi-chunk diagnosis
- `original_corpus_v1/corpus_exact_evaluation_metrics`: missing=['IWil2XQ-hf2Qs_Ng-e239dff0a364e717']; origin=initial retrieval or reranking
- `original_corpus_v1/corpus_natural_language_clustering`: missing=['IWil2XQ-hf2Qs_Ng-971c02eb5472d308', 'IWil2XQ-hf2Qs_Ng-a0a14005a30017b9']; origin=initial retrieval or reranking
- `original_corpus_v1/corpus_multi_chunk_model_reasoning`: missing=[]; origin=citation construction or claim dependence
- `independent_paraphrases_v2/v2_metrics_paraphrase`: missing=['IWil2XQ-hf2Qs_Ng-16e8d225b778d879', 'IWil2XQ-hf2Qs_Ng-e239dff0a364e717']; origin=initial retrieval or reranking
- `independent_paraphrases_v2/v2_clustering_paraphrase`: missing=['IWil2XQ-hf2Qs_Ng-971c02eb5472d308']; origin=initial retrieval or reranking
- `independent_paraphrases_v2/v2_spatial_ml_reasoning_paraphrase`: missing=['IWil2XQ-hf2Qs_Ng-915c181392f65163', 'IWil2XQ-hf2Qs_Ng-d4a1b266ea6c102a', 'IWil2XQ-hf2Qs_Ng-f666403f76b37c02']; origin=initial retrieval or reranking

## Failure-injection tests
- `upstream_502` (simulated): {"classification": "backend mapped provider exception", "mapped_http_status": 502, "name": "upstream_502", "simulated": true}
- `timeout` (simulated): {"classification": "backend timeout mapping", "mapped_http_status": 504, "name": "timeout", "simulated": true}
- `rate_limit` (simulated): {"classification": "backend rate-limit mapping", "mapped_http_status": 429, "name": "rate_limit", "simulated": true}
- `invalid_model_response` (simulated): {"classification": "backend empty-response mapping", "mapped_http_status": 502, "name": "invalid_model_response", "simulated": true}
- `malformed_structured_judge_response` (simulated): {"classification": "structured response rejected locally", "error_type": "ValueError", "name": "malformed_structured_judge_response", "simulated": true}

## Production integrity
- Vector count: 170
- Source integrity: PASS
- No collection rebuild, reindex, embedding regeneration, reranker replacement, retrieval configuration change, or dataset modification was performed.

## Limitations
- Human reviewer decisions remain PENDING until a reviewer completes the CSV.
- Automated judge results use the same Gemini model family and do not independently prove semantic entailment.
- Recovery retries were capped and logged; unassessed results are not converted to unsupported.
- Injected failures are isolated simulations and do not prove a live provider outage.

## Recommendation
Do not close Phase 9 until human review and any remaining unassessed critical cases are resolved.
