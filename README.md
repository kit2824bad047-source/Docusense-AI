# DocuSense AI

> **Upload. Understand. Ask. Discover.**

DocuSense AI is a final-year B.Tech Artificial Intelligence and Data Science project designed as an intelligent document understanding and question-answering platform.

## Phase 9.13 reproduction

Run the grounding recovery from the backend environment:

```powershell
cd "C:\Users\LENOVO\Documents\DocuSense AI\backend"
.\\.venv\\Scripts\\python.exe -m app.evaluation.run_phase913_grounding_recovery --attempts 3
```

This creates the following new isolated deliverables under `backend/app/evaluation/reports/`:

- `phase9_13_grounding_recovery_report.json`
- `phase9_13_grounding_recovery_report.md`
- `phase9_13_human_review_template.csv`

The runner preserves the Phase 9.12 report and production ChromaDB. It does not rebuild the collection, reindex, regenerate embeddings, change retrieval settings, replace the reranker, or modify evaluation datasets. Human-review decisions in the CSV must remain `PENDING` until an independent reviewer completes them.

## Phase 9.14 reproduction

Generate the independent human-review closure report without fabricating decisions:

```powershell
cd "C:\Users\LENOVO\Documents\DocuSense AI\backend"
.\\.venv\\Scripts\\python.exe -m app.evaluation.run_phase914_closure_audit
```

An independent reviewer should use `backend/app/evaluation/reports/phase9_13_human_review_template.csv`. After completing the review, provide the reviewed CSV to the closure runner:

```powershell
.\\.venv\\Scripts\\python.exe -m app.evaluation.run_phase914_closure_audit --reviewed-csv "C:\path\to\phase914_reviewed_claims.csv"
```

The optional reviewed CSV must contain final human decisions and must not contain `PENDING` values. The runner will create `phase9_14_reviewed_claims.csv` only when a complete review is supplied. Human-review labels are: `Fully supported.`, `Partially supported.`, `Unsupported.`, `Citation does not support claim.`, and `Insufficient source context.`.

---

## Phase 1: Project Initialization

Phase 1 establishes the decoupled full-stack foundation:

- **Frontend:** React, Vite, JavaScript, Tailwind CSS, React Router, Axios, Lucide React
- **Backend:** Python, FastAPI, Uvicorn, Pydantic Settings (modular package layout)
- **Communication:** Centralized Axios client (`/api` prefix) with Vite dev proxy and FastAPI CORS configuration
- **Health Check:** Real `GET /api/health` endpoint reporting service status, version, environment, runtime, and UTC timestamp

> **Note:** AI pipelines, document parsing, and ChromaDB embeddings are intentionally deferred to subsequent phases.

---

## Project Structure

```text
DocuSense AI/
├── .env.example
├── .gitignore
├── README.md
├── backend/
│   ├── .venv/                  # Local Python virtual environment (gitignored)
│   ├── requirements.txt
│   ├── uploads/                # Local uploaded document storage (gitignored)
│   ├── chroma_db/              # Local ChromaDB persistence directory (gitignored)
│   └── app/
│       ├── __init__.py
│       ├── main.py             # FastAPI application factory & middleware
│       ├── api/
│       │   ├── __init__.py
│       │   ├── router.py       # Central /api router
│       │   └── routes/
│       │       ├── __init__.py
│       │       └── health.py   # GET /api/health
│       ├── core/
│       │   ├── __init__.py
│       │   └── config.py       # Environment-driven settings
│       ├── models/             # Reserved for Phase 2+
│       ├── schemas/
│       │   ├── __init__.py
│       │   └── health.py       # HealthCheckResponse model
│       ├── services/           # Reserved for Phase 2+
│       └── utils/              # Reserved for Phase 2+
└── frontend/
    ├── .env.example
    ├── index.html
    ├── package.json
    ├── vite.config.js          # Vite + Tailwind CSS v4 + /api proxy
    └── src/
        ├── main.jsx
        ├── App.jsx             # Routes & ThemeProvider
        ├── index.css           # Tailwind CSS v4 + custom theme rules
        ├── context/
        │   └── ThemeContext.jsx
        ├── services/
        │   └── api.js          # Centralized Axios client
        ├── components/
        │   ├── common/
        │   │   ├── Badge.jsx
        │   │   ├── Button.jsx
        │   │   ├── Card.jsx
        │   │   └── ThemeToggle.jsx
        │   └── layout/
        │       ├── Footer.jsx
        │       ├── MainLayout.jsx
        │       └── Navbar.jsx
        └── pages/
            ├── HomePage.jsx
            ├── WorkspacePage.jsx
            └── NotFoundPage.jsx
```

