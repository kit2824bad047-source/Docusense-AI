# DocuSense AI - Day 2 Backup and Rollback Instructions

## Before migration

Stop writes and preserve:

- `backend/uploads/`
- `backend/chroma_db/`
- `backend/uploads/auth.sqlite3`
- migration and environment configuration

Create an additional external backup before the first registration in a deployment environment.

## Automatic migration backup

The migration creates:

```text
backend/uploads/auth-migration-backups/<timestamp>/
├── auth.sqlite3
├── metadata/
├── conversations/
└── chroma_db/
```

## Rollback

1. Stop backend and frontend containers.
2. Stop all workers writing uploads, conversations, or ChromaDB.
3. Replace `backend/uploads/metadata/` with the backup's `metadata/`.
4. Replace `backend/uploads/conversations/` with the backup's `conversations/`.
5. Replace `backend/chroma_db/` with the backup's `chroma_db/` when ownership metadata rollback is required.
6. Restore `backend/uploads/auth.sqlite3` only if account/session state must be rolled back.
7. Start one backend worker.
8. Verify health, auth, document listing, conversation listing, and collection vector count.

Do not restore only ChromaDB or only metadata if ownership consistency is required across both stores.
