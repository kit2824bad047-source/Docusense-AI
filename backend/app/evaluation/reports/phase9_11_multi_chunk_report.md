# Phase 9.11 — Multi-Chunk Retrieval and Document Structure

**Final status: PARTIAL**

Production retrieval settings, ChromaDB data, source artifacts, and evaluation labels were not changed. No Gemini generation or reindexing was performed.

## Experiment metrics

| Configuration | Dataset | P@5 | Recall@5 | MRR | Success | Multi-chunk complete@5 | Near-duplicate rate | Mean ms | P95 ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A_current_baseline | original_corpus_v1 | 0.240 | 0.700 | 0.667 | 4/5 | 1/3 | 0.000 | 136.45 | 176.12 |
| A_current_baseline | independent_paraphrases_v2 | 0.080 | 0.300 | 0.117 | 2/5 | 0/3 | 0.000 | 133.63 | 150.46 |
| B_no_current_reranker | original_corpus_v1 | 0.160 | 0.567 | 0.640 | 4/5 | 0/3 | 0.000 | 125.20 | 153.48 |
| B_no_current_reranker | independent_paraphrases_v2 | 0.120 | 0.367 | 0.207 | 3/5 | 0/3 | 0.000 | 122.57 | 142.69 |
| C_diversified | original_corpus_v1 | 0.240 | 0.700 | 0.667 | 4/5 | 1/3 | 0.000 | 154.39 | 182.09 |
| C_diversified | independent_paraphrases_v2 | 0.080 | 0.300 | 0.117 | 2/5 | 0/3 | 0.000 | 149.51 | 174.10 |
| D_controlled_neighbors | original_corpus_v1 | 0.240 | 0.700 | 0.667 | 4/5 | 1/3 | 0.000 | 129.07 | 144.10 |
| D_controlled_neighbors | independent_paraphrases_v2 | 0.080 | 0.300 | 0.117 | 2/5 | 0/3 | 0.000 | 125.47 | 150.86 |
| E_candidate_40 | original_corpus_v1 | 0.120 | 0.500 | 0.467 | 3/5 | 0/3 | 0.000 | 158.36 | 186.77 |
| E_candidate_40 | independent_paraphrases_v2 | 0.200 | 0.667 | 0.297 | 5/5 | 0/3 | 0.000 | 157.98 | 189.69 |
| E_candidate_80 | original_corpus_v1 | 0.160 | 0.567 | 0.533 | 4/5 | 0/3 | 0.000 | 180.06 | 209.88 |
| E_candidate_80 | independent_paraphrases_v2 | 0.200 | 0.667 | 0.447 | 5/5 | 0/3 | 0.000 | 174.44 | 234.01 |
| F_diversified_controlled_neighbors | original_corpus_v1 | 0.240 | 0.700 | 0.667 | 4/5 | 1/3 | 0.000 | 138.25 | 162.00 |
| F_diversified_controlled_neighbors | independent_paraphrases_v2 | 0.080 | 0.300 | 0.117 | 2/5 | 0/3 | 0.000 | 130.59 | 208.19 |
| G_local_cross_encoder | original_corpus_v1 | 0.240 | 0.733 | 0.700 | 4/5 | 1/3 | 0.000 | 3160.58 | 4444.27 |
| G_local_cross_encoder | independent_paraphrases_v2 | 0.200 | 0.667 | 0.590 | 5/5 | 0/3 | 0.000 | 3316.67 | 4750.65 |

## Six multi-chunk evaluation cases