---

## Prerequisites

- **Python** 3.11+
- **Node.js** 20+ and **npm**

---

## Environment Setup

1. Copy the root environment template if you want to customize backend settings:

   ```powershell
   Copy-Item .env.example .env
   ```

2. Optionally copy the frontend environment template if you want to override the backend proxy target:

   ```powershell
   Copy-Item frontend\.env.example frontend\.env
   ```

---

## Installation & Startup

### 1. Backend (FastAPI)

From the project root (`DocuSense AI`):

```powershell
# Create virtual environment (first time only)
python -m venv backend\.venv

# Activate virtual environment (PowerShell)
.\backend\.venv\Scripts\Activate.ps1

# Install dependencies
pip install -r backend\requirements.txt

# Start the FastAPI server from inside the backend directory
cd backend
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- API Base URL: `http://127.0.0.1:8000`
- Health Endpoint: `http://127.0.0.1:8000/api/health`
- Interactive Docs (Swagger UI): `http://127.0.0.1:8000/docs`

### 2. Frontend (React + Vite)

Open a new terminal from the project root (`DocuSense AI`):

```powershell
cd frontend

# Install dependencies (first time only)
npm install

# Start the Vite development server
npm run dev
```

- Frontend URL: `http://localhost:5173`
- Requests to `/api/*` are proxied automatically to `http://127.0.0.1:8000` via `vite.config.js`.

---

## Production Build Verification (Frontend)

```powershell
cd frontend
npm run build
```

---

## Phase 9: Advanced RAG

Chat retrieval combines the existing ChromaDB semantic search with local BM25 keyword search, normalizes only scores available from each modality, and applies a local lexical reranker. For relevant candidates it can also include adjacent stored chunks when their text boundaries have at least 30 exact overlapping characters; this does not create embeddings or infer similarity scores. The embedding model and current ChromaDB collection are unchanged. Semantic and keyword weights, candidate count multiplier, and reranking can be configured with `RAG_SEMANTIC_WEIGHT`, `RAG_KEYWORD_WEIGHT`, `RAG_RETRIEVAL_CANDIDATE_MULTIPLIER`, and `RAG_RERANK_ENABLED`. Chunk size and overlap remain configurable per chunking request.

Global retrieval stays relevance-ranked. Questions that explicitly compare or ask across documents receive document-diverse evidence, grouped by filename in the Gemini prompt. Context assembly removes duplicate chunks, retains page and section metadata, and obeys the configured context-character limit. Answers with no citation, or citations not mapped to retrieved source IDs, use the existing no-context fallback.

### Safe re-indexing

Re-indexing is never automatic. Preview first:

```powershell
Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/documents/<document-id>/reindex `
  -ContentType 'application/json' `
  -Body '{"confirm":false,"chunk_size":800,"chunk_overlap":120}'
```

The preview reports the current vector count and proposed chunk count without modifying chunks, embeddings, or vectors. To apply, repeat with `"confirm":true`. Matching chunk embeddings are reused; the current vector index is kept until the new index has been written successfully.

### Offline evaluation

The labelled synthetic dataset is `backend/app/evaluation/dataset.json`. The evaluator does not call Gemini or fabricate predictions; provide one saved prediction per dataset case:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.evaluation.run_evaluation --predictions path\to\predictions.json --k 5
```

Predictions use a top-level `cases` array with `case_id`, `retrieved_chunk_ids`, `sources` (`source_id`, `chunk_id`, and `relevant_text`), and `answer`. The report includes precision/recall@K, MRR, duplicate retrieval rate, answer relevance, groundedness, citation validity/coverage, and no-context fallback accuracy, each with its formula and denominator. Groundedness is explicitly a token-overlap proxy, not entailment verification; citation checks verify source-ID mapping, not semantic claim-to-source entailment.

For live validation against the configured Gemini provider and current ChromaDB collection, run:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.evaluation.run_live_validation --repetitions 3
```

