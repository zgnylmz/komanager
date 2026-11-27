import sqlite3
from pathlib import Path

from app.database.db import Database
from app.services.backup import create_sqlite_backup, export_json, import_json


def test_sqlite_backup_includes_committed_wal_data(tmp_path):
    db_path = tmp_path / "source.sqlite3"
    db = Database(db_path)
    db.execute("INSERT INTO servers(name,game_type) VALUES (?,?)", ("BackupTest", "USKO"))
    backup = create_sqlite_backup(tmp_path / "snapshot.sqlite3", db_path=db_path)
    conn = sqlite3.connect(backup)
    try:
        assert conn.execute("SELECT COUNT(*) FROM servers WHERE name='BackupTest'").fetchone()[0] == 1
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        conn.close()


def test_json_restore_creates_safety_backup_and_restores_data(tmp_path):
    db_path = tmp_path / "source.sqlite3"
    db = Database(db_path)
    db.execute("INSERT INTO servers(name,game_type) VALUES (?,?)", ("BeforeRestore", "USKO"))
    json_path = tmp_path / "backup.json"
    export_json(str(json_path), db_path=db_path)
    db.execute("INSERT INTO servers(name,game_type) VALUES (?,?)", ("AfterExport", "USKO"))
    safety = import_json(str(json_path), db_path=db_path)
    assert safety and safety.exists()
    restored = Database(db_path)
    names = {r["name"] for r in restored.query("SELECT name FROM servers")}
    assert "BeforeRestore" in names
    assert "AfterExport" not in names


def test_existing_database_is_backed_up_before_schema_migration(tmp_path):
    db_path = tmp_path / "legacy.sqlite3"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE legacy_marker(value TEXT)")
    conn.execute("INSERT INTO legacy_marker VALUES ('keep-me')")
    conn.commit()
    conn.close()

    db = Database(db_path)
    assert db.migration_backup and db.migration_backup.exists()
    old = sqlite3.connect(db.migration_backup)
    try:
        assert old.execute("SELECT value FROM legacy_marker").fetchone()[0] == "keep-me"
    finally:
        old.close()
    assert db.query("SELECT name FROM servers")