| Dataset / case | Expected chunk IDs | Baseline semantic / BM25 / hybrid ranks | Final reranked positions | Expansion recovery | Miss diagnosis |
|---|---|---|---|---|---|
| original_corpus_v1 / corpus_exact_evaluation_metrics | IWil2XQ-hf2Qs_Ng-16e8d225b778d879, IWil2XQ-hf2Qs_Ng-e239dff0a364e717 | b778d879: 8/2/8; a364e717: None/7/5 | b778d879: 3; a364e717: 7 | b778d879=no; a364e717=no | a364e717: Present before reranking but ranked below top five by the final ranking stage. |
| original_corpus_v1 / corpus_natural_language_clustering | IWil2XQ-hf2Qs_Ng-971c02eb5472d308, IWil2XQ-hf2Qs_Ng-a0a14005a30017b9 | 5472d308: None/18/32; a30017b9: None/None/None | 5472d308: 53; a30017b9: 52 | 5472d308=no; a30017b9=yes | 5472d308: Present before reranking but ranked below top five by the final ranking stage.; a30017b9: Absent from both initial candidate lists but recovered by exact-overlap neighboring expansion; the reranker then left it outside top five. |
| original_corpus_v1 / corpus_multi_chunk_model_reasoning | IWil2XQ-hf2Qs_Ng-915c181392f65163, IWil2XQ-hf2Qs_Ng-d4a1b266ea6c102a, IWil2XQ-hf2Qs_Ng-f666403f76b37c02 | 92f65163: None/None/None; ea6c102a: None/5/12; 76b37c02: None/1/1 | 92f65163: 4; ea6c102a: 2; 76b37c02: 1 | 92f65163=yes; ea6c102a=no; 76b37c02=no | All expected chunks within top 5 |
| independent_paraphrases_v2 / v2_metrics_paraphrase | IWil2XQ-hf2Qs_Ng-16e8d225b778d879, IWil2XQ-hf2Qs_Ng-e239dff0a364e717 | b778d879: 10/5/9; a364e717: None/11/11 | b778d879: 7; a364e717: 18 | b778d879=no; a364e717=no | b778d879: Present before reranking but ranked below top five by the final ranking stage.; a364e717: Present before reranking but ranked below top five by the final ranking stage. |
| independent_paraphrases_v2 / v2_clustering_paraphrase | IWil2XQ-hf2Qs_Ng-971c02eb5472d308, IWil2XQ-hf2Qs_Ng-a0a14005a30017b9 | 5472d308: 9/5/14; a30017b9: 1/4/3 | 5472d308: 8; a30017b9: 4 | 5472d308=no; a30017b9=no | 5472d308: Present before reranking but ranked below top five by the final ranking stage. |
| independent_paraphrases_v2 / v2_spatial_ml_reasoning_paraphrase | IWil2XQ-hf2Qs_Ng-915c181392f65163, IWil2XQ-hf2Qs_Ng-d4a1b266ea6c102a, IWil2XQ-hf2Qs_Ng-f666403f76b37c02 | 92f65163: None/None/None; ea6c102a: 5/6/5; 76b37c02: None/None/None | 92f65163: None; ea6c102a: 10; 76b37c02: 20 | 92f65163=no; ea6c102a=no; 76b37c02=yes | 92f65163: Outside both modality candidate limits and not recovered as an exact-overlap neighbor of the configured top-ranked seeds.; ea6c102a: Present before reranking but ranked below top five by the final ranking stage.; 76b37c02: Absent from both initial candidate lists but recovered by exact-overlap neighboring expansion; the reranker then left it outside top five. |

## Table-aware retrieval

- Source DOCX tables/rows: 26 / 115.
- Rows preserved exactly in stored extraction: 112/115.
- Rows preserved exactly in at least one stored chunk: 112/115.
- Table-aware row BM25 experiment: Build an ephemeral BM25 corpus of one source-authored DOCX table row per document, including the table marker label and first-row context. Map matching rows to unchanged phase4-v1 chunk IDs using exact row text; rank original IDs by their best-scoring table row.

| Dataset | Current BM25 P@5 | Table-row BM25 P@5 | Current BM25 recall | Table-row BM25 recall |
|---|---:|---:|---:|---:|
| original_corpus_v1 | 0.200 | 0.120 | 0.633 | 0.400 |
| independent_paraphrases_v2 | 0.200 | 0.080 | 0.700 | 0.300 |

## Structure and formatting

- Paragraph styles: `{'Normal': 300}`; authored heading styles: 0.
- Native numbering properties: 0; textual numbered paragraphs: 14.
- Bold/italic runs: 109/13; source Caption styles: 0.
- Hierarchy conclusion: No reliable authored heading hierarchy was established: body paragraphs use Normal styling, native heading styles and list numbering are absent, font-size and bold signals also occur in table content, and explicit caption styles are absent. Preserve candidate text as text; do not assign inferred section metadata.

## CrossEncoder comparison

The CrossEncoder remains experimental. Its full metrics and timings are recorded under `cross_encoder_experiment`; it was not promoted. Small, single-document labels and CPU latency are insufficient evidence for production.

## Citation and safety

- Source/context mapping: PASS.
- Citation sanitizer checks: PASS.
- Multi-chunk context/source mapping: PASS; final-answer citation coverage: NOT_RUN.
- SSE citation protocol: PASS; streamed tokens remain provisional and do not certify citations.
- Claim entailment is not tested; lexical overlap or source-ID validity is not semantic proof.

## Integrity and regression

- Backend tests: PARTIAL (None).
- Frontend build: PARTIAL.
- ChromaDB integrity: PASS; 170 vectors; IDs, embeddings, metadata, source artifacts, and datasets unchanged.

## Limitations and production decision

- Only two six-case datasets are available; each has five answerable cases and both use the same single agricultural-fraud document.
- Multi-chunk completeness is an exact relevant-chunk-ID top-k measure; it does not judge whether the retrieved text semantically supports an answer.
- The table-row BM25 ablation maps only exact source table rows to old chunk IDs; it is not comparable to a complete table-aware embedding or hybrid index.
- Only 112/115 source table rows were matched exactly through existing flattened extraction/chunk text; any row-level repair requires a separately approved shadow-index migration.
- No live Gemini generation was performed; citation validation and SSE protocol tests do not establish answer quality.
- The CrossEncoder remains an experimental, general-domain model; neither its scores nor citation overlap establish semantic entailment.

Production settings remain unchanged. No reindex, collection mutation, or Phase 10 work was performed.