This sends real retrieval context to the configured Gemini API, exercises `/chat/ask` and `/chat/stream`, and writes a report to `backend/app/evaluation/reports/phase9_live_validation.json`. The report excludes raw retrieved excerpts and credentials. It verifies source, document, filename, and stored page-reference mappings. Claim audits use lexical overlap only; human review is still required for semantic entailment. The bundled six-case labels are synthetic and must be replaced with labels matching the live corpus before their retrieval metrics can estimate production quality.

The corpus-aligned Phase 9.5 labels are kept separately in `backend/app/evaluation/dataset_corpus_v1.json`; the original synthetic dataset is unchanged. Run the longer corpus evaluation and write its report separately:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.evaluation.run_live_validation `
  --dataset .\app\evaluation\dataset_corpus_v1.json `
  --output .\app\evaluation\reports\phase9_5_corpus_validation.json `
  --repetitions 10
```

The report includes manual source-chunk references, per-query relevance labels and rankings, retrieval and generation timings, and before/after corpus hashes. Its claim-support audit remains a lexical proxy and does not prove semantic entailment.

### Phase 9.7 retrieval and streaming validation

Run the final corpus-aligned retrieval evaluation and local benchmark:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.evaluation.run_phase97_final_stabilization `
  --repetitions 20 `
  --backend-tests PASS `
  --backend-test-count 51 `
  --frontend-build PASS
```

The evaluator runs the unchanged Phase 9.5 corpus-aligned dataset plus the separately stored, manually reviewed `dataset_corpus_v2_independent_paraphrases.json`. It records retrieval stages, top-five ranks/scores, corpus hashes, and single-pass latency with and without adjacent expansion; it does not call Gemini, mutate ChromaDB, or regenerate stored embeddings. The report is written to `backend/app/evaluation/reports/phase9_7_final_stabilization.json`. Citation text is provisional during SSE token delivery; citation markers are withheld until the final answer is sanitized and mapped to retrieved source metadata. Lexical claim support is not semantic entailment. A `PARTIAL` report is expected while the original clustering case remains a top-five miss or live provider/network-disconnect validation is incomplete.

### Phase 9.8 retrieval generalization audit

Run the read-only embedding, candidate-stage, and controlled retrieval experiments:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.evaluation.run_phase98_generalization_audit `
  --repetitions 20 `
  --backend-tests PASS `
  --backend-test-count 51 `
  --frontend-build PASS
```

The audit compares the unchanged corpus-aligned datasets, computes query-to-stored-chunk cosine similarities, records candidate rankings for failed cases, and evaluates semantic-only, BM25-only, hybrid, pseudo-relevance expansion, candidate-limit, and section-title variants. It performs no Gemini calls, writes no vectors, and does not change production retrieval settings. Results are saved to `backend/app/evaluation/reports/phase9_8_generalization_audit.json`; the report remains `PARTIAL` because the test sets are small and share a single source corpus.

### Phase 9.9 hybrid ranking calibration

Run the read-only fusion, reranking, and lexical retrieval experiments:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.evaluation.run_phase99_hybrid_calibration `
  --repetitions 10 `
  --backend-tests PASS `
  --backend-test-count 51 `
  --frontend-build PASS
```

The evaluator compares normalized weighted fusion, unweighted RRF, and weighted RRF at candidate limits 20, 40, and 80, with reranking enabled and disabled. It separately probes suffix stemming, corpus-vocabulary-gated synonyms, corpus-verified acronym expansion, and Unicode-normalized keyword matching. It does not modify production configuration, datasets, or ChromaDB. The report is saved to `backend/app/evaluation/reports/phase9_9_hybrid_calibration.json`; any retrieval alternative requires separate approval and stronger independently labelled validation.

### Phase 9.10 document structure and reranker investigation

Run the read-only comparison of current retrieval with reranking disabled, the existing lexical reranker, and the locally cached MS MARCO CrossEncoder:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.evaluation.run_phase910_structure_reranker `
  --repetitions 5 `
  --backend-tests PASS `
  --backend-test-count 51 `
  --frontend-build PASS
```

The CrossEncoder is loaded from the local Hugging Face cache only; it is not downloaded or used in production. The report includes both unchanged corpus datasets, DOCX structure findings, citation/source mapping checks, latency, and before/after ChromaDB integrity. It does not call Gemini, create a shadow collection, reindex, modify production settings, or change stored data. Results are saved to `backend/app/evaluation/reports/phase9_10_structure_reranker_report.json`; the current chunk-ID labels are not treated as valid labels for any hypothetical changed chunk boundaries.

