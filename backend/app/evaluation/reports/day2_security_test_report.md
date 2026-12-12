# DocuSense AI - Day 2 Security Test Report

## Results

- Full backend suite: 68 tests passed in 6.156 seconds.
- Day 2 authentication/security suite: 12 tests passed.
- Frontend production build: passed.
- Docker Compose syntax: passed.

## Security cases

Passed:

- Registration and login 429 rate limiting.
- Rate-limit window reset.
- Wrong-password rejection.
- Plain-text password absent from SQLite database bytes.
- Expired-session rejection.
- Logout replay rejection.
- Logout-all replay rejection.
- Unauthenticated document access rejection.
- Cross-user document and conversation isolation.
- Owner filter sent to ChromaDB semantic search.

No password, bearer token, or Gemini key values are included in this report.

## Configuration audit

- CORS origins remain explicitly configured.
- CORS methods restricted to GET, POST, DELETE, and OPTIONS.
- CORS headers restricted to Authorization, Content-Type, and Accept.
- Gemini credentials remain environment-backed.
- Passwords are never logged or stored in plaintext.
- Session tokens are never stored in plaintext in SQLite.
- SQLite auth database receives `0600` permissions on Unix when possible.

## Remaining risks

- Browser bearer storage is vulnerable to XSS.
- No distributed Redis/PostgreSQL limiter for horizontally scaled deployments.
- No MFA, password reset, email verification, abuse lockout, or audit trail UI.
- TLS must terminate outside the application in production.
