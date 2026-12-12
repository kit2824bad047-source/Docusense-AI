# Day 6 health and smoke-test report

## Results

| Check | Result | Evidence |
|---|---|---|
| Focused Day 6 backend tests | **PASS** | 10 tests passed in 1.339 seconds. |
| Full backend suite | **PASS** | `python -m pytest -q`: 84 passed in 10.98 seconds. |
| Frontend production build | **PASS** | Vite transformed 2,288 modules; build completed in 0.632 seconds. |
| Local Compose configuration | **PASS** | `docker compose config --quiet`. |
| Production Compose configuration | **PASS** | Quiet validation with non-secret placeholder values. |
| Readiness endpoint with temporary Chroma | **PASS** | Existing temporary collection returned HTTP 200 with all four checks true. A real missing-collection smoke returned 503 and confirmed zero collections remained; the unit test also asserts the get-only call path. |
| Backup/restore with temporary Chroma | **PASS** | One synthetic vector and SQLite fixture restored; manifest verification passed. The documented CLI backup/verify/restore sequence also passed on disposable files. |
| Frontend key-shaped literal scan | **PASS** | Zero Google API-key-shaped values in source or production bundle. |
| Docker image build/start | **BLOCKED** | Docker Desktop Linux engine was unavailable. |
| Nginx runtime, live SSE through proxy, and uploads through container | **NOT RUN** | Requires a running container stack. Static configuration only was inspected. |
| Gemini live request/connectivity | **NOT RUN** | No external provider request was made; configured-key connectivity is not asserted. |
| Browser verification of deployed containers | **NOT RUN** | No containerized deployment was available. |

The full backend suite includes the existing authentication, document, RAG, citation, and SSE regression tests. No production Chroma writes, uploads, deletes, re-indexing, or Gemini requests were performed by these Day 6 tests.

## Production inventory

Read-only inventory after validation:

- `docusense_documents`: **170 vectors**.
- Upload inventory counts: metadata 1, original files 1, extractions 1, chunks 1, embeddings 1, vector-index entries 1, conversations 14.
- Authentication database: present; 0 users and 0 sessions.

These counts match the preceding Day 6 audit snapshot. A historical per-file hash baseline was unavailable, so count equality is not a byte-for-byte proof of unchanged production files.
