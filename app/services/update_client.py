"""İstemci tarafı sürüm kontrolü ve bağımsız güncelleyiciyi başlatma."""
from __future__ import annotations
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path
from packaging.version import Version, InvalidVersion

from app.config import APP_VERSION, install_dir, user_data_dir

# GitHub Releases yayımlama aşamasında gerçek depo adresiyle doldurulmalıdır.
UPDATE_MANIFEST_URL = os.environ.get("KOMANAGER_UPDATE_MANIFEST_URL", "").strip()
MANIFEST_TIMEOUT_SECONDS = 12


def fetch_manifest(url: str = UPDATE_MANIFEST_URL) -> dict:
    if not url:
        raise RuntimeError("Güncelleme adresi yapılandırılmamış.")
    if not url.lower().startswith("https://"):
        raise ValueError("Güncelleme manifesti yalnızca HTTPS üzerinden alınabilir.")
    request = urllib.request.Request(url, headers={"User-Agent": "KOManager-Updater/1"})
    with urllib.request.urlopen(request, timeout=MANIFEST_TIMEOUT_SECONDS) as response:
        raw = response.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("Sürüm manifesti izin verilen boyutu aşıyor.")
    manifest = json.loads(raw.decode("utf-8"))
    validate_manifest(manifest)
    return manifest


def validate_manifest(manifest: dict) -> None:
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        raise ValueError("Desteklenmeyen güncelleme manifesti.")
    try:
        Version(str(manifest["version"]))
    except (KeyError, InvalidVersion) as exc:
        raise ValueError("Manifest sürüm numarası geçersiz.") from exc
    asset = manifest.get("asset")
    if not isinstance(asset, dict):
        raise ValueError("Manifest paket bilgisi eksik.")
    url, digest, size = asset.get("url"), asset.get("sha256"), asset.get("size")
    if not isinstance(url, str) or not url.startswith("https://"):
        raise ValueError("Paket adresi HTTPS olmalıdır.")
    if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdefABCDEF" for c in digest):
        raise ValueError("Paket SHA-256 değeri geçersiz.")
    if not isinstance(size, int) or size <= 0 or size > 1024 * 1024 * 1024:
        raise ValueError("Paket boyutu geçersiz veya çok büyük.")


def update_available(manifest: dict, current_version: str = APP_VERSION) -> bool:
    validate_manifest(manifest)
    return Version(str(manifest["version"])) > Version(current_version)


def launch_updater(manifest_url: str = UPDATE_MANIFEST_URL, pid: int | None = None) -> subprocess.Popen:
    updater = install_dir() / "updater.exe"
    if not updater.is_file():
        raise FileNotFoundError(f"Güncelleyici bulunamadı: {updater}")
    args = [str(updater), "--install-dir", str(install_dir()), "--data-dir", str(user_data_dir()), "--manifest-url", manifest_url]
    args += ["--current-version", APP_VERSION]
    if pid is not None:
        args += ["--wait-pid", str(pid)]
    return subprocess.Popen(args, cwd=str(install_dir()), close_fds=True)
