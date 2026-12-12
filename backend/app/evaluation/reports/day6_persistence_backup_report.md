# Day 6 persistence and backup report

## Persistent state

The application currently stores:

- Original uploaded documents and metadata, extracted text, chunks, embeddings, vector-index files, conversations, authentication SQLite state, and migration backups under `UPLOAD_DIR`.
- ChromaDB collection files under `CHROMA_PERSIST_DIR`.
- Hugging Face cache under `HF_HOME` (cache only; it is not a substitute for application data).

Production Compose mounts named volumes at `/data/uploads`, `/data/chroma_db`, and `/home/app/.cache/huggingface`. These are persistent across container replacement, but remain on one Docker host. `docker compose down -v` deletes named volumes and must not be used for routine shutdown.

## Backup implementation and test

`backend/app/utils/backup_restore.py` creates a manifest-backed copy of uploads and Chroma files. It uses SQLite's online backup API for `auth.sqlite3` (including committed WAL data), verifies SQLite integrity, hashes copied files, rejects path traversal and symlinks, and refuses to overwrite an existing backup or restore destination.

Disposable validation passed:

- 10 focused Day 6 tests passed, including SQLite WAL backup, manifest tamper detection, readiness behavior for a missing collection, and no-overwrite behavior.
- A disposable Chroma collection with one synthetic vector was backed up and restored. The restored collection contained the same one vector and ID; the SQLite fixture restored and passed integrity checks. The manifest contained 6 files.
- No production backup or restore was attempted.

## Required quiescence and recovery

Chroma's persistent directory is copied as files, so **stop all writers before backing it up**. Keep the backup outside the application's data directories and use encrypted, access-controlled off-host storage; this utility does not encrypt backups or sign manifests.

For a local filesystem deployment:

```powershell
# Stop the application first, then from the backend directory:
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

Restore creates new `uploads` and `chroma_db` directories and never overwrites existing data. Verify the staged SQLite database and Chroma collection before an operator-controlled cutover. Production named-volume backup, volume cutover, and rollback have **not** been exercised; rehearse those steps with a disposable Compose deployment before relying on them.

On Windows, the utility does not apply POSIX file permission bits; protect the backup directory with NTFS ACLs. The SHA-256 manifest detects accidental changes but is not an authenticity control.
