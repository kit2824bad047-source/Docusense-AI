# Day 6 known risks and limitations

## Must resolve or explicitly accept before public traffic

1. **Proxy-aware rate limits:** authentication limits key on `Request.client.host`. In the Compose path, that may be the frontend proxy's address rather than the end user's address, potentially placing unrelated users in one shared rate-limit bucket. Forwarded-IP headers are not trusted by the backend. Configure a narrowly trusted proxy chain and test spoofing and isolation before launch; do not blindly trust client-supplied `X-Forwarded-For`.
2. **TLS is external:** the production Compose stack binds the frontend to loopback and has no active TLS listener. The HTTPS Nginx file is only a template. Do not expose the HTTP listener publicly.
3. **Browser bearer token storage:** authentication tokens remain in local storage, so an XSS compromise could expose them. Cookie migration remains deferred.
4. **Single-instance storage:** ChromaDB and SQLite-backed rate limiting rely on local shared files. Horizontal scaling and failover are not validated.
5. **Container runtime validation:** Docker daemon unavailability prevented image builds, startup, permission checks, health-check observation, Nginx syntax validation, and end-to-end SSE verification through the proxy.
6. **Frontend container privilege:** the frontend image has not been configured or verified to run as non-root. Resource limits and a read-only root filesystem are also absent.
7. **Secrets and backup protection:** environment-injected keys are visible to trusted host/daemon operators. The backup utility does not encrypt or sign backups; use encrypted off-host storage and restricted access.
8. **Gemini availability:** readiness checks only key presence. Live provider connectivity, quota, and model availability were not tested.
9. **Operations:** restore into a new directory is tested, but named-volume recovery, production cutover, backup scheduling, monitoring, and disaster-recovery objectives are not.

## Preserved project status

Phase 9 remains **PARTIAL** pending genuine independent human review. This Day 6 work did not edit the Phase 9 worksheet, evaluation datasets, review decisions, production embeddings, or production documents.
