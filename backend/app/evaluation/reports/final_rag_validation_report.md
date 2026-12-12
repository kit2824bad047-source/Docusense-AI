# DocuSense AI - Final RAG Validation Report

## Scope and preservation

- Validation used synthetic fixtures, a local cached embedding model, and temporary upload/Chroma directories.
- No production document uploads, project SQLite databases, or `backend/chroma_db` vectors were used or changed by the validation pipeline.
- No existing evaluation report was overwritten.
- No Gemini/provider request was made during this resumed run. No provider timeout occurred.
- Git status is unavailable: the workspace and its immediate project directories contain no `.git` repository.
- A separate Chroma client shutdown-method probe initialized `C:\Users\LENOVO\AppData\Local\Temp\chroma.sqlite3`; it was left intact rather than risking deletion of a SQLite database.

## Stages

| Stage | Result | Evidence |
|---|---|---|
| 1. Synthetic documents | PASS | Created one synthetic DOCX, one TXT policy, and two synthetic team TXT records under `backend/app/evaluation/fixtures/final_rag_validation/`. |
| 2. DOCX extraction and retrieval | PASS | Extracted, chunked, locally embedded, and indexed the DOCX in temporary storage; a targeted query retrieved the expected Tern Archive evidence. |
| 3. TXT extraction and retrieval | PASS | Extracted, chunked, locally embedded, and indexed the TXT policy in temporary storage; a targeted query retrieved the expected Cedar desk evidence. |
| 4. Multi-document retrieval | PASS | A cross-document question retrieved both team records and the shared Cobalt Ledger evidence. |
| 5. Citations and unsupported question | PASS (offline checks) | Verified source-to-document/chunk citation mapping, rejected an invalid source ID, and returned the no-context fallback for an unsupported question with no retrieved evidence. No live model answer was evaluated. |
| 6. Two-user isolation | PASS | Two disposable accounts each retrieved their own indexed synthetic marker. Cross-account document listing and metadata access were excluded; cross-account RAG sources were absent. Temporary account and Chroma data were cleaned up. |
| 7. Backend and frontend regression | PASS | Backend `unittest` suite: 84 tests passed in 21.559 seconds. Frontend `npm run build`: passed; 2,288 modules transformed. |

## Synthetic fixtures

- `backend/app/evaluation/fixtures/final_rag_validation/docx_policy.docx`
- `backend/app/evaluation/fixtures/final_rag_validation/txt_policy.txt`
- `backend/app/evaluation/fixtures/final_rag_validation/team_red.txt`
- `backend/app/evaluation/fixtures/final_rag_validation/team_blue.txt`

Fixture contents are fictional and intended only for isolated validation.

## Previously completed evidence inspected

Earlier project reports were retained and inspected rather than overwritten:

- `day3_multi_document_retrieval_test_report.md`
- `day3_user_isolation_regression_report.md`
- `day4_live_gemini_validation_report.md`
- `day4_citation_grounding_report.md`
- `day4_conflicting_evidence_report.md`
- `day4_retrieval_quality_report.md`
- `day4_regression_test_report.md`
- `day5_two_user_browser_isolation_report.md`
- `day5_regression_report.md`

Those prior reports document earlier disposable/browser checks, including 10/10 live Gemini SSE responses in the Day 4 report. That is historical evidence, not a live-provider result from this resumed run.

## Limitations

- The resumed stages exercised extraction, local embedding/indexing, retrieval, citation mapping, and abstention without a live Gemini answer. They do not establish current live provider availability or semantic entailment.
- Citation validation confirms source mapping, not that a cited passage semantically entails a generated claim.
- Existing human semantic review remains incomplete as recorded by prior reports.
- Existing production data and the production Chroma collection were not independently recounted during this run.

## Run artifacts

- `final_rag_validation_report.md` - this report.
- `final_rag_validation_report.json` - machine-readable stage summary.
- `frontend/dist/` - output of the requested production build.

