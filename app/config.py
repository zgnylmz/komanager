"""Uygulama yolları ve dağıtım ayarları.

Varsayılan kullanıcı verileri Windows'ta %LOCALAPPDATA%\\KOManager altındadır.
Uygulama klasöründe portable.mode bulunursa veriler UserData altında tutulur.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "KO Manager"
APP_VERSION = "0.4.4"
DB_FILENAME = "komanager.sqlite3"


def install_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def is_portable() -> bool:
    return (install_dir() / "portable.mode").is_file()


def user_data_dir() -> Path:
    if is_portable():
        return install_dir() / "UserData"
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        if not base:
            base = str(Path.home() / "AppData" / "Local")
        return Path(base) / "KOManager"
    # Geliştirme/test ortamları için XDG uyumlu güvenli varsayılan.
    base = os.environ.get("XDG_DATA_HOME")
    return (Path(base) if base else Path.home() / ".local" / "share") / "KOManager"


def ensure_user_dirs() -> dict[str, Path]:
    root = user_data_dir()
    paths = {
        "root": root,
        "data": root / "data",
        "backups": root / "backups",
        "logs": root / "logs",
        "config": root / "config",
        "staging": root / "staging",
        "rollback": root / "rollback",
    }
    for path in paths.values():
        path.mkdir(parents=True, exist_ok=True)
    return paths


def resource_path(relative: str) -> Path:
    """Kaynak ve PyInstaller onedir çalıştırmalarında kaynak dosyasını bulur."""
    bundle_root = Path(getattr(sys, "_MEIPASS", install_dir()))
    candidate = bundle_root / relative
    if candidate.exists():
        return candidate
    return install_dir() / relative


# Yollar import sırasında hesaplanır; dizinler yalnızca uygulama başlarken
# veya yedekleme/veritabanı işlemi sırasında oluşturulur.
DATA_DIR = user_data_dir() / "data"
BACKUP_DIR = user_data_dir() / "backups"
LOG_DIR = user_data_dir() / "logs"
CONFIG_DIR = user_data_dir() / "config"
STAGING_DIR = user_data_dir() / "staging"
ROLLBACK_DIR = user_data_dir() / "rollback"
DB_PATH = DATA_DIR / DB_FILENAME
