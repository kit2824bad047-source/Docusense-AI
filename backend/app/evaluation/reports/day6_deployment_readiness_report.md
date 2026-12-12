# Day 6 deployment readiness report

## Decision

**Not ready for public/live deployment yet.** The application is prepared for a controlled staging rehearsal, not production release. The production Compose file parses and automated tests pass, but the Docker daemon was unavailable, TLS is not active, provider connectivity was not tested, and the proxy-aware rate-limit behavior needs resolution.

## Verified

- Full backend regression suite: **84 passed** in 10.98 seconds.
- Focused Day 6 suite: **10 passed** in 1.339 seconds.
- Frontend production build: **passed** in 0.632 seconds.
- Local and production Compose files: quiet configuration validation passed.
- Readiness endpoint: HTTP 200 with all checks true using temporary directories and a disposable Chroma collection.
- Backup/restore: disposable SQLite/WAL and Chroma vector integrity passed; no production backup was created.
- Frontend build scan: 0 Google API-key-shaped literals.
- Production Chroma count: **170 before and after** the Day 6 work; current storage counts match the preceding inventory snapshot.

## Blocked or incomplete

- Docker image build, container startup, container health, and permissions: blocked by unavailable Docker Desktop Linux engine.
- Nginx syntax/runtime, uploads through the deployed proxy, and live SSE buffering: not tested.
- Gemini connectivity and generation: not tested; no external provider request was made.
- Browser verification of the deployed stack: not performed.
- Production restore/cutover and backup scheduling: not performed.
- Current hosting plan and pricing: not selected or confirmed.

## Required before release

1. Obtain provider and cost approval; provision only a staging environment first.
2. Configure protected runtime secrets and exact public HTTPS CORS origin.
3. Deploy one backend instance on storage suitable for SQLite and Chroma; keep the backend inaccessible from the public network.
4. Configure TLS at a trusted edge, and define the trusted-proxy IP chain before enabling rate-limit attribution.
5. Rehearse a full backup and restore using disposable named volumes; verify ownership, file ACLs, Chroma count, and rollback.
6. Run container image builds and startup checks; test health, upload, document retrieval, authentication, and long-lived SSE via the actual proxy.
7. With explicit operator authorization, test Gemini using a synthetic document and verify provider quota/model configuration without recording secrets.
8. Complete a browser smoke test and have an independent reviewer confirm Phase 9 before changing its status.

No public deployment, paid resource provisioning, production collection modification, embedding regeneration, or Phase 9 review decision occurred.
