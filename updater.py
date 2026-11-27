"""KO Manager bağımsız Windows güncelleyicisi.

Paket köküne KOManager.exe ve _internal/ içerikleri konur. updater.exe,
portable.mode ve UserData güncelleme paketinde bulunmaz ve korunur.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath
from packaging.version import Version, InvalidVersion

MAX_MANIFEST = 1024 * 1024
MAX_PACKAGE = 1024 * 1024 * 1024
EXCLUDED_ROOTS = {"updater.exe", "portable.mode", "userdata"}


def download(url: str, target: Path, expected_size: int | None = None) -> None:
    if not url.startswith("https://"):
        raise ValueError("Yalnızca HTTPS indirmelerine izin verilir.")
    request = urllib.request.Request(url, headers={"User-Agent": "KOManager-Updater/1"})
    total = 0
    with urllib.request.urlopen(request, timeout=45) as response, target.open("wb") as out:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_PACKAGE or (expected_size is not None and total > expected_size):
                raise ValueError("İndirilen dosya beklenen boyutu aştı.")
            out.write(chunk)
    if expected_size is not None and total != expected_size:
        raise ValueError(f"Paket boyutu uyuşmuyor: beklenen {expected_size}, gelen {total}.")
    if total == 0:
        raise ValueError("İndirilen paket boş.")


def load_manifest(url: str) -> dict:
    if not url.startswith("https://"):
        raise ValueError("Manifest adresi HTTPS olmalıdır.")
    req = urllib.request.Request(url, headers={"User-Agent": "KOManager-Updater/1"})
    with urllib.request.urlopen(req, timeout=20) as response:
        raw = response.read(MAX_MANIFEST + 1)
    if len(raw) > MAX_MANIFEST:
        raise ValueError("Manifest çok büyük.")
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError("Manifest şeması desteklenmiyor.")
    asset = data.get("asset", {})
    if not isinstance(data.get("version"), str) or not data["version"].strip():
        raise ValueError("Manifest sürümü eksik.")
    try:
        Version(data["version"])
    except InvalidVersion as exc:
        raise ValueError("Manifest sürümü geçersiz.") from exc
    if not isinstance(asset, dict):
        raise ValueError("Manifest paket bilgisi eksik.")
    if not isinstance(asset.get("url"), str) or not asset["url"].startswith("https://"):
        raise ValueError("Paket URL'si geçersiz.")
    digest, size = asset.get("sha256"), asset.get("size")
    if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdefABCDEF" for c in digest):
        raise ValueError("SHA-256 alanı geçersiz.")
    if not isinstance(size, int) or size <= 0 or size > MAX_PACKAGE:
        raise ValueError("Paket boyutu geçersiz.")
    return data


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_extract(zip_path: Path, destination: Path) -> None:
    """ZIP'i güvenli çıkar; korunan kök dosyaları staging'e dahi yazma."""
    destination_resolved = destination.resolve()
    with zipfile.ZipFile(zip_path) as archive:
        for info in archive.infolist():
            name = info.filename.replace("\\", "/")
            pure = PurePosixPath(name)
            if pure.is_absolute() or ".." in pure.parts or not pure.parts:
                raise ValueError(f"Güvensiz ZIP yolu: {name}")
            if pure.parts[0].lower() in EXCLUDED_ROOTS:
                continue
            mode = (info.external_attr >> 16) & 0xFFFF
            file_type = mode & 0o170000
            if file_type not in (0, 0o100000, 0o040000):
                raise ValueError(f"ZIP içinde özel dosya kabul edilmiyor: {name}")
            target = (destination / Path(*pure.parts)).resolve()
            if destination_resolved not in target.parents and target != destination_resolved:
                raise ValueError(f"ZIP hedef dizin dışına çıkıyor: {name}")
        for info in archive.infolist():
            name = info.filename.replace("\\", "/")
            pure = PurePosixPath(name)
            if pure.parts[0].lower() in EXCLUDED_ROOTS:
                continue
            target = destination / Path(*pure.parts)
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info, "r") as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)


def wait_for_process(pid: int | None, timeout: int = 90) -> None:
    if not pid:
        return
    if os.name == "nt":
        import ctypes
        SYNCHRONIZE = 0x00100000
        handle = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE, False, pid)
        if not handle:
            return
        try:
            result = ctypes.windll.kernel32.WaitForSingleObject(handle, timeout * 1000)
            if result == 0x00000102:
                raise TimeoutError("KO Manager belirtilen sürede kapanmadı.")
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    else:
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                os.kill(pid, 0)
            except OSError:
                return
            time.sleep(0.25)
        raise TimeoutError("Uygulama kapanmadı.")


def backup_database(data_dir: Path) -> Path | None:
    db = data_dir / "data" / "komanager.sqlite3"
    if not db.exists():
        return None
    backups = data_dir / "backups"
    backups.mkdir(parents=True, exist_ok=True)
    target = backups / f"pre-update-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}.sqlite3"
    source_conn = sqlite3.connect(db)
    target_conn = sqlite3.connect(target)
    try:
        source_conn.backup(target_conn)
        check = target_conn.execute("PRAGMA integrity_check").fetchone()
        if not check or check[0] != "ok":
            raise RuntimeError("Güncelleme öncesi SQLite yedeği doğrulanamadı.")
    except Exception:
        target_conn.close(); source_conn.close()
        target.unlink(missing_ok=True)
        raise
    finally:
        try: target_conn.close()
        except Exception: pass
        try: source_conn.close()
        except Exception: pass
    return target


def install_transactionally(install_dir: Path, data_dir: Path, staged: Path, version: str) -> Path:
    rollback_root = data_dir / "rollback"
    rollback_root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    rollback = rollback_root / f"app-{stamp}"
    rollback.mkdir()
    # Mevcut uygulama dosyalarını koru; güncelleyicinin kendisi ve kullanıcı verisi hariç.
    try:
        for child in list(install_dir.iterdir()):
            if child.name.lower() in EXCLUDED_ROOTS:
                continue
            if child == rollback_root or child == data_dir:
                continue
            shutil.move(str(child), str(rollback / child.name))
        for child in staged.iterdir():
            if child.name.lower() in EXCLUDED_ROOTS:
                continue
            shutil.move(str(child), str(install_dir / child.name))
        exe = install_dir / "KOManager.exe"
        if not exe.is_file():
            raise RuntimeError("Yeni pakette KOManager.exe bulunamadı.")
        (install_dir / "installed-version.txt").write_text(version, encoding="utf-8")
        return rollback
    except Exception:
        # Kısmi kurulumu temizle, önceki dosyaları geri koy.
        for child in list(install_dir.iterdir()):
            if child.name.lower() in EXCLUDED_ROOTS or child == data_dir:
                continue
            if child.is_dir(): shutil.rmtree(child, ignore_errors=True)
            else: child.unlink(missing_ok=True)
        for child in list(rollback.iterdir()):
            shutil.move(str(child), str(install_dir / child.name))
        raise


def wait_for_health_signal(health_file: Path, process: subprocess.Popen,
                           timeout: int = 45) -> bool:
    """Yeni uygulamanın DB/UI başlangıcını tamamladığını işaretlemesini bekle."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if health_file.is_file():
            return True
        if process.poll() is not None:
            return False
        time.sleep(0.25)
    return health_file.is_file()


