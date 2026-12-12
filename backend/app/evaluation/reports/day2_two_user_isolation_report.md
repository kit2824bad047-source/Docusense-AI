# DocuSense AI - Day 2 Two-User Isolation Report

## Test fixtures

Two independent disposable users were created through the registration API:

- User A
- User B

All tests used temporary SQLite and metadata directories. No production records were modified.

## Verified isolation

Passed:

- User A sees only owned documents.
- User B sees no User A document.
- User A cannot read User B document metadata.
- User A cannot delete User B document metadata.
- User B cannot read User A conversation.
- Chroma semantic search receives the owner ID in its where filter.
- Unauthenticated document requests return 401.
- Logout and logout-all invalidate replayed sessions.
- Expired sessions return 401.

This is automated disposable-data verification, not independent browser or penetration testing.
