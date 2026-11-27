"""Yayın ZIP'i ve version.json manifestini çevrimdışı doğrular."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import zipfile
from packaging.version import Version, InvalidVersion

MAX_PACKAGE = 1024 * 1024 * 1024
PROTECTED = {"portable.mode", "userdata", "staging", "rollback"}


def verify(archive: Path, manifest_path: Path, expected_version: str | None = None) -> dict:
    if not archive.is_file() or not manifest_path.is_file():
        raise ValueError("Paket ZIP'i veya manifest bulunamadı.")
    size = archive.stat().st_size
    if size <= 0 or size > MAX_PACKAGE:
        raise ValueError("Paket boyutu izin verilen aralıkta değil.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        raise ValueError("Manifest şeması geçersiz.")
    try:
        version = Version(manifest["version"])
        if expected_version and version != Version(expected_version):
            raise ValueError("Manifest sürümü beklenen sürümle eşleşmiyor.")
    except (KeyError, InvalidVersion) as exc:
        raise ValueError("Manifest sürümü geçersiz.") from exc
    asset = manifest.get("asset")
    if not isinstance(asset, dict):
        raise ValueError("Manifest paket alanı eksik.")
    if asset.get("size") != size:
        raise ValueError("Manifest paket boyutu ZIP ile eşleşmiyor.")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if not isinstance(asset.get("sha256"), str) or digest.lower() != asset["sha256"].lower():
        raise ValueError("Manifest SHA-256 değeri ZIP ile eşleşmiyor.")
    with zipfile.ZipFile(archive) as zf:
        names = []
        for info in zf.infolist():
            raw = info.filename.replace("\\", "/")
            path = PurePosixPath(raw)
            if path.is_absolute() or ".." in path.parts or not path.parts:
                raise ValueError(f"ZIP içinde güvensiz yol: {raw}")
            if path.parts[0].lower() in PROTECTED:
                raise ValueError(f"ZIP kullanıcı verisi/korunan dosya içeriyor: {raw}")
            names.append(raw.rstrip("/"))
        if "KOManager.exe" not in names or "updater.exe" not in names:
            raise ValueError("ZIP kökünde KOManager.exe ve updater.exe bulunmalı.")
    return {"version": str(version), "size": size, "sha256": digest, "files": len(names)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--expected-version")
    args = parser.parse_args()
    result = verify(Path(args.archive), Path(args.manifest), args.expected_version)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
