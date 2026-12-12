# Day 5 Known Issues and Limitations

## Authentication and deployment

- The browser continues to store the opaque bearer token in local storage. HTTP-only secure cookies were not implemented; cookie migration requires CSRF protection and an SSE-compatible design.
- Public deployment still needs TLS, production-specific CORS origins, securely provisioned secrets, durable backups, monitoring, and an operational recovery plan.
- The SQLite rate-limit strategy is suitable only when workers share the same database file. Horizontally scaled deployments should use a shared service such as Redis or PostgreSQL.

## Validation scope

- Browser tests used disposable synthetic TXT documents. PDF and DOCX extraction have backend unit coverage but were not browser-uploaded in this phase.
- The two authenticated pages used separate local origins, not isolated browser contexts. Direct browser foreign-ID read/delete requests were not repeated.
- No frontend test framework is configured; UI checks were manual browser tests plus the production build.
- No public-hostname, TLS, production reverse-proxy, real-device, screen-reader, or production-document test was performed.
- Four live Gemini requests succeeded with synthetic test documents. They do not prove general-world answer quality or independent semantic claim support. Phase 9 remains `PARTIAL` until genuine independent human review is supplied.

## UI and runtime notes

- The workspace section navigation is horizontally scrollable on narrow screens, although page-level horizontal overflow was absent at the tested sizes.
- Embedding and vector-index HTTP requests now allow up to 120 seconds to accommodate cold model initialization and batch work. Very large jobs can still require operational progress reporting beyond the current request/response flow.
- During development, Vite hot-module replacement briefly raised a context-boundary error; a full reload recovered. A separate Chat route `selectedDocument` initialization error was fixed and the route was revalidated.
- The initial cold embedding request exceeded the former 10-second timeout, but its isolated backend operation subsequently completed. The per-request timeout adjustment prevented the UI from abandoning the later test calls.

No production document content, API keys, passwords, bearer tokens, or synthetic private markers are reproduced here.
