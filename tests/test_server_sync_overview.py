from types import SimpleNamespace
import subprocess

import pytest

from threaddesk.core.errors import ManagementError
from threaddesk.server_sync import overview, reauth


def test_volume_anchor(monkeypatch, tmp_path):
    with monkeypatch.context() as patch:
        patch.setattr(reauth.sys, "platform", "darwin")
        patch.setattr(reauth, "_data_volume", lambda: (tmp_path.stat().st_dev, "volume:stable"))
        config = {"root": str(tmp_path)}
        expected = ["volume:stable", tmp_path.stat().st_ino]
        assert reauth.root_identity(config) == expected
        config["_checkpoint"] = {"root_identity": [1111, expected[1]]}
        assert reauth.root_identity(config)[0] == tmp_path.stat().st_dev
        config["_checkpoint"]["root_identity"] = expected
        assert reauth.root_identity(config) == expected
        patch.setattr(reauth, "_data_volume", lambda: (tmp_path.stat().st_dev, "volume:other"))
        assert reauth.root_identity(config) != expected


def test_probe_failure(monkeypatch):
    reauth._data_volume.cache_clear()
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("diskutil", 5)
    monkeypatch.setattr(subprocess, "check_output", timeout)
    with pytest.raises(ManagementError) as err:
        reauth._data_volume()
    assert err.value.code == "sync_checkpoint_unverified"


def test_overview_checks_distinct_access(monkeypatch):
    class Book:
        def configured_threads(self):
            return list("abcdefg")
        def load(self, tid):
            return dict(url="https://"+("a" if tid=="b" else tid)+".example",
                        automatic=True, token="secret"+tid)
        def view(self, tid):
            return {}
    class Probe:
        def __init__(self, **kwargs):
            self.id = kwargs["headers"]["Authorization"][-1]
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def get(self, path):
            if path == "/api/session":
                return SimpleNamespace(status_code=200,json=lambda:dict(user="alice"))
            return SimpleNamespace(status_code={"a":401,"c":404}.get(self.id,200),
                                   json=lambda:dict(version="1.0",commit="",build="source"))
    monkeypatch.setattr(overview,"_http_client",Probe)
    monkeypatch.setattr(overview,"BindingBook",lambda _:Book())
    core = SimpleNamespace(store=SimpleNamespace(object_in_trash=lambda *_:False),
                           get=lambda tid:SimpleNamespace(title=tid,revision=1))
    rows = overview.overview(core,probe=True)["servers"]
    assert [r["authenticated"] for r in rows] == [False]+[True]*6
    assert "secret" not in repr(rows)
