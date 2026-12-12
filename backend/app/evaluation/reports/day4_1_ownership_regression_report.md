# Day 4.1 Ownership Regression Report

## Results

- **Disposable ownership audit:** 12/12 checks passed.
- **Backend regression suite:** 74 passed, 0 failed, 9.292 seconds.
- **Frontend production build:** passed; Vite completed in 598 ms.
- **Production ChromaDB:** read-only count was 170 vectors.
- **Production uploads:** read-only count was 1 metadata JSON and 1 stored file.
- **Production mutation:** none performed by the audit or regression commands.
- **Live Gemini calls:** 0 for the Day 4.1 ownership reproduction.
- **Phase 9:** artifacts were not modified; human-review status remains unchanged.

## Coverage

The backend suite included authentication and unauthenticated-route checks, ownership and conversation checks, migration rollback, rate limiting, Day 3 multi-document behavior, citation mapping, retrieval, SSE lifecycle, and existing RAG regressions.

The dedicated isolated audit additionally verified:

- Owner A's semantic, keyword, and hybrid search isolation.
- Ownership isolation before reranking and during adjacent-chunk expansion.
- Selected-document rejection and all-authorized-document context isolation.
- No Owner B marker in captured prompt or SSE response.
- Direct metadata denial and unauthorized deletion denial with Owner B's vectors retained.
- Owner B's access to their own metadata and retrieval results.

The complete per-case users, scopes, status codes, document IDs, filenames, chunk IDs, expected outcomes, and actual outcomes are in `day4_1_ownership_audit_results.json`.

## Commands executed

```powershell
cd "C:\Users\LENOVO\Documents\DocuSense AI\backend"
.\.venv\Scripts\python.exe -m app.evaluation.run_day4_1_ownership_audit
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

cd "C:\Users\LENOVO\Documents\DocuSense AI\frontend"
npm run build
```

The temporary test collection contained 3 vectors before and after the audit. The audit runner uses a temporary SQLite store and Chroma directory; production data was not used for test operations.

## Remaining limitations

- BM25 and hybrid stages have no standalone HTTP endpoints; those stages were tested at service level. Semantic and chat paths were exercised through HTTP.
- The SSE ownership check used a capturing stub LLM and did not make a Gemini request.
- Production data was verified by read-only counts after the work. No baseline file hash was captured, so byte-for-byte production upload comparison is not claimed.
