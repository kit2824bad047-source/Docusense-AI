# Phase 9 Independent Human Review Guide

## Package summary

- Complete factual claims included: 44
- Separate unassessed answer-case records included: 3
- CSV records in total: 47
- Missing evidence markers: 1

## Purpose

This package provides the claims, original questions, generated answers, citation IDs, cited chunk text, document references, and automated judge decisions needed for independent human grounding review.

## Review labels

- Fully supported
- Partially supported
- Unsupported
- Citation does not support claim
- Insufficient source context

Leave `human_reviewer_decision` blank until a person makes an independent decision. Leave `reviewer_comments` blank if no comment is needed.

Do not overwrite or convert the `automated_judge_result` field. Automated results are separated evidence and may disagree with human review.

## Review workflow

1. Open `phase9_human_review_44_claims.csv` in Excel, LibreOffice, or a text editor.
2. Filter `record_type` to `claim` for the 44 factual claims.
3. Read the original question, generated answer, factual claim, citation IDs, actual cited source text, and document reference.
4. Choose one of the five review labels in `human_reviewer_decision`.
5. Explain disagreements or uncertainty in `reviewer_comments`.
6. Treat `UNAVAILABLE` and `missing evidence` markers as unresolved evidence, not as support.
7. Review `record_type=unassessed_answer_case` rows separately.

## Three previously unassessed answer cases

### `independent_paraphrases_v2/v2_spatial_ml_reasoning_paraphrase`

- Original question: How does spatial autocorrelation analysis work alongside the classifier ensemble, and how are the model weights selected?
- Generated answer: Based on the provided documents, there is no mention of how spatial autocorrelation analysis works alongside a "classifier ensemble," nor is there any information explaining how model weights are selected. 

The information was not found in the uploaded documents.
- Factual claims: UNAVAILABLE or absent in the Phase 9.13 assessment
- Evidence status: UNASSESSED

### `phase912/related_insufficient_evidence`

- Original question: What exact dollar value of subsidy fraud did the framework recover?
- Generated answer: The information regarding the exact dollar value of subsidy fraud that the framework recovered was not found in the uploaded documents.
- Factual claims: UNAVAILABLE or absent in the Phase 9.13 assessment
- Evidence status: UNASSESSED

### `phase912/unanswerable_doi`

- Original question: What DOI is assigned to this document?
- Generated answer: I couldn't find that information in the uploaded documents.
- Factual claims: UNAVAILABLE or absent in the Phase 9.13 assessment
- Evidence status: UNASSESSED

## Missing evidence

- phase912/false_accuracy_premise claim 'Based on the uploaded documents, the framework did not achieve 100% accuracy, and the information regarding a 100% accuracy rate is not found in the uploaded documents.': no associated citation
