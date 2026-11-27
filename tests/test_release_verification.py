import hashlib
import json
import zipfile
from pathlib import Path
import pytest
from verify_release import verify


def make_release(tmp_path: Path):
    archive = tmp_path / "release.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("KOManager.exe", "application")
        zf.writestr("updater.exe", "updater")
        zf.writestr("_internal/QtCore.dll", "dll")
    manifest = tmp_path / "version.json"
    manifest.write_text(json.dumps({
        "schema_version": 1,
        "version": "0.4.4",
        "asset": {
            "url": "https://github.com/example/ko/releases/download/v0.4.4/release.zip",
            "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
            "size": archive.stat().st_size,
        },
    }), encoding="utf-8")
    return archive, manifest


def test_valid_release_package(tmp_path):
    archive, manifest = make_release(tmp_path)
    result = verify(archive, manifest, "0.4.4")
    assert result["version"] == "0.4.4"
    assert result["files"] == 3


def test_rejects_hash_mismatch(tmp_path):
    archive, manifest = make_release(tmp_path)
    data = json.loads(manifest.read_text())
    data["asset"]["sha256"] = "0" * 64
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="SHA-256"):
        verify(archive, manifest)


def test_rejects_user_data_in_release(tmp_path):
    archive, manifest = make_release(tmp_path)
    with zipfile.ZipFile(archive, "a") as zf:
        zf.writestr("UserData/data/keep.sqlite3", "private")
    data = json.loads(manifest.read_text())
    data["asset"]["size"] = archive.stat().st_size
    data["asset"]["sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="korunan"):
        verify(archive, manifest)


def test_rejects_wrong_expected_version(tmp_path):
    archive, manifest = make_release(tmp_path)
    with pytest.raises(ValueError, match="beklenen sürüm"):
        verify(archive, manifest, "9.9.9")
