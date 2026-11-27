from pathlib import Path

from app import config


def test_default_windows_data_path_uses_localappdata(monkeypatch, tmp_path):
    monkeypatch.setattr(config.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.setattr(config, "is_portable", lambda: False)
    assert config.user_data_dir() == tmp_path / "Local" / "KOManager"


def test_portable_mode_uses_userdata_next_to_install(monkeypatch, tmp_path):
    (tmp_path / "portable.mode").touch()
    monkeypatch.setattr(config, "install_dir", lambda: tmp_path)
    assert config.is_portable()
    assert config.user_data_dir() == tmp_path / "UserData"


def test_ensure_user_dirs_creates_expected_directories(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "user_data_dir", lambda: tmp_path / "KOManager")
    paths = config.ensure_user_dirs()
    for key in ["root", "data", "backups", "logs", "config", "staging", "rollback"]:
        assert paths[key].is_dir()
