# Day 4.1 Ownership Isolation Audit

## Result

**The reported filenames do not demonstrate cross-user leakage.** In the original Day 4 runner, `private_search` is sent with Owner A's bearer token. Both `Report A.pdf` and `Report B.docx` are assigned to Owner A in the synthetic corpus setup. The Owner B-only fixture is a separate document, `Private Report.txt`, owned by Owner B. The runner's assertion excludes that private filename from Owner A's results.

The original Day 4 fields therefore mean:

- `private_search_status: 200`: Owner A's authenticated semantic search succeeded.
- `private_search_filenames: ["Report B.docx", "Report A.pdf"]`: these are the two synthetic documents owned by Owner A, not Owner B's private document.
- `owner_b_private_status: 200`: Owner B can read their own `doc-b-private` metadata.
- `owner_a_private_status: 404`: Owner A cannot read that metadata.
- `owner_a_cannot_retrieve_owner_b_chunks: true`: the Owner A search did not return `Private Report.txt`.

The naming of `private_search` and `private_search_filenames` was ambiguous; the evidence was not a failing isolation result. The original `day4_quality_report.json` is preserved unchanged for traceability. The reproduction output is recorded separately in `day4_1_ownership_audit_results.json`.

## Independent disposable reproduction

Reproduce with:

```powershell
cd "C:\Users\LENOVO\Documents\DocuSense AI\backend"
.\.venv\Scripts\python.exe -m app.evaluation.run_day4_1_ownership_audit
```

The runner creates two disposable users, one document per user, a temporary SQLite auth store, and a temporary Chroma collection. It makes **zero live Gemini calls** and does not open the production collection. Synthetic source text is used only for the test and is not included in the report.

| Test | User / scope | HTTP status | Result |
|---|---|---:|---|
| Semantic retrieval | Owner A; query targeting Owner B's unique marker | Service-level | Only Owner A's document/chunk returned |
| BM25 keyword retrieval | Owner A; exact Owner B-only marker | Service-level | Empty result |
| Hybrid fusion and reranking | Owner A; semantic + keyword + reranker | Service-level | Owner B absent from reranker input and final results |
| Adjacent expansion | Owner A; expansion attempted from Owner B seed | Service-level | No adjacent private chunk returned |
| Semantic search API | Owner A; all authorized documents | 200 | Only Owner A's document/chunk returned |
| Selected document | Owner A; Owner B document | 404 | Rejected before retrieval |
| Selected document | Owner A; Owner A document | 200 | Only Owner A source returned |
| All-document context, prompt, and SSE | Owner A | 200 | Owner B source and unique marker absent |
| Direct metadata access | Owner A; Owner B document | 404 | Rejected |
| Unauthorized deletion | Owner A; Owner B document | 404 | Metadata and vectors remain |
| Own-document access | Owner B; own document and semantic search | 200 | Owner B can access own metadata/chunks |
| Own BM25 access | Owner B; own marker | Service-level | Owner B chunk returned |

BM25 and hybrid retrieval have no standalone HTTP endpoints; these stages were exercised directly through the backend services. Their service-level results are explicitly marked as such in the machine-readable output.

## Retrieval-stage trace

Owner filtering is applied to Chroma semantic and keyword queries. `RetrievalService.search` passes the authenticated owner to both sources before fusion, passes it to adjacent-chunk retrieval, and reranks only the resulting authorized candidates. The chat preparation path passes the owner to retrieval before context assembly; the tested captured prompt and SSE response contained only Owner A evidence. A selected document is owner-checked before retrieval. Direct metadata and delete routes also check ownership.

## Root cause and code changes

- **Root cause:** ambiguous report field naming; the two returned “Report A/B” filenames are both Owner A-owned fixtures.
- **Security defect reproduced:** no.
- **Production code fix required:** no.
- **Audit code added:** `run_day4_1_ownership_audit.py`, an isolated reproducible check.
- **Machine-readable correction:** `day4_1_ownership_audit_results.json`, retained separately; historical Day 4 JSON was not overwritten.

## Data integrity and limitations

The disposable collection contained 3 vectors before and after the audit. The production collection was not opened by the audit runner. A separate read-only verification observed **170 production vectors**, one document metadata file, and one stored upload file. No production write, deletion, re-index, or embedding generation was performed. No pre/post content hash baseline was captured, so this audit does not claim a byte-for-byte comparison of the production upload.

This reproduction validates ownership filtering and API denial behavior with controlled test data; it is not an independent security certification. The SSE test uses a capturing stub LLM to inspect the prompt/response boundary, not a live Gemini request.
