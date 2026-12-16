from types import SimpleNamespace

from threaddesk.storage import paths
from threaddesk.storage.portable_backup import base_root


def test_new_mac_uses_separate_working_and_internal_folders(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(paths, "sys", SimpleNamespace(platform="darwin"))
    root = paths.default_root()
    assert root == tmp_path / "Library/Application Support/KiraBridge Family/ThreadDesk"
    work = paths.prepare_workspace(root)
    assert work == tmp_path / "Documents/KiraBridge Family/ThreadDesk"
    assert work.is_dir() and root.is_dir()
    assert root.stat().st_mode & 0o077 == 0
    assert paths.prepare_workspace(root) == work
    (root / "threads").mkdir()
    (tmp_path / ".threaddesk").mkdir()
    assert paths.default_root() == root


def test_preserve_old_mac_and_explicit_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(paths, "sys", SimpleNamespace(platform="darwin"))
    old = tmp_path / ".threaddesk"
    old.mkdir()
    assert paths.default_root() == old
    assert paths.prepare_workspace(old) is None
    monkeypatch.setenv("THREADDESK_HOME", str(tmp_path / "custom"))
    assert base_root() == tmp_path / "custom"
    assert paths.prepare_workspace(base_root()) is None
    assert not (tmp_path / "Library").exists()
    assert not (tmp_path / "Documents").exists()


def test_linux_default_preserves_existing_user_data(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(paths, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    assert paths.default_root() == tmp_path / "data/KiraBridge Family/ThreadDesk"
    (tmp_path / ".threaddesk").mkdir()
    assert paths.default_root() == tmp_path / ".threaddesk"


def test_fresh_mac_library_offers_documents_without_importing(tmp_path, monkeypatch):
    from http_ui_client import UIClient
    from threaddesk.storage import json_store
    from threaddesk.ui.server import create_app

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(paths, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setenv("THREADDESK_HOME", str(paths.default_root()))
    monkeypatch.setattr(json_store, "DEFAULT_ROOT", paths.default_root())
    work = tmp_path / "Documents/KiraBridge Family/ThreadDesk"
    with UIClient(create_app()) as client:
        assert work.is_dir()
        (work / "draft.txt").write_text("Private draft", encoding="utf-8")
        page = client.get("/library")
        assert page.status_code == 200
        assert f'value="{work}"' in page.text
        assert "draft.txt" not in page.text
    assert not (tmp_path / ".threaddesk").exists()