### Phase 9.11 multi-chunk retrieval and structure evaluation

Run the read-only evaluation and regression suite from the project root:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
Set-Location ..\frontend
npm run build
Set-Location ..\backend
.\.venv\Scripts\python.exe -m app.evaluation.run_phase911_multi_chunk_evaluation `
  --repetitions 3 `
  --backend-tests PASS `
  --backend-test-count 51 `
  --frontend-build PASS
```

The evaluator compares the unchanged corpus-aligned and independently paraphrased datasets across the current baseline, no reranker, diversification, bounded neighboring expansion, larger candidate limits, their combination, and a locally cached experimental CrossEncoder. It also runs an ephemeral table-row BM25 ablation and checks citation/source mapping, SSE protocol tests, and before/after hashes. It does not call Gemini, alter production retrieval settings, modify datasets or source artifacts, write to ChromaDB, regenerate embeddings, or reindex. The local CrossEncoder must already be cached; it is not downloaded by this command. Reports are written to `backend/app/evaluation/reports/phase9_11_multi_chunk_report.json` and `backend/app/evaluation/reports/phase9_11_multi_chunk_report.md`. Final-answer citation coverage and semantic entailment remain unverified without actual generated answers; citation mapping and SSE protocol checks are not evidence of live generation quality.

### Phase 9.12 answer grounding and citation audit

Run the backend tests, frontend build, retrieval datasets, and isolated grounding audit:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
Set-Location ..\frontend
npm run build
Set-Location ..\backend
.\.venv\Scripts\python.exe -m app.evaluation.run_phase912_grounding_audit `
  --backend-tests PASS `
  --backend-test-count 56 `
  --frontend-build PASS
```

With `GEMINI_API_KEY` configured, the audit attempts up to ten controlled answer-generation requests and claim-audit requests to the configured Gemini model; one multi-chunk request is exercised through the live SSE endpoint. A deterministic no-context fallback does not require a provider or judge request. The audit evaluates the unchanged original and independent-paraphrase datasets, all six existing multi-chunk cases, and separate table, unanswerable, misleading-premise, and insufficient-evidence scenarios. Conversation writes use a temporary directory. ChromaDB, embeddings, metadata, source files, and labels are read-only. The report excludes credentials; retrieved text is sent to the configured Gemini provider as part of this explicitly live test. Use `--skip-live` to run retrieval and integrity checks without provider calls. Reports are saved to `backend/app/evaluation/reports/phase9_12_answer_grounding_report.json` and `backend/app/evaluation/reports/phase9_12_answer_grounding_report.md`.

The claim judge is an automated assessment using the same model family as generation, not independent human review. Citation ID mapping and production lexical audit statuses are not semantic entailment proof. The final status remains `PARTIAL` unless the evidence justifies a stronger conclusion; Phase 9.12 is not a production behavior change.

### Phase 9.6 retrieval diagnosis

Run the reproducible retrieval comparison against the unchanged corpus-aligned Phase 9.5 dataset:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.evaluation.run_phase96_diagnostics --repetitions 5
```

This command runs the original semantic and BM25 stages, replays the saved Phase 9.5 fusion behavior as a baseline, runs the current retrieval pipeline and three additional paraphrases, records stage rankings/scores and local latency, and writes `backend/app/evaluation/reports/phase9_6_retrieval_improvement.json`. It reads ChromaDB and does not call Gemini, modify the collection, or regenerate embeddings. Paraphrase labels inherit the original case labels and are not independently human-reviewed. The report keeps the phase status `PARTIAL` when known retrieval cases still fail; lexical reranking and adjacent-chunk evidence are not semantic entailment verification.

### Backend tests

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Phase 10: final readiness and deployment

Phase 10 verifies the existing application without rebuilding ChromaDB, changing the embedding model, replacing Gemini, or deleting Phase 9 evidence.

### Phase 10 verification

Run the backend suite and frontend production build:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
Set-Location ..\frontend
npm run build
Set-Location ..
```

Start the backend:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In another terminal, verify live health and state:

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/health
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/chat/health
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/documents
```

Do not re-index or delete documents unless those actions are explicitly intended. Re-indexing remains preview-first and requires `confirm: true`.

