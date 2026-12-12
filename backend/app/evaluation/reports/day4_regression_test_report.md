# DocuSense AI - Day 4 Regression Test Report

## Results

- Full backend suite: 74 tests passed in 8.454 seconds
- Frontend production build: passed
- Live disposable Gemini calls: 10/10 returned HTTP 200 with done events
- Synthetic retrieval: 8/8 answerable cases retrieved expected evidence
- Browser testing: not performed

## Ownership checks

- Owner A private retrieval: no Owner B filename returned
- Owner B private document read: passed
- Owner A private document metadata: 404
- Owner A could not retrieve Owner B chunks

## Production integrity

- Before: 170 vectors
- After: 170 vectors
- Collection: docusense_documents
- Production documents, embeddings, collection, and Chroma vectors were not changed

## Phase status

Phase 9 remains PARTIAL. Independent human semantic review remains incomplete.
