# Day 5 Regression Report

## Automated checks

| Check | Result | Count / duration |
|---|---|---|
| Backend full suite: `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` | PASS | 74 tests; 11.038 seconds |
| Frontend production build: `npm run build` | PASS | 2,288 modules transformed; 1.50 seconds |
| Live browser Gemini/SSE calls | PASS | 4 requests completed; no mocked provider responses |
| Responsive Chat and Workspace checks | PASS | 6 page/viewport combinations; no page-level horizontal overflow after fix |
| Production ChromaDB integrity | PASS | Read-only count after tests: 170 vectors |

The backend suite includes authentication, owner-filtered retrieval, conversation ownership, session revocation, rate limiting, migration rollback, multi-document extraction, citation mapping, retrieval, and SSE contract coverage.

## Browser checks

Registration, incorrect-login messaging, duplicate-upload handling, multi-file upload, document processing, per-user library visibility, selected/all-document scopes, citation metadata, saved conversation history, deletion confirmation, logout, theme toggling, and responsive layouts were exercised using disposable data. Four live Gemini answers were rendered through the existing SSE interface.

## Preservation

- The isolated browser server used temporary upload and ChromaDB paths.
- The production collection was accessed only through `get_collection(...).count()` for the final integrity check; it remained at 170 vectors.
- No production uploads, collection entries, embedding model, Gemini configuration, or Phase 9 evaluation artifacts were changed.
- Phase 9 remains `PARTIAL`; no human review was performed or recorded.

## Limitations

There is no automated frontend test runner. Browser execution used different local origins rather than separate browser contexts. PDF/DOCX browser upload, public TLS, the production reverse proxy, real devices, and assistive-technology testing were not performed. Browser test wall-clock duration was not measured.