def rollback_install(install_dir: Path, rollback: Path) -> None:
    for child in list(install_dir.iterdir()):
        if child.name.lower() in EXCLUDED_ROOTS:
            continue
        if child.is_dir():
            shutil.rmtree(child, ignore_errors=True)
        else:
            child.unlink(missing_ok=True)
    for child in list(rollback.iterdir()):
        shutil.move(str(child), str(install_dir / child.name))


def run(args) -> int:
    install_dir = Path(args.install_dir).resolve()
    data_dir = Path(args.data_dir).resolve()
    if not install_dir.is_dir() or not data_dir.is_dir():
        raise ValueError("Kurulum veya kullanıcı veri dizini bulunamadı.")
    wait_for_process(args.wait_pid)
    staging_root = data_dir / "staging"
    staging_root.mkdir(parents=True, exist_ok=True)
    work = staging_root / f"update-{os.getpid()}"
    if work.exists(): shutil.rmtree(work)
    work.mkdir()
    try:
        manifest = load_manifest(args.manifest_url)
        if Version(manifest["version"]) <= Version(args.current_version):
            raise ValueError("Manifest sürümü mevcut sürümden yeni değil; güncelleme reddedildi.")
        asset = manifest["asset"]
        package = work / "release.zip"
        download(asset["url"], package, asset["size"])
        actual = sha256_file(package)
        if actual.lower() != asset["sha256"].lower():
            raise ValueError("SHA-256 doğrulaması başarısız; güncelleme iptal edildi.")
        extracted = work / "extracted"
        extracted.mkdir()
        safe_extract(package, extracted)
        if not (extracted / "KOManager.exe").is_file():
            raise ValueError("Güncelleme paketi kökünde KOManager.exe bulunamadı.")
        backup_database(data_dir)  # Hata olursa uygulama dosyalarına dokunulmaz.
        rollback = install_transactionally(install_dir, data_dir, extracted, manifest["version"])
        health_file = staging_root / f"health-{uuid.uuid4().hex}.ok"
        env = os.environ.copy()
        env["KOMANAGER_UPDATE_HEALTH_FILE"] = str(health_file)
        try:
            new_process = subprocess.Popen([str(install_dir / "KOManager.exe")],
                                           cwd=str(install_dir), env=env)
            if not wait_for_health_signal(health_file, new_process, timeout=45):
                if new_process.poll() is None:
                    new_process.terminate()
                    try: new_process.wait(timeout=10)
                    except subprocess.TimeoutExpired: new_process.kill()
                rollback_install(install_dir, rollback)
                raise RuntimeError("Yeni sürüm başlangıç kontrolünü tamamlayamadı; önceki sürüm geri yüklendi.")
        except Exception:
            if rollback.exists() and any(rollback.iterdir()):
                rollback_install(install_dir, rollback)
            raise
        finally:
            health_file.unlink(missing_ok=True)
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="KO Manager güvenli güncelleyici")
    parser.add_argument("--install-dir", required=True)
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--manifest-url", required=True)
    parser.add_argument("--wait-pid", type=int)
    parser.add_argument("--current-version", default="0.0.0")
    args = parser.parse_args()
    try:
        result = run(args)
        return result
    except Exception as exc:
        print(f"Güncelleme başarısız: {exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