### Docker deployment

Provide Gemini configuration through a deployment secret or process environment; never commit a real key:

```powershell
$env:GEMINI_API_KEY = '<your-key>'
docker compose up --build
```

Open `http://localhost`. Docker Compose mounts the existing `backend/uploads` and `backend/chroma_db` directories so the current collection is preserved.

The frontend Nginx container serves the built SPA, supports refresh routes, and proxies `/api/*` to the backend container. The backend container runs Uvicorn on port 8000.

Stop the containers:

```powershell
docker compose down
```

For an internet-facing deployment, configure authentication, authorization, TLS, rate limiting, persistent storage, backups, and CORS for the public frontend origin.

### Authentication status

Day 1 authentication is implemented. The backend uses SQLite accounts and opaque bearer sessions. Passwords are PBKDF2-HMAC-SHA256 hashes with unique salts; session tokens are stored only by hash. Document, chat, vector, and conversation endpoints require authentication and enforce owner checks. Public deployment still requires TLS, rate limiting, and hardened browser-session decisions.

### Day 1 legacy ownership migration

The first registered user claims existing unowned document metadata and conversations. Before changing ownership metadata, the application creates a timestamped backup under `backend/uploads/auth-migration-backups`. ChromaDB ownership metadata is updated in place without embedding regeneration or collection rebuilding.

Authentication data is persisted at `backend/uploads/auth.sqlite3`. Back it up together with uploads and ChromaDB.

### Phase 10 reports

- `backend/app/evaluation/reports/phase10_implementation_report.md`
- `backend/app/evaluation/reports/phase10_end_to_end_test_report.md`

### Readiness limitations

- Phase 9 remains `PARTIAL` until independent human review supplies all decision fields.
- Gemini and lexical claim audits are not semantic entailment or independent human validation.
- Public deployment needs authentication/authorization, TLS, abuse controls, backup procedures, and browser validation.

## Day 2 security hardening

Registration and login are rate-limited in SQLite using the client IP, endpoint, fixed window, and configurable limits:

```text
AUTH_RATE_LIMIT_WINDOW_SECONDS=900
AUTH_RATE_LIMIT_MAX_REQUESTS=5
```

The shared SQLite rate-limit table works across workers that share `backend/uploads/auth.sqlite3`. A distributed Redis/PostgreSQL limiter is recommended for horizontally scaled deployments.

Sessions remain opaque bearer sessions: 30-day expiration, secure random tokens, SHA-256 token hashes, logout revocation, logout-all revocation, and periodic expired-session cleanup are enforced. The browser currently stores the bearer token in local storage. HTTP-only secure cookies were deferred because a partial cookie migration could break SSE and require CSRF hardening.

The legacy migration only claims metadata/conversations that have no `owner_id`; already-owned records are excluded. It creates a timestamped backup and can roll back metadata, conversations, and ChromaDB. Migration tests run only against disposable directories.

### Migration rollback

1. Stop the application.
2. Locate `backend/uploads/auth-migration-backups/<timestamp>/`.
3. Restore `auth.sqlite3` if account/session state must be restored.
4. Restore `metadata/` and `conversations/` to `backend/uploads/`.
5. Restore `chroma_db/` to `backend/chroma_db/` only when ownership metadata rollback is required.
6. Start the application and verify health, document inventory, conversations, and collection state.

See `backend/app/evaluation/reports/day2_backup_and_roll_back.md` before production rollback.

## Day 4 retrieval quality and live Gemini validation

Run the synthetic disposable retrieval benchmark without provider calls:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.evaluation.run_day4_quality
```

Run disposable live Gemini and two-user isolation validation only with `GEMINI_API_KEY` configured:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.evaluation.run_day4_quality --live
```

The runner creates temporary uploads and a temporary ChromaDB collection. It does not clear or reindex the production collection. Live calls are made only to the configured Gemini provider and disposable documents.

Day 4 reports:

- `backend/app/evaluation/reports/day4_implementation_report.md`
- `backend/app/evaluation/reports/day4_retrieval_quality_report.md`
- `backend/app/evaluation/reports/day4_live_gemini_validation_report.md`
- `backend/app/evaluation/reports/day4_citation_grounding_report.md`
- `backend/app/evaluation/reports/day4_conflicting_evidence_report.md`
- `backend/app/evaluation/reports/day4_performance_report.md`
- `backend/app/evaluation/reports/day4_regression_test_report.md`

