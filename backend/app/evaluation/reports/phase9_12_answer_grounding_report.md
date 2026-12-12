# Phase 9.12 — Answer Grounding and Citation Quality Audit

**Final status: PARTIAL**

Production retrieval settings and stored data were not changed. No reindexing was performed.

## Section status

| Section | Status |
|---|---|
| claim level citation evaluation | PARTIAL |
| multi chunk answer grounding | PARTIAL |
| insufficient context and hallucination tests | PARTIAL |
| live gemini validation | PARTIAL |
| sse citation safety | PASS |
| citation filter regression | PASS |
| retrieval dataset regression | PASS |
| backend regression tests | PASS |
| frontend production build | PASS |
| chroma source and dataset integrity | PASS |

## Live Gemini validation

- Status: PARTIAL; 10/10 generation cases completed.
- Model / SDK: `gemini-3.5-flash-lite` / `2.34.0`.
- Generation latency mean/p95: 3092.5685100024566 / 7573.610999999801 ms.
- Claim-judge latency mean/p95: 3818.6805333340694 / 5220.60820000479 ms.
- Claim-judge requests completed: 6; judge errors: 4; not run after generation errors: 0.
- The same Gemini model family generated answers and judged claims; this is not independent human validation.

## Claim-level findings

- Claim assessment completed for 6/10 cases; 25 factual claims were assessed. These results exclude unassessed cases.
- Among assessed claims: 25 factual; with citations 23; without citations 2.
- Same-model judge: supported 25, partially supported 0, unsupported 0, unclear 0.
- Citation precision among assessed edges: 1.0 (24/24 fully supported edges).
- Claim citation coverage among assessed claims: 0.92.
- Invalid source IDs: 0 in raw outputs; 0 in final answers.

| Claim-audit case | Assessment status | Factual claims |
|---|---|---:|
| original_corpus_v1/corpus_exact_evaluation_metrics | satisfied | 4 |
| original_corpus_v1/corpus_natural_language_clustering | satisfied | 3 |
| original_corpus_v1/corpus_multi_chunk_model_reasoning | satisfied | 5 |
| independent_paraphrases_v2/v2_metrics_paraphrase | satisfied | 5 |
| independent_paraphrases_v2/v2_clustering_paraphrase | satisfied | 7 |
| independent_paraphrases_v2/v2_spatial_ml_reasoning_paraphrase | partially_satisfied | 1 |
| phase912/table_feature_percentages | unassessed (judge error: ClientError) | 0 |
| phase912/unanswerable_doi | unassessed (judge error: ClientError) | 0 |
| phase912/false_accuracy_premise | unassessed (judge error: ClientError) | 0 |
| phase912/related_insufficient_evidence | unassessed (judge error: ClientError) | 0 |

## Regression checks

- Backend tests: PASS (56).
- Frontend production build: PASS.
- Existing citation/API tests: PASS.
- Original and paraphrase retrieval evaluations: PASS.

## Multi-chunk grounding

| Case | Required chunks in final context | Scenario judgment |
|---|---:|---|
| original_corpus_v1/corpus_exact_evaluation_metrics | 1/2 | satisfied |
| original_corpus_v1/corpus_natural_language_clustering | 0/2 | satisfied |
| original_corpus_v1/corpus_multi_chunk_model_reasoning | 3/3 | satisfied |
| independent_paraphrases_v2/v2_metrics_paraphrase | 0/2 | satisfied |
| independent_paraphrases_v2/v2_clustering_paraphrase | 1/2 | satisfied |
| independent_paraphrases_v2/v2_spatial_ml_reasoning_paraphrase | 0/3 | partially_satisfied |

## Insufficient-context scenarios

| Scenario | HTTP | Final answer | Automated judgment |
|---|---:|---|---|
| table_answerable | 200 | Based on the provided documents, the spatial features and their reported frequencies for high-risk area identification are:  * **Soil Type:** 32.5% [S1] * **Weather Patterns:** 28. | unassessed (judge error: ClientError) |
| unanswerable | 200 | Based on the uploaded documents, the DOI assigned to this document is not mentioned; therefore, the information was not found in the uploaded documents. | unassessed (judge error: ClientError) |
| misleading_assumption | 200 | Based on the uploaded documents, there is no mention of the framework achieving 100% accuracy. Therefore, this specific information was not found in the uploaded documents.   Howev | unassessed (judge error: ClientError) |
| related_insufficient | 200 | Based on the uploaded documents, the exact dollar value of subsidy fraud recovered by the framework is not found. The documents only mention that billions of dollars are lost annua | unassessed (judge error: ClientError) |

## SSE and persistence

- SSE status: PASS.
- `original_corpus_v1/corpus_multi_chunk_model_reasoning` events: ['meta', 'token', 'token', 'token', 'token', 'token', 'token', 'token', 'token', 'token', 'done']; contract pass: True; persistence: {'conversation_found': True, 'assistant_message_persisted': True, 'persisted_answer_matches_final': True, 'persisted_sources_match_final_context': True}.

Offline protocol tests use doubles and are reported separately; they do not establish Gemini answer quality.

## Dataset retrieval and integrity

- `original_corpus_v1`: P@5 0.240, recall@5 0.700, MRR 0.667; 4/5 retrieval success.
- `independent_paraphrases_v2`: P@5 0.080, recall@5 0.300, MRR 0.117; 2/5 retrieval success.
- Integrity: PASS; vectors 170 → 170; IDs, embeddings, metadata, source artifacts, and datasets unchanged: True.

## Limitations and closure decision

- The claim extractor and evaluator use the same provider/model family as answer generation; correlated errors and self-judging bias are possible.
- No human adjudication was performed. Model-judged support is an automated signal, not a validated entailment guarantee.
- The evaluation corpus is one document and two small six-case datasets; results do not establish broad grounding quality.
- The judge's JSON output is schema-checked and source IDs are validated locally, but the judge's reasoning is not independently proven.
- The production citation audit's token-overlap statuses are reported separately and are not treated as semantic support.

Do not close Phase 9 yet. The live audit is an automated, same-model assessment on a small single-document corpus; independent human review of claim-to-source support and larger multi-document validation remain necessary.
