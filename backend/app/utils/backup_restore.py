"""Quiesced, integrity-checked backup and non-destructive restore helpers."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any


MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1
SQLITE_NAME = "auth.sqlite3"
SQLITE_SIDE_FILES = {SQLITE_NAME, f"{SQLITE_NAME}-wal", f"{SQLITE_NAME}-shm"}


def _resolved(path: str | Path) -> Path:
    return Path(path).expanduser().resolve()


def _overlaps(first: Path, second: Path) -> bool:
    return first == second or first.is_relative_to(second) or second.is_relative_to(first)


def _require_disjoint(paths: list[Path]) -> None:
    for index, first in enumerate(paths):
        for second in paths[index + 1:]:
            if _overlaps(first, second):
                raise ValueError("Source and destination directories must not overlap.")


def _reject_symlinks(root: Path) -> None:
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError("Backup sources must not contain symbolic links.")


def _ignore_auth_side_files(source_root: Path):
    def ignore(directory: str, names: list[str]) -> set[str]:
        if Path(directory).resolve() == source_root:
            return {name for name in names if name in SQLITE_SIDE_FILES}
        return set()

    return ignore


def _backup_sqlite(source_path: Path, destination_path: Path) -> None:
    source_uri = f"{source_path.as_uri()}?mode=ro"
    source = sqlite3.connect(source_uri, uri=True)
    try:
        integrity = source.execute("PRAGMA quick_check").fetchone()
        if not integrity or integrity[0] != "ok":
            raise sqlite3.DatabaseError("Authentication database integrity check failed.")
        destination = sqlite3.connect(destination_path)
        try:
            source.backup(destination)
            result = destination.execute("PRAGMA integrity_check").fetchone()
            if not result or result[0] != "ok":
                raise sqlite3.DatabaseError("Authentication database backup failed integrity check.")
        finally:
            destination.close()
    finally:
        source.close()


def _file_manifest(root: Path, prefix: str) -> list[dict[str, Any]]:
    entries = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError("Backup data must not contain symbolic links.")
        if not path.is_file():
            continue
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                size += len(block)
                digest.update(block)
        relative = path.relative_to(root).as_posix()
        entries.append({
            "path": f"{prefix}/{relative}",
            "size_bytes": size,
            "sha256": digest.hexdigest(),
        })
    return entries


def _validate_manifest_path(value: str) -> str:
    posix_path = PurePosixPath(value)
    windows_path = PureWindowsPath(value)
    if (
        not value
        or "\\" in value
        or posix_path.is_absolute()
        or windows_path.is_absolute()
        or any(part in {"", ".", ".."} for part in posix_path.parts)
        or posix_path.parts[0] not in {"uploads", "chroma_db"}
    ):
        raise ValueError("Backup manifest contains an unsafe path.")
    return posix_path.as_posix()


def verify_backup(backup_dir: str | Path) -> dict[str, Any]:
    root = _resolved(backup_dir)
    manifest_path = root / MANIFEST_NAME
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("Backup manifest is unavailable or malformed.") from exc
    if not isinstance(manifest, dict) or manifest.get("version") != MANIFEST_VERSION:
        raise ValueError("Unsupported backup manifest version.")
    entries = manifest.get("files")
    if not isinstance(entries, list):
        raise ValueError("Backup manifest file list is invalid.")

    expected: dict[str, tuple[int, str]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Backup manifest contains an invalid entry.")
        relative = _validate_manifest_path(str(entry.get("path", "")))
        size = entry.get("size_bytes")
        digest = entry.get("sha256")
        if (
            relative in expected
            or not isinstance(size, int)
            or size < 0
            or not isinstance(digest, str)
            or len(digest) != 64
            or any(character not in "0123456789abcdef" for character in digest)
        ):
            raise ValueError("Backup manifest contains invalid file metadata.")
        expected[relative] = (size, digest)

    actual_paths = set()
    for root_name in ("uploads", "chroma_db"):
        data_root = root / root_name
        if not data_root.is_dir():
            raise ValueError(f"Backup is missing its {root_name} directory.")
        _reject_symlinks(data_root)
        for path in data_root.rglob("*"):
            if path.is_file():
                actual_paths.add(path.relative_to(root).as_posix())
    if actual_paths != set(expected):
        raise ValueError("Backup files do not match the manifest.")
    if f"uploads/{SQLITE_NAME}" not in expected:
        raise ValueError("Backup does not contain the authentication database.")

    for relative, (expected_size, expected_digest) in expected.items():
        path = root.joinpath(*PurePosixPath(relative).parts)
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                size += len(block)
                digest.update(block)
        if size != expected_size or digest.hexdigest() != expected_digest:
            raise ValueError("Backup integrity verification failed.")
    return manifest


def create_backup(
    upload_dir: str | Path,
    chroma_dir: str | Path,
    destination: str | Path,
) -> Path:
    uploads = _resolved(upload_dir)
    chroma = _resolved(chroma_dir)
    target = _resolved(destination)
    if not uploads.is_dir() or not chroma.is_dir():
        raise FileNotFoundError("Upload and ChromaDB source directories must exist.")
    if not (uploads / SQLITE_NAME).is_file():
        raise FileNotFoundError("Authentication database is missing from the upload directory.")
    if target.exists():
        raise FileExistsError("Backup destination already exists; refusing to overwrite it.")
    _require_disjoint([uploads, chroma, target])
    _reject_symlinks(uploads)
    _reject_symlinks(chroma)

    target.parent.mkdir(parents=True, exist_ok=True)
    staging = target.with_name(f".{target.name}.backup-{uuid.uuid4().hex}")
    try:
        staging.mkdir()
        upload_copy = staging / "uploads"
        shutil.copytree(
            uploads,
            upload_copy,
            ignore=_ignore_auth_side_files(uploads),
        )
        _backup_sqlite(uploads / SQLITE_NAME, upload_copy / SQLITE_NAME)
        shutil.copytree(chroma, staging / "chroma_db")
        files = (
            _file_manifest(upload_copy, "uploads")
            + _file_manifest(staging / "chroma_db", "chroma_db")
        )
        manifest = {
            "version": MANIFEST_VERSION,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "files": files,
        }
        (staging / MANIFEST_NAME).write_text(
            json.dumps(manifest, indent=2),
            encoding="utf-8",
        )
        _restrict_permissions(staging)
        os.replace(staging, target)
    except Exception:
        if staging.exists():
            shutil.rmtree(staging)
        raise
    return target


def restore_backup(backup_dir: str | Path, destination: str | Path) -> Path:
    backup = _resolved(backup_dir)
    target = _resolved(destination)
    if target.exists():
        raise FileExistsError("Restore destination already exists; refusing to overwrite it.")
    _require_disjoint([backup, target])
    manifest = verify_backup(backup)
    if not manifest.get("files"):
        raise ValueError("Backup contains no data files.")
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = target.with_name(f".{target.name}.restore-{uuid.uuid4().hex}")
    try:
        staging.mkdir()
        shutil.copytree(backup / "uploads", staging / "uploads")
        shutil.copytree(backup / "chroma_db", staging / "chroma_db")
        database = staging / "uploads" / SQLITE_NAME
        if not database.is_file():
            raise ValueError("Backup does not contain the authentication database.")
        connection = sqlite3.connect(database)
        try:
            integrity = connection.execute("PRAGMA integrity_check").fetchone()
            if not integrity or integrity[0] != "ok":
                raise sqlite3.DatabaseError("Restored authentication database failed integrity check.")
        finally:
            connection.close()
        _restrict_permissions(staging)
        os.replace(staging, target)
    except Exception:
        if staging.exists():
            shutil.rmtree(staging)
        raise
    return target


def _restrict_permissions(root: Path) -> None:
    if os.name == "nt":
        return
    for path in [root, *root.rglob("*")]:
        if path.is_dir():
            path.chmod(0o700)
        elif path.is_file():
            path.chmod(0o600)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Back up or restore DocuSense storage without overwriting existing data."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    backup_parser = commands.add_parser("backup", help="Create a verified backup.")
    backup_parser.add_argument("--upload-dir", required=True)
    backup_parser.add_argument("--chroma-dir", required=True)
    backup_parser.add_argument("--destination", required=True)
    restore_parser = commands.add_parser("restore", help="Restore into a new directory.")
    restore_parser.add_argument("--backup-dir", required=True)
    restore_parser.add_argument("--destination", required=True)
    verify_parser = commands.add_parser("verify", help="Verify a backup manifest and its files.")
    verify_parser.add_argument("--backup-dir", required=True)
    arguments = parser.parse_args(argv)
    try:
        if arguments.command == "backup":
            result = create_backup(
                arguments.upload_dir,
                arguments.chroma_dir,
                arguments.destination,
            )
        elif arguments.command == "restore":
            result = restore_backup(arguments.backup_dir, arguments.destination)
        else:
            manifest = verify_backup(arguments.backup_dir)
            print(f"Backup verified: {len(manifest['files'])} files.")
            return 0
    except (FileExistsError, FileNotFoundError, OSError, sqlite3.Error, ValueError) as exc:
        parser.error(str(exc))
    print(f"{arguments.command.capitalize()} completed: {result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