The synthetic dataset is `backend/app/evaluation/day4_multi_document_dataset.json`. Results are not real-world accuracy. Live Gemini citation mapping is not independent human claim verification. Browser testing was not performed.

## Day 3 multi-document RAG

The workspace supports selecting up to 10 PDF, DOCX, or TXT files for one upload request. Repeated byte-identical uploads by the same owner return HTTP 409 and identify the existing document ID.

Chat supports two retrieval scopes:

- **Selected document:** set the document selector to one owned document.
- **All documents:** leave the selector on All documents. Retrieval is owner-filtered and cross-document comparisons receive evidence grouped by filename.

Every source shown in chat must retain its document ID, filename, chunk ID, and any reliable PDF page references. If no relevant owned context is retrieved, the existing safe fallback is used.

Processing status values are `uploaded`, `extracting`, `extracted`, `chunked`, `embedded`, `indexed`, and `processing_failed`.

Day 3 reports:

- `backend/app/evaluation/reports/day3_implementation_report.md`
- `backend/app/evaluation/reports/day3_multi_document_retrieval_test_report.md`
- `backend/app/evaluation/reports/day3_citation_integrity_report.md`
- `backend/app/evaluation/reports/day3_user_isolation_regression_report.md`

## Day 5: frontend and browser validation

The authenticated workspace supports PDF, DOCX, and TXT uploads (up to 10 files per request and 25 MB per file), document processing, selected-document or all-authorized-document chat, saved conversations, and source citations. Uploaded documents must be extracted, chunked, embedded, and indexed before they are ready for chat. Chat answers use the existing Gemini integration and SSE stream; citations are shown with retrieved source metadata.

The browser still stores opaque bearer sessions in local storage. Cookie sessions were not introduced because a safe migration also needs CSRF protection and a compatible SSE authentication design.

### Reproduce the automated checks

From the project root:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
Set-Location ..\frontend
npm run build
```

The Day 5 browser run used disposable users, documents, uploads, and a temporary ChromaDB directory. Do not point browser experiments at `backend/uploads` or `backend/chroma_db`. The manual browser validation covered registration, upload and processing, duplicate handling, chat, source metadata, history, logout, and responsive layouts. It used two authenticated pages on different local origins; it did not create separate browser contexts.

### Day 5 results and limitations

- Backend regression suite: 74 tests passed in 11.038 seconds.
- Frontend production build: passed; Vite transformed 2,288 modules in 1.50 seconds.
- Four live Gemini chat requests using synthetic test documents completed and rendered through SSE. These checks do not constitute independent semantic review.
- Chat and workspace pages were checked at 1440x900, 768x1024, and 390x844. No page-level horizontal overflow remained after the tablet navigation fix.
- The production collection was read-only checked at 170 vectors after testing; browser experiments used separate storage.
- PDF and DOCX extraction are covered by backend tests but were not uploaded through the Day 5 browser flow. No automated frontend test runner is configured.
- The narrow workspace section navigation is horizontally scrollable. Public deployment still requires TLS, production CORS origins, secret management, persistent storage, backups, and operational monitoring.
- Phase 9 remains `PARTIAL` pending genuine independent human review. No human-review decisions were added.

Day 5 reports:

- [Frontend implementation report](backend/app/evaluation/reports/day5_frontend_implementation_report.md)
- [Browser test report](backend/app/evaluation/reports/day5_browser_test_report.md)
- [Responsive UI report](backend/app/evaluation/reports/day5_responsive_ui_report.md)
- [Two-user browser isolation report](backend/app/evaluation/reports/day5_two_user_browser_isolation_report.md)
- [Regression report](backend/app/evaluation/reports/day5_regression_report.md)
- [Known issues and limitations](backend/app/evaluation/reports/day5_known_issues_and_limitations.md)

## Day 6: deployment preparation

Day 6 adds a separate production Compose configuration; the existing local Compose workflow remains available. The production configuration is a **staging/deployment template, not a verified live deployment**. It uses one backend instance, named data volumes, a non-root backend target, a loopback-only frontend port, readiness health checks, and backend-only Gemini key injection.

### Production configuration

1. Copy the safe template and provide real values through a protected editor or deployment secret store. Do not commit the populated file:

   ```powershell
   Copy-Item .env.production.example .env.production
   ```

   Set `GEMINI_API_KEY` and the exact public HTTPS `CORS_ORIGINS` value. The frontend is served from `/api`, and the default host binding is `127.0.0.1:8080`.

2. Validate configuration without printing expanded environment values:

   ```powershell
   docker compose --env-file .env.production -f docker-compose.production.yml config --quiet
   ```

3. Only after hosting approval, secret configuration, TLS/reverse-proxy setup, and backup rehearsal, build and start the production stack:

   ```powershell
   docker compose --env-file .env.production -f docker-compose.production.yml up -d --build
   Invoke-RestMethod -Uri http://127.0.0.1:8080/api/health
   Invoke-RestMethod -Uri http://127.0.0.1:8080/api/health/ready
   ```

   The production Compose file publishes only the frontend on loopback; place a trusted TLS-terminating reverse proxy in front of it. The supplied `deployment/nginx/https.conf.example` is an example, not an enabled service. The current backend rate limiter uses the socket peer address; configure and validate the trusted-proxy chain before public traffic.

4. Stop without deleting persistent volumes:

   ```powershell
   docker compose --env-file .env.production -f docker-compose.production.yml down
   ```

   **Never use `down -v` on production data.** The named volumes contain uploads/authentication state, ChromaDB, and the model cache.

The local Docker daemon was unavailable during Day 6, so Docker images, container startup, TLS, Nginx runtime behavior, and live SSE through the proxy have not been verified. Do not interpret Compose parsing as a successful deployment.

### Backups and recovery

Stop all application writers before copying ChromaDB. For a local filesystem deployment, run the tested utility from the backend directory and use a destination outside the project/data directories:

```powershell
Set-Location backend
$backup = "E:\DocuSenseBackups\DocuSense-$((Get-Date).ToUniversalTime().ToString('yyyyMMdd-HHmmss'))"
.\.venv\Scripts\python.exe -m app.utils.backup_restore backup `
  --upload-dir .\uploads `
  --chroma-dir .\chroma_db `
  --destination $backup
.\.venv\Scripts\python.exe -m app.utils.backup_restore verify --backup-dir $backup
.\.venv\Scripts\python.exe -m app.utils.backup_restore restore `
  --backup-dir $backup `
  --destination "E:\DocuSenseRestore\rehearsal"
```

