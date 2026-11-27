"""JSON yedekleme ve güvenli SQLite anlık görüntü yardımcıları."""
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from app.config import DB_PATH, BACKUP_DIR, ensure_user_dirs


def create_sqlite_backup(destination: str | Path | None = None, db_path: str | Path | None = None) -> Path:
    """WAL dahil tutarlı SQLite yedeğini SQLite backup API ile üretir."""
    ensure_user_dirs()
    source = Path(db_path) if db_path is not None else DB_PATH
    if not source.exists():
        raise FileNotFoundError(f"Yedeklenecek veritabanı bulunamadı: {source}")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target = Path(destination) if destination else BACKUP_DIR / f"komanager-{stamp}.sqlite3"
    target.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(source)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
        result = dst.execute("PRAGMA integrity_check").fetchone()
        if not result or result[0] != "ok":
            raise RuntimeError("Oluşturulan SQLite yedeği bütünlük kontrolünden geçemedi.")
    except Exception:
        dst.close()
        src.close()
        target.unlink(missing_ok=True)
        raise
    finally:
        try: dst.close()
        except Exception: pass
        try: src.close()
        except Exception: pass
    return target


def export_json(destination: str, db_path: str | Path | None = None):
    ensure_user_dirs()
    source = Path(db_path) if db_path is not None else DB_PATH
    conn = sqlite3.connect(source)
    conn.row_factory = sqlite3.Row
    try:
        payload = {"format": "komanager-json-v1", "exported_at": datetime.now().astimezone().isoformat(), "tables": {}}
        names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        for name in names:
            rows = conn.execute(f'SELECT * FROM "{name}"').fetchall()
            payload["tables"][name] = [dict(row) for row in rows]
        Path(destination).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    finally:
        conn.close()


def import_json(source: str, db_path: str | Path | None = None):
    ensure_user_dirs()
    target = Path(db_path) if db_path is not None else DB_PATH
    payload = json.loads(Path(source).read_text(encoding="utf-8"))
    if payload.get("format") != "komanager-json-v1":
        raise ValueError("Desteklenmeyen yedek formatı.")
    tables = payload.get("tables")
    if not isinstance(tables, dict):
        raise ValueError("Yedek dosyasında tablo verisi bulunamadı.")
    target.parent.mkdir(parents=True, exist_ok=True)
    safety_backup = create_sqlite_backup(db_path=target) if target.exists() else None
    conn = sqlite3.connect(target)
    try:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute("BEGIN IMMEDIATE")
        delete_order = ["farm_drop_sales","farm_drops","timed_expenses","price_observations","farm_expenses","party_members","market_transactions","inventory_lots","cash_movements","farm_sessions","characters","items","servers","app_settings","schema_migrations"]
        for table in delete_order:
            if table in tables:
                conn.execute(f'DELETE FROM "{table}"')
        order = ["servers","characters","items","farm_sessions","farm_drops","farm_drop_sales","timed_expenses","price_observations","farm_expenses","party_members","market_transactions","inventory_lots","cash_movements","app_settings","schema_migrations"]
        for table in order:
            rows = tables.get(table, [])
            if not rows:
                continue
            if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
                raise ValueError(f"Yedekte {table} tablosunun biçimi geçersiz.")
            columns = list(rows[0].keys())
            quoted = ",".join(f'"{c}"' for c in columns)
            placeholders = ",".join("?" for _ in columns)
            for row in rows:
                if set(row) != set(columns):
                    raise ValueError(f"Yedekte {table} satırlarının sütunları tutarsız.")
                conn.execute(f'INSERT INTO "{table}" ({quoted}) VALUES ({placeholders})', [row[c] for c in columns])
        violations = conn.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise ValueError("Yedekte geçersiz ilişkiler var; geri yükleme iptal edildi.")
        conn.commit()
        conn.execute("PRAGMA foreign_keys=ON")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return safety_backup
