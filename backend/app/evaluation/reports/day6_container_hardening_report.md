# Day 6 container hardening report

## Implemented configuration

- Production Compose selects the backend's `production` Docker target, which runs as a non-root `app` user.
- The backend is not published to a host port; Compose exposes it to the frontend service only.
- The frontend port binds to `127.0.0.1` by default, requiring a separately managed TLS-terminating reverse proxy for public access.
- Uploads, ChromaDB, and the Hugging Face cache use named volumes. Logs have bounded JSON-file rotation.
- Backend and frontend `.dockerignore` files exclude local uploads, Chroma state, credentials, dependencies, and generated build output from build contexts.
- Backend readiness is configured as its container health check; the frontend waits for a healthy backend.
- Frontend Nginx sets CSP and standard security headers, limits request bodies to 27 MB, disables response buffering and request buffering for the API, and uses 660-second proxy send/read timeouts for SSE.
- The separate HTTPS Nginx example is a template only; TLS is not active in the Compose stack.

## Validation and blockers

- `docker compose config --quiet`: passed.
- `docker compose -f docker-compose.production.yml config --quiet`: passed using non-secret placeholder values.
- Docker daemon check failed because the Docker Desktop Linux engine pipe was unavailable. No Docker image was built, container started, or health check observed.
- Nginx syntax and live upload/SSE behavior through the proxy were not runtime-tested.

## Remaining hardening

- The frontend image does not declare a non-root user; its runtime privilege needs review or a tested non-root configuration.
- No container CPU/memory limits or read-only root filesystem are configured.
- The Compose stack intentionally remains single-instance because storage and SQLite-backed rate limiting are local/shared-file based.
- Confirm TLS termination, HSTS, request-size limits, timeouts, logs, restart behavior, and health checks in a disposable deployment before public exposure.
