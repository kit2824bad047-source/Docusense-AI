import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.utils.backup_restore import (
    create_backup,
    restore_backup,
    verify_backup,
)


class Day6BackupRestoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.uploads = self.root / "source" / "uploads"
        self.chroma = self.root / "source" / "chroma_db"
        self.uploads.mkdir(parents=True)
        self.chroma.mkdir(parents=True)
        (self.uploads / "files").mkdir()
        (self.uploads / "files" / "fixture.bin").write_bytes(b"synthetic upload")
        (self.uploads / "metadata").mkdir()
        (self.uploads / "metadata" / "opaque.json").write_text(
            json.dumps({"id": "opaque"}),
            encoding="utf-8",
        )
        (self.chroma / "segment.bin").write_bytes(b"synthetic vector segment")
        connection = sqlite3.connect(self.uploads / "auth.sqlite3")
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("CREATE TABLE fixture (value TEXT NOT NULL)")
        connection.execute("INSERT INTO fixture(value) VALUES ('disposable')")
        connection.commit()
        connection.close()
        self.backup = self.root / "external-backups" / "day6-test"

    def tearDown(self):
        self.temp.cleanup()

    def test_backup_verifies_and_restores_sqlite_and_files(self):
        created = create_backup(self.uploads, self.chroma, self.backup)
        manifest = verify_backup(created)
        self.assertEqual(len(manifest["files"]), 4)

        restored_root = self.root / "restored"
        restore_backup(created, restored_root)
        self.assertEqual(
            (restored_root / "uploads" / "files" / "fixture.bin").read_bytes(),
            b"synthetic upload",
        )
        self.assertEqual(
            (restored_root / "chroma_db" / "segment.bin").read_bytes(),
            b"synthetic vector segment",
        )
        connection = sqlite3.connect(restored_root / "uploads" / "auth.sqlite3")
        try:
            self.assertEqual(
                connection.execute("SELECT value FROM fixture").fetchone()[0],
                "disposable",
            )
        finally:
            connection.close()

    def test_sqlite_backup_includes_committed_wal_data(self):
        connection = sqlite3.connect(self.uploads / "auth.sqlite3")
        try:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("INSERT INTO fixture(value) VALUES ('wal-committed')")
            connection.commit()
            self.assertTrue((self.uploads / "auth.sqlite3-wal").is_file())
            created = create_backup(self.uploads, self.chroma, self.backup)
        finally:
            connection.close()

        restored_root = self.root / "wal-restored"
        restore_backup(created, restored_root)
        restored = sqlite3.connect(restored_root / "uploads" / "auth.sqlite3")
        try:
            values = {
                row[0]
                for row in restored.execute("SELECT value FROM fixture")
            }
        finally:
            restored.close()
        self.assertEqual(values, {"disposable", "wal-committed"})

    def test_restore_refuses_to_overwrite_existing_data(self):
        create_backup(self.uploads, self.chroma, self.backup)
        destination = self.root / "existing"
        destination.mkdir()
        marker = destination / "keep.txt"
        marker.write_text("unchanged", encoding="utf-8")

        with self.assertRaises(FileExistsError):
            restore_backup(self.backup, destination)
        self.assertEqual(marker.read_text(encoding="utf-8"), "unchanged")

    def test_backup_rejects_destination_inside_source(self):
        with self.assertRaisesRegex(ValueError, "must not overlap"):
            create_backup(self.uploads, self.chroma, self.uploads / "backup")

    def test_verification_detects_modified_backup_data(self):
        create_backup(self.uploads, self.chroma, self.backup)
        (self.backup / "uploads" / "files" / "fixture.bin").write_bytes(b"changed")

        with self.assertRaisesRegex(ValueError, "integrity verification failed"):
            verify_backup(self.backup)


if __name__ == "__main__":
    unittest.main()