The utility restores only to a new directory; it does not switch production volumes. Use encrypted, access-controlled off-host backup storage. Production named-volume backup, cutover, and recovery still require a disposable Compose rehearsal. Protect Windows backup paths with NTFS ACLs.

### Day 6 validation and limitations

- Backend: `python -m pytest -q` — 84 passed in 10.98 seconds.
- Focused Day 6 tests: 10 passed in 1.339 seconds.
- Frontend production build: passed in 0.632 seconds.
- Local and production Compose syntax/configuration validation passed.
- Temporary-Chroma readiness and backup/restore smoke tests passed.
- Frontend source/build scan found zero Google API-key-shaped literals.
- Production ChromaDB remained at 170 vectors; upload artifact counts matched the previous audit snapshot. No production migration, re-index, backup/restore, or document modification was performed.
- Docker build/start, browser validation of deployed containers, proxy/SSE runtime, and live Gemini connectivity were not tested. No external Gemini request was made.
- Important remaining risks include proxy-aware rate-limit attribution, local-storage bearer tokens, no active TLS service in Compose, unverified frontend container privilege, single-instance storage, and unencrypted/unsigned backups.
- Phase 9 remains `PARTIAL` pending genuine independent human review.

### Day 6 reports

- [Implementation report](backend/app/evaluation/reports/day6_implementation_report.md)
- [Hosting options](backend/app/evaluation/reports/day6_hosting_options_report.md)
- [Container hardening](backend/app/evaluation/reports/day6_container_hardening_report.md)
- [Secret configuration](backend/app/evaluation/reports/day6_secret_configuration_report.md)
- [Persistence and backup](backend/app/evaluation/reports/day6_persistence_backup_report.md)
- [Health and smoke tests](backend/app/evaluation/reports/day6_health_smoke_test_report.md)
- [Known risks](backend/app/evaluation/reports/day6_known_risks_report.md)
- [Deployment readiness](backend/app/evaluation/reports/day6_deployment_readiness_report.md)

